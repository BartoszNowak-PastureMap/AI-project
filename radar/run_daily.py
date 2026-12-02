#!/usr/bin/env python3
"""Account Radar: the morning run. One command for the named morning runner.

Reads the day's exports and Support's sanitised ticket file, works out every view and writes them to
<home>/out/, where the web app and the Collections Google Sheet read them. Read-only: writes nothing to
HubSpot, Stripe, QuickBooks or Zendesk, and sends nothing. Standard library only.

Folders under --home (in production the synced Drive folder "Account Radar"):
  in/          the sanitised ticket file from Support (tickets_sanitised.csv)
  out/         this run's outputs (one writer: the morning runner)
  from_sheet/  overrides.csv, check_log.csv, time_log.csv, config.csv, top50.csv exported by the Sheet
  from_app/    lead_overrides_<name>.csv, fix_confirmations_<name>.csv written by each person's web app

Usage:
  python3 radar/run_daily.py --data <exports dir> [--home <folder>] [--tickets <sanitised csv>]
  python3 radar/run_daily.py --dev          # development run on the data room (31 Oct 2026)
  python3 radar/run_daily.py --propose-top50  # writes a PROPOSAL for the VP Finance; never used automatically
"""
import argparse
import collections
import csv
import datetime as dt
import os
import json
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from radar.lib import (collections_rules, customer360, datafix, leads, matcher, renewals, reports, shadow,  # noqa: E402
                       stages, templates, timemodel)
from radar.lib.config import Config  # noqa: E402
from radar.lib.identity import Identity  # noqa: E402
from radar.lib.load import STALE_STOP_DAYS, STALE_WARN_DAYS, Data, LoadError, read_sender_list  # noqa: E402
from radar.lib.outputs import (merge_fix_confirmations, merge_lead_overrides, read_csv_if, read_many,  # noqa: E402
                               write_csv, write_json)

DATA_ROOM = os.path.join(ROOT, 'ledgerline-data-room')
DEFAULT_HOME = os.path.join(HERE, 'out', 'drive')

# Pitch figures (PITCH.md, "Done means"). Shown beside what this run computes; never used to tune a rule.
PITCH_LANES = {'CHECK': (11, 236), 'STANDARD': (10, 120), 'TOP-50 (person writes)': (3, 93), 'LIKELY PAID': (5, 78),
               'HOLD': (3, 75), 'CARD FAILED': (16, 16), 'FLAG': (4, 7), 'VP REVIEW': (1, 3), 'WAIT': (1, 5)}


def paths(home):
    return {k: os.path.join(home, k) for k in ('in', 'out', 'from_sheet', 'from_app')}


def sheet_file(p, name, fallback=None, dev=False):
    """The Sheet's export if present. The repo's development fixture stands in only on a development run: in
    production a missing export must never be replaced silently by test data (a missing Top-50 list stops the run)."""
    f = os.path.join(p['from_sheet'], name)
    if os.path.exists(f):
        return f
    return fallback if dev and fallback and os.path.exists(fallback) else None


def lane_history(prev_run_path, cfg):
    """{lower-case lane name: key} for every name a lane has had in earlier runs, plus today's. Her marks record the
    lane's name, so a mark made before a rename still finds its lane."""
    hist = {}
    try:
        with open(prev_run_path, encoding='utf-8') as f:
            prev = json.load(f)
        hist.update(prev.get('lane_history') or {})
        hist.update({l['name'].lower(): l['key'] for l in prev.get('lanes', []) if l.get('name')})
    except (OSError, ValueError):
        pass
    hist.update({cfg[f'lane_name_{k}'].lower(): k for k in collections_rules.LANE_KEYS})
    return hist


def sanitiser_version_ok(versions):
    def num(v):
        try:
            return tuple(int(x) for x in v.split('.')[:2])
        except ValueError:
            return (0, 0)
    return all(num(v) >= (2, 1) for v in versions)


def sanitiser():
    sys.path.insert(0, HERE)
    import sanitise_tickets
    return sanitise_tickets


def sanitise_for_dev(raw_path, out_path, phrases):
    """Development only: plays Support's part by running Support's own sanitiser on the raw export,
    with the escalation phrases from the config (as Support would, from the Sheet's Config tab)."""
    s = sanitiser()
    esc, version = s.compile_phrases(phrases), f'{s.VERSION}/{s.phrases_id(phrases)}'
    with open(raw_path, newline='', encoding='utf-8') as f:
        rows = [s.sanitise_row(t, esc, version) for t in csv.DictReader(f)]
    write_csv(out_path, rows, s.COLUMNS)
    return len(rows)


def config_changes(prev_run_path, cfg):
    """Config values that changed since the previous run, for the daily update."""
    try:
        with open(prev_run_path, encoding='utf-8') as f:
            prev = json.load(f).get('config', {})
    except (OSError, ValueError):
        return []
    return [f'Config changed since the last run: {k} {prev[k]} -> {cfg[k]}'
            for k in cfg if k in prev and prev[k] != cfg[k]]


def top50_status(path):
    rows = read_csv_if(path)
    confirmed = rows and all(r.get('confirmed_by') and r.get('confirmed_on') for r in rows)
    return dict(path=path, count=len(rows), confirmed=bool(confirmed),
                confirmed_by=rows[0].get('confirmed_by', '') if confirmed else '',
                confirmed_on=rows[0].get('confirmed_on', '') if confirmed else '')


def acceptance(data, wl, facts, radar_rows, lead_bt, matcher_bt, fixes, identity):
    """Section 7 of the implementation plan: expected (pitch) against what this run computes."""
    def k(x):
        return f'${x / 1000:,.0f}k'
    lanes = collections.defaultdict(lambda: [0, 0.0])
    for r in wl:
        lanes[r['rule_lane']][0] += 1          # the rules' lanes, before any override
        lanes[r['rule_lane']][1] += float(r['amount'])
    lanes_ok = all(lanes[l][0] == n and round(lanes[l][1] / 1000) == d for l, (n, d) in PITCH_LANES.items())
    unapplied = sum(float(p['amount']) for p in data.payments if not p['invoice_id'])
    likely = [r for r in wl if r['rule_lane_key'] == 'paid']
    disputes = [r for r in wl if r['rule'] in ('H1', 'K2')]
    cards = [r for r in wl if r['status'] == 'payment_failed']
    cards70 = [r for r in cards if 150 - int(r['days_past_due']) <= 70]
    low = [r for r in radar_rows if r['seat_use'] != '' and r['seat_use'] < 0.5]
    expansion = [f for f in facts.values() if f['expansion']]
    stale = [f for f in fixes if f['fix_type'] == 'stale_contact']
    stale_all = [p for p in data.contacts if p['status'] != 'active' and 'billing' in p['role'].lower()]
    # Disputes the pitch's fixed window (tickets from 1 Sep 2026) did not see; WP1.6 uses the invoice's issue date.
    early = [r['invoice_id'] for r in disputes if r['rule'] == 'K2' and r['why'].split('(')[1][:10] < '2026-09-01']
    window_note = (f'{", ".join(early)}: a solved ticket from before 1 Sep 2026 disputes it. The pitch counted tickets '
                   'from 1 Sep only; WP1.6 counts tickets from the invoice\'s issue date. Reported, not tuned.'
                   if early else '')
    s = matcher_bt['shares']
    pct = lambda key: f'{100 * s.get(key, 0):.1f}%'
    tot = sum(float(r['amount']) for r in wl)
    return [
        dict(figure='Overdue invoices', expected='54, $633k, lanes as in the pitch table',
             got=f'{len(wl)}, {k(tot)}, lanes {"match" if lanes_ok else "differ"}',
             ok=len(wl) == 54 and round(tot / 1000) == 633 and lanes_ok, note=window_note),
        dict(figure='Unapplied receipts', expected='$87k unapplied; 5 overdue invoices ($78k) Likely paid',
             got=f'{k(unapplied)} unapplied; {len(likely)} ({k(sum(float(r["amount"]) for r in likely))}) Likely paid',
             ok=round(unapplied / 1000) == 87 and len(likely) == 5),
        dict(figure='Written disputes', expected='13 invoices ($306k): 3 Hold, 10 Check',
             got=f'{len(disputes)} ({k(sum(float(r["amount"]) for r in disputes))}): '
                 f'{sum(r["rule"] == "H1" for r in disputes)} Hold, {sum(r["rule"] == "K2" for r in disputes)} Check',
             ok=len(disputes) == 13, note=window_note),
        dict(figure='Failed cards', expected='16 ($16k); 5 reach write-off within 70 days',
             got=f'{len(cards)} ({k(sum(float(r["amount"]) for r in cards))}); {len(cards70)} within 70 days',
             ok=len(cards) == 16 and len(cards70) == 5),
        dict(figure='Matcher back-test', expected='86.8% right / 0 wrong / 11.3% Check / 2.0% unresolved',
             got=f'{pct("right invoice")} right / {matcher_bt["counts"].get("wrong invoice", 0)} wrong / '
                 f'{pct("several candidates (Check)")} Check / {pct("unresolved payer")} unresolved '
                 f'({matcher_bt["receipts"]} receipts)',
             ok=False, note='Aliases learned only from earlier receipts. Right + unresolved together match the pitch '
                            '(88.8%); the split differs. Reported, not tuned.'),
        dict(figure='Renewals under 50% seat use', expected='30 accounts, $766k',
             got=f'{len(low)} accounts, {k(sum(float(r["arr"]) for r in low))}',
             ok=len(low) == 30 and round(sum(float(r['arr']) for r in low) / 1000) == 766,
             note=f'The pitch calls these "at risk". In Radar "at risk" means a red health badge, which adds tickets, '
                  f'overdue invoices, NPS and escalations: {sum(1 for r in radar_rows if r["health"] == "red")} '
                  f'renewals are red ({k(sum(float(r["arr"] or 0) for r in radar_rows if r["health"] == "red"))}).'),
        dict(figure='Expansion accounts', expected='19', got=str(len(expansion)), ok=len(expansion) == 19),
        dict(figure='Stale billing contacts', expected='52 contacts at 40 active customers',
             got=f'{len(stale_all)} contacts in total; {len(stale)} at {len({f["customer_id"] for f in stale})} active customers',
             ok=len(stale_all) == 52 and len({f['customer_id'] for f in stale}) == 40,
             note='12 of the 52 are at churned customers, so the fix list shows 40.'),
        dict(figure='Payer name variants', expected='352', got=str(len(identity.payer_variants())),
             ok=len(identity.payer_variants()) == 352),
        dict(figure='Junk leads', expected='5,961 flagged, none became an opportunity, 100% precision, ~96% caught',
             got=f'{lead_bt["flagged"]:,} flagged, {lead_bt["flagged_with_opportunity"]} with an opportunity, '
                 f'{100 * lead_bt["precision"]:.1f}% precision, {100 * lead_bt["recall"]:.1f}% caught',
             ok=lead_bt['flagged'] == 5961 and lead_bt['flagged_with_opportunity'] == 0,
             note='Rules rebuilt from the SDR labels; precision kept at 100%. More junk is caught than the pitch '
                  'reported. Reported, not tuned.'),
        unknown_sender_figure(fixes),
        dict(figure='Lead names that differ (fix list)', expected='64 customers',
             got=f'{sum(1 for f in fixes if f["fix_type"] == "name_lead")} customers', ok=False,
             note='Counted as leads matched by email domain whose typed company differs from the master name beyond '
                  'case, "&" and suffixes such as LLP, Group or Partners. On the data room every difference is a '
                  'dropped suffix ("Summit" for "Summit Partners"), which Radar already matches, so none needs a fix; '
                  'several are also the first word of other customers\' names, so as aliases they would be wrong.'),
    ]


def batch_approvals(rows, wl):
    """The AR Specialist's one-click approvals from the Sheet (stage 1). Each is checked against today's lanes: an
    approval for a row that is no longer Standard is listed, so nobody sends on yesterday's facts."""
    lane = {r['invoice_id']: r['lane_key'] for r in wl}
    latest = {}
    for r in rows:
        if r.get('invoice_id') and r.get('approved_by') and r.get('approved_at'):
            latest[r['invoice_id']] = r
    items = [dict(r, lane_now=lane.get(r['invoice_id'], 'not overdue now'),
                  still_standard=lane.get(r['invoice_id']) == 'standard') for r in latest.values()]
    items.sort(key=lambda r: (r['approved_at'], r['invoice_id']))
    return dict(rows=items, total=len(items), changed=[r['invoice_id'] for r in items if not r['still_standard']])


def unknown_sender_figure(fixes):
    rows = [f for f in fixes if f['fix_type'] == 'unknown_sender' and f['fix_id'] != 'unknown_sender:pending']
    if not rows:
        return dict(figure='Unknown ticket senders', expected='471 tickets', got='not run', ok=False,
                    note='Waits for the Head of Support to approve the sanitiser\'s sender list (no ticket text).')
    n = sum(int(f['evidence']) for f in rows)
    return dict(figure='Unknown ticket senders', expected='471 tickets', got=f'{n} tickets from {len(rows)} senders',
                ok=n == 471)


def shadow_week(p, as_of, wl, cfg, overrides, check_log, time_log, ledger_per_month, lead_rows=(), lead_overrides=(),
                aliases=None):
    """WP3: the week's overrides, the marks since the previous run, the hours model and the end-of-week page.
    Earlier days come from the dated worklist snapshots in out/; today's is the worklist just built."""
    lane_name = {k: cfg[f'lane_name_{k}'] for k in collections_rules.LANE_KEYS}
    snaps = shadow.snapshots(p['out'])
    start, week_no = shadow.week_start(as_of, cfg['shadow_week_start'])
    first = shadow.week_start(as_of, cfg['shadow_week_start'])[0] if not cfg['shadow_week_start'] else \
        dt.date.fromisoformat(cfg['shadow_week_start'])
    if first > as_of:
        first = start
    rows = {d: read_csv_if(f) for d, f in snaps.items() if first <= d < as_of}
    rows[as_of] = wl
    threshold = float(cfg['override_rewrite_threshold'])
    week = shadow.week_overrides(rows, overrides, lane_name, start, as_of, threshold, aliases)
    prev = shadow.previous_run_date(snaps, as_of)
    marks = shadow.new_marks(overrides, prev or as_of - dt.timedelta(days=1), as_of)
    count = cfg['monthly_invoice_count'] or None
    model = timemodel.build(wl, collections_rules.LANE_KEYS, ledger_per_month, count, time_log)
    sens = timemodel.sensitivity(wl, collections_rules.LANE_KEYS, ledger_per_month,
                                 sorted({ledger_per_month, reports.PROCESS_DOC_INVOICES_PER_MONTH}), time_log)
    hours = shadow.measured_hours(time_log, start, as_of)
    baseline = shadow.monday_baseline(read_csv_if(sheet_file(p, 'monday_baseline.csv')))
    eow = shadow.end_of_week(week, hours, baseline, reports.check_summary(check_log), model, week_no)
    leads_week = shadow.week_lead_overrides(lead_rows, lead_overrides, start, as_of, threshold)
    history = shadow.weekly_history(rows, overrides, lane_name, first, as_of, threshold, aliases=aliases)
    std = next((l for l in week['lanes'] if l['lane_key'] == 'standard'), None)
    stage = stages.stage_status(cfg, history, std['rate'] if std else None)
    return dict(week=week, marks=marks, model=model, sensitivity=sens, eow=eow, lane_name=lane_name, leads_week=leads_week,
                history=history, stage=stage,
                previous_run=prev.isoformat() if prev else None)


def shadow_from_home(home):
    """The WP3 reports recomputed from the shared folder alone: today's published worklist and run.json, the dated
    snapshots and the Sheet's latest exports. Used by the four report scripts."""
    p = paths(home)
    run_path = os.path.join(p['out'], 'run.json')
    if not os.path.exists(run_path):
        raise SystemExit(f'No run found in {p["out"]}. Run radar/run_daily.py first.')
    with open(run_path, encoding='utf-8') as f:
        run = json.load(f)
    as_of = dt.date.fromisoformat(run['as_of'])
    cfg = Config(sheet_file(p, 'config.csv'))
    dev = bool(run.get('dev'))
    wl = read_csv_if(os.path.join(p['out'], f'worklist_{run["as_of"]}.csv')) or read_csv_if(
        os.path.join(p['out'], 'worklist.csv'))
    overrides = read_csv_if(sheet_file(p, 'overrides.csv', os.path.join(HERE, 'overrides.csv'), dev))
    check_log = read_csv_if(sheet_file(p, 'check_log.csv', os.path.join(HERE, 'check_log.csv'), dev))
    time_log = read_csv_if(sheet_file(p, 'time_log.csv'))
    sw = shadow_week(p, as_of, wl, cfg, overrides, check_log, time_log,
                     run['time_summary']['ledger_invoices_per_month'], read_csv_if(os.path.join(p['out'], 'leads.csv')),
                     read_many(p['from_app'], 'lead_overrides'), run.get('lane_history'))
    sw['daily_update'] = reports.daily_update(
        wl, sw['week'], run.get('collections_overrides_rejected', []) + run.get('lead_overrides_rejected', []),
        run.get('warnings', []), run.get('config_changes', []), sw['marks'], sw['lane_name'],
        notes=run.get('update_notes', []))
    sw['as_of'] = run['as_of']
    return sw


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--data', help='folder with the exports (data-room layout)')
    ap.add_argument('--home', default=os.environ.get('RADAR_HOME', DEFAULT_HOME), help='the shared Account Radar folder')
    ap.add_argument('--tickets', help='sanitised ticket file from Support (default <home>/in/tickets_sanitised.csv)')
    ap.add_argument('--runner', default=os.environ.get('RADAR_RUNNER', ''), help='name of the person running it')
    ap.add_argument('--dev', action='store_true',
                    help='development run on the data room: allows old exports, and sanitises the data-room tickets '
                         'with Support\'s sanitiser if no sanitised file is present')
    ap.add_argument('--dev-senders', action='store_true',
                    help='development only: also write Support\'s sender list (sanitise_tickets.py --senders), '
                         'which waits for the Head of Support\'s approval in production')
    ap.add_argument('--allow-stale', action='store_true', help='publish even if the exports are not from today')
    ap.add_argument('--propose-top50', action='store_true', help='write a top-50 proposal for the VP Finance and stop')
    a = ap.parse_args(argv)

    data_dir = a.data or (DATA_ROOM if a.dev else None)
    if not data_dir:
        ap.error('--data is required (or --dev for the data room)')
    p = paths(a.home)
    for d in p.values():
        os.makedirs(d, exist_ok=True)
    tickets = a.tickets or os.path.join(p['in'], 'tickets_sanitised.csv')
    cfg = Config(sheet_file(p, 'config.csv'))
    if a.dev and not a.tickets:
        n = sanitise_for_dev(os.path.join(DATA_ROOM, 'support', 'tickets.csv'), tickets, cfg['escalation_phrases'])
        print(f'[dev] Ran Support\'s sanitiser on the data-room tickets: {n} tickets -> {tickets}')
    if a.dev and a.dev_senders:
        with open(os.path.join(DATA_ROOM, 'support', 'tickets.csv'), newline='', encoding='utf-8') as f:
            sl = sanitiser().sender_list(list(csv.DictReader(f)))
        write_csv(os.path.join(p['in'], 'ticket_senders.csv'), sl, sanitiser().SENDER_COLUMNS)
        print(f'[dev] Wrote Support\'s sender list: {len(sl)} senders (no ticket text)')

    try:
        data = Data(data_dir, tickets)
    except LoadError as e:
        print(f'RUN STOPPED: {e}\nNothing was published. Message the COO today.', file=sys.stderr)
        return 2

    if a.propose_top50:
        act = sorted((c for c in data.customers if c['status'] == 'active'), key=lambda c: -float(c['current_arr']))
        out = os.path.join(p['out'], 'top50_PROPOSAL_for_VP_Finance.csv')
        write_csv(out, [dict(customer_id=c['customer_id'], name=c['name'], rank=i, arr=c['current_arr'],
                             confirmed_by='', confirmed_on='') for i, c in enumerate(act[:50], 1)])
        print(f'Proposal written to {out}. It is not used until the VP Finance confirms it in the Sheet.')
        return 0

    today = dt.date.today()
    warnings = []
    if data.as_of != today:
        msg = f'Exports are as of {data.as_of}, not today ({today}).'
        if not (a.dev or a.allow_stale):
            print(f'RUN STOPPED: {msg} Nothing was published. Message the COO today.', file=sys.stderr)
            return 3
        warnings.append(msg + (' Development data.' if a.dev else ' Published anyway (--allow-stale).'))

    for f in data.freshness():
        if f['days_behind'] is None or f['days_behind'] <= STALE_WARN_DAYS[f['source']]:
            continue
        msg = (f'The {f["source"]} export looks stale: its newest record is from {f["newest"]}, {f["days_behind"]} '
               f'days before the AR date ({data.as_of}).')
        if f['days_behind'] > STALE_STOP_DAYS[f['source']] and not (a.dev or a.allow_stale):
            print(f'RUN STOPPED: {msg} A stale file hides new disputes and payments. Nothing was published. '
                  'Message the COO today.', file=sys.stderr)
            return 5
        warnings.append(msg + (' Published anyway (--allow-stale).' if f['days_behind'] > STALE_STOP_DAYS[f['source']]
                               else ' Check the export.'))

    warnings += cfg.notes
    prev_run = os.path.join(p['out'], 'run.json')
    config_changed = config_changes(prev_run, cfg)
    lanes_seen = lane_history(prev_run, cfg)
    want_id = sanitiser().phrases_id(cfg['escalation_phrases'])
    if data.ticket_phrase_ids != {want_id}:
        warnings.append('The ticket file was marked with a different escalation-phrase list than the Config tab. '
                        'Ask Support to re-run the sanitiser with today\'s Config tab.')
    if not sanitiser_version_ok(data.ticket_versions):
        warnings.append(f'The ticket file was made by sanitiser version {", ".join(sorted(data.ticket_versions))}: it '
                        'damages ordinary words ("account owner") and lets a customer type a marker. Ask Support to '
                        'use radar/sanitise_tickets.py version 2.1.')
    if not a.dev:
        for name, what in (('overrides.csv', 'her agree/disagree marks are not applied'),
                           ('config.csv', 'the defaults are used'), ('done_log.csv', 'her Done ticks are not shown')):
            if not os.path.exists(os.path.join(p['from_sheet'], name)):
                warnings.append(f'The Sheet\'s export {name} is missing from from_sheet/: {what}. '
                                'Check the Sheet\'s 06:30 export.')
    top50 = sheet_file(p, 'top50.csv', os.path.join(HERE, 'top50.csv'), a.dev)
    if not top50:
        print('RUN STOPPED: the top-50 list is missing. It belongs to the VP Finance; '
              'use --propose-top50 to draft one.', file=sys.stderr)
        return 4
    t50 = top50_status(top50)
    if not t50['confirmed']:
        warnings.append('Top-50 list not yet confirmed by VP Finance.')
    sheet_overrides_path = sheet_file(p, 'overrides.csv', os.path.join(HERE, 'overrides.csv'), a.dev)
    sheet_overrides = read_csv_if(sheet_overrides_path)
    check_log = read_csv_if(sheet_file(p, 'check_log.csv', os.path.join(HERE, 'check_log.csv'), a.dev))
    time_log = read_csv_if(sheet_file(p, 'time_log.csv'))
    done_log = read_csv_if(sheet_file(p, 'done_log.csv'))

    # Decisions written by the web app (one file per person), merged here.
    lead_ovr, lead_rejected = merge_lead_overrides(read_many(p['from_app'], 'lead_overrides'))
    fix_state = merge_fix_confirmations(read_many(p['from_app'], 'fix_confirmations'))
    confirmed_aliases = [dict(name=n, customer_id=s['customer_id'], confirmations=len(s['confirmed_by']),
                              fix_type=fid.split(':')[0])
                         for fid, s in fix_state.items() if s['status'].startswith('confirmed') and s['customer_id']
                         for n in s['alias_names']]
    identity = Identity(data, confirmed_aliases)
    for al in identity.refused_aliases:
        warnings.append(f'Confirmed name "{al["name"]}" is not used for {al["customer_id"]}: {al["problem"]}.')

    # Views.
    coll = collections_rules.build_full(data, cfg, read_csv_if(top50), sheet_overrides, identity, lanes_seen, done_log)
    wl, coll_rejected = coll['rows'], coll['rejected']
    for r in coll_rejected:
        warnings.append(f'Collections override for {r.get("invoice_id")} not applied: {r["problem"]}.')
    update_notes = []
    if coll['archived']:
        update_notes.append(f'{len(coll["archived"])} earlier mark(s) are on invoices that are no longer overdue '
                            '(paid, credited or not due); they are kept in the log and not applied.')
    facts = customer360.build_facts(data, cfg, likely_paid={r['invoice_id'] for r in wl if r['rule'] == 'P1'})
    radar_rows, window_end = renewals.renewal_radar(data, cfg, facts)
    lead_rows, lead_bt, lead_fit = leads.triage(data, cfg, identity, lead_ovr)
    senders = read_sender_list(os.path.join(p['in'], 'ticket_senders.csv'))
    fixes = datafix.build(data, identity, senders)
    for f in fixes:
        s = fix_state.get(f['fix_id'])
        f['status'] = s['status'] if s else 'open'
        f['confirmed_by'] = ', '.join(s['confirmed_by']) if s else ''
        f['rejected_by'] = ', '.join(s['rejected_by']) if s else ''
        f['notes'] = ' | '.join(s['reasons']) if s else ''
        problems = [f'"{n}": {identity.alias_problem(n, f["customer_id"])}' for n in f['evidence'].split(';')
                    if f['fix_type'] in datafix.ALIAS_FIX_TYPES and n.strip() and f['customer_id']
                    and identity.alias_problem(n, f['customer_id'])]
        f['alias_note'] = ('Record it in HubSpot if you like, but Radar will not use it as a name for this customer: '
                           + '; '.join(problems) + '.') if problems else ''
    matcher_bt = matcher.backtest(data, identity)
    churn = renewals.churn_backtest(data, cfg)
    over = reports.override_summary(wl, float(cfg['override_rewrite_threshold']))
    sw = shadow_week(p, data.as_of, wl, cfg, sheet_overrides, check_log, time_log,
                     reports.invoices_per_month(data.invoices, data.as_of), lead_rows,
                     read_many(p['from_app'], 'lead_overrides'), lanes_seen)
    figures = acceptance(data, wl, facts, radar_rows, lead_bt, matcher_bt, fixes, identity)
    warnings += sw['stage']['warnings']
    drafts = stages.batch_drafts(wl, data.invoice_by_id, cfg, sw['stage']['effective'])
    approvals = batch_approvals(read_csv_if(sheet_file(p, 'batch_approvals.csv')), wl)

    # Search index for the 360 search box: ids, names, standard names, learned aliases, domains.
    from radar.lib.identity import std_name
    index = []
    for c in data.customers:
        for key in {c['customer_id'].lower(), c['name'].lower(), std_name(c['name']), (c['website'] or '').lower()}:
            if key:
                index.append(dict(key=key, customer_id=c['customer_id']))
    for raw, cid in identity.payer_variants():
        index.append(dict(key=raw.lower(), customer_id=cid))
    for al in confirmed_aliases:
        index.append(dict(key=al['name'].lower(), customer_id=al['customer_id']))

    out = p['out']
    stamp = data.as_of.isoformat()
    write_csv(os.path.join(out, f'worklist_{stamp}.csv'), wl, collections_rules.FIELDS)
    write_csv(os.path.join(out, 'worklist.csv'), wl, collections_rules.FIELDS)
    write_csv(os.path.join(out, 'customer_facts.csv'), list(facts.values()))
    write_csv(os.path.join(out, 'customer_invoices.csv'), customer360.customer_invoices(data))
    write_csv(os.path.join(out, 'customer_tickets.csv'), customer360.customer_tickets(data))
    write_csv(os.path.join(out, 'search_index.csv'), index, ['key', 'customer_id'])
    write_csv(os.path.join(out, 'renewals.csv'), radar_rows)
    write_csv(os.path.join(out, 'leads.csv'), lead_rows)
    write_csv(os.path.join(out, 'fixes.csv'), fixes)
    write_csv(os.path.join(out, 'receipts.csv'), coll['receipts'],
              ['payment_id', 'received_date', 'amount', 'method', 'payer_name', 'memo', 'customer_id', 'customer',
               'resolved_by', 'invoice_id', 'invoice_status', 'others', 'outcome'])
    write_csv(os.path.join(out, 'collections_overrides.csv'), sheet_overrides,
              ['invoice_id', 'verdict', 'lane', 'reason', 'who', 'date', 'original_lane', 'original_rule'])
    write_csv(os.path.join(out, 'batch_drafts.csv'),
              [dict(invoice_id=k, **v) for k, v in drafts.items()], ['invoice_id', 'template', 'draft', 'blocked'])
    write_csv(os.path.join(out, 'check_log.csv'), check_log, ['invoice_id', 'rule', 'minutes', 'outcome', 'note'])
    write_csv(os.path.join(out, 'time_log.csv'), time_log, ['date', 'type', 'minutes', 'invoice_id'])
    # Seeds for the Sheet's Config and Top-50 tabs (the Sheet uses them only while its tab is empty).
    write_csv(os.path.join(out, 'config_in_use.csv'),
              [dict(key=k, value=cfg[k], description=cfg.descriptions.get(k, '')) for k in cfg.defaults],
              ['key', 'value', 'description'])
    write_csv(os.path.join(out, 'top50_in_use.csv'), read_csv_if(top50),
              ['customer_id', 'name', 'rank', 'arr', 'confirmed_by', 'confirmed_on'])
    write_json(os.path.join(out, 'run.json'), dict(
        as_of=stamp, run_at=dt.datetime.now().isoformat(timespec='minutes'), runner=a.runner or 'unknown',
        dev=a.dev, data_dir=os.path.abspath(data_dir), warnings=warnings, top50=t50,
        collections_overrides_rejected=coll_rejected, collections_overrides_archived=len(coll['archived']),
        config_changes=config_changed, update_notes=update_notes,
        lanes=[dict(key=k, name=cfg[f'lane_name_{k}']) for k in collections_rules.LANE_KEYS], lane_history=lanes_seen,
        card_writeoffs=coll['writeoffs'],
        renewal_window_end=window_end.isoformat(), config=dict(cfg),
        lead_backtest=lead_bt, lead_fit=lead_fit, lead_overrides_rejected=lead_rejected,
        matcher_backtest=matcher_bt, churn_backtest=dict(
            churners=len(churn), under_half=sum(1 for c in churn if c['seat_use'] is not None and c['seat_use'] < 0.5),
            red=sum(1 for c in churn if c['badge_seat_only'] == 'red'), rows=churn,
            **renewals.seat_line_today(data, cfg)),
        override_summary=over, check_summary=reports.check_summary(check_log),
        time_summary=reports.time_summary(time_log, reports.invoices_per_month(data.invoices, data.as_of)),
        daily_update=reports.daily_update(wl, sw['week'], coll_rejected + lead_rejected, warnings, config_changed,
                                          sw['marks'], sw['lane_name'], notes=update_notes),
        stage=sw['stage'], override_history=sw['history'], batch_approvals=approvals,
        batch_drafts=dict(rows=len(drafts), rendered=sum(1 for d in drafts.values() if d['draft'])),
        week_overrides=sw['week'], week_lead_overrides=sw['leads_week'], time_model=sw['model'], time_sensitivity=sw['sensitivity'],
        shadow_week=sw['eow'], previous_run=sw['previous_run'],
        acceptance=figures, templates=templates.status_table(),
    ))
    run = json.load(open(os.path.join(out, 'run.json'), encoding='utf-8'))
    for name, text in (('daily_update.txt', shadow.update_as_text(run['daily_update'], stamp)),
                       ('shadow_week_report.txt', shadow.eow_as_text(sw['eow']) + '\n\n' + shadow.week_as_text(sw['week'])
                        + '\n' + shadow.leads_as_text(sw['leads_week'])
                        + '\n\n' + timemodel.as_text(sw['model']))):
        with open(os.path.join(out, name), 'w', encoding='utf-8') as f:
            f.write(text + '\n')
    print(f'Run as of {stamp} published to {out}')
    print(f'  collections {len(wl)} | renewals {len(radar_rows)} | leads {len(lead_rows)} | fixes {len(fixes)} '
          f'| customers {len(facts)}')
    for w in warnings:
        print(f'  WARNING: {w}')
    miss = [f['figure'] for f in figures if not f['ok']]
    print(f'  acceptance: {len(figures) - len(miss)} of {len(figures)} figures match the pitch'
          + (f'; differ: {", ".join(miss)}' if miss else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
