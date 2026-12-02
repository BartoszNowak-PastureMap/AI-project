"""Shadow-week reports (WP3): the week's override report, the daily update to the COO and the end-of-week page.

Inputs are files the morning run already has:
  out/worklist_<date>.csv     one snapshot per run: what the tool showed that day
  from_sheet/overrides.csv    her marks (agree or disagree, reason, who, date, the rule and lane at the time)
  from_sheet/check_log.csv    one row per Check case
  from_sheet/time_log.csv     one line per touch
  from_sheet/monday_baseline.csv  her Monday guess of how the 16 hours split by step
Every figure is computed from these. Nothing is sent: a person reads the update and sends it.
"""
import collections
import datetime as dt
import glob
import os
import re

from radar.lib import reports, timemodel
from radar.lib.collections_rules import lane_key_for

AUTO_SEND_GATE = 0.05           # PITCH.md stage 2: overrides under 5% for four weeks
AUTO_SEND_WEEKS = 4
AUTO_SEND_LANES = ('standard', 'card')   # what stage 2 would send: Standard reminders, day-8 and day-30 card notes
SNAPSHOT = re.compile(r'worklist_(\d{4}-\d{2}-\d{2})\.csv$')

# The Monday tab's steps (radar/sheets/collections.gs BASELINE_STEPS) and the time-log types that belong to each.
STEP_TYPES = collections.OrderedDict([
    ('Export the AR aging report', ['worklist review']),
    ('Check each account for a dispute or escalation', ['dispute or hold', 'Check case']),
    ('Write reminder emails', ['reminder email']),
    ('Phone the largest overdue accounts', ['phone call']),
    ('Agree and log payment plans', ['payment plan']),
    ('Escalate stuck accounts to the VP Finance', ['escalation to VP Finance']),
    ('Follow up failed card payments', ['card failure']),
    ('Other', ['top-50 note', 'receipt matching', 'other']),
])
TYPE_STEP = {t: s for s, ts in STEP_TYPES.items() for t in ts}


def _date(s):
    try:
        return dt.date.fromisoformat((s or '').strip()[:10])
    except ValueError:
        return None


def week_start(as_of, configured=''):
    """(first day of the current shadow week, week number). With a configured start the weeks run in 7-day blocks
    from it; otherwise the week is the run's Monday-to-date and counts as week 1."""
    d = _date(configured)
    if d and d <= as_of:
        n = (as_of - d).days // 7
        return d + dt.timedelta(days=7 * n), n + 1
    return as_of - dt.timedelta(days=as_of.weekday()), 1


def snapshots(out_dir):
    """{date: path} for every dated worklist snapshot in out/."""
    found = {}
    for p in glob.glob(os.path.join(out_dir, 'worklist_*.csv')):
        m = SNAPSHOT.search(os.path.basename(p))
        if m and _date(m.group(1)):
            found[_date(m.group(1))] = p
    return dict(sorted(found.items()))


def previous_run_date(snapshot_dates, as_of):
    earlier = [d for d in snapshot_dates if d < as_of]
    return max(earlier) if earlier else None


# ---------------------------------------------------------------- overrides over the week
def _valid_marks(override_log, start, end):
    """Her marks dated in [start, end], latest per invoice. Rows a run would reject are counted separately."""
    latest, skipped = {}, 0
    for r in override_log:
        iid, d = (r.get('invoice_id') or '').strip(), _date(r.get('date'))
        if not iid or not d or not (start <= d <= end):
            continue
        verdict = (r.get('verdict') or 'disagree').strip().lower()
        if verdict not in ('agree', 'disagree') or not (r.get('who') or '').strip() or (
                verdict == 'disagree' and not (r.get('reason') or '').strip()):
            skipped += 1
            continue
        latest[iid] = dict(r, verdict=verdict, day=d)
    return latest, skipped


MIN_REVIEWED = 5      # below this many reviewed rows a rate over the line is shown, but is too few to rewrite on


def week_overrides(snapshot_rows, override_log, lane_name, start, end, threshold=reports.OVERRIDE_REWRITE_AT,
                   aliases=None):
    """snapshot_rows: {date: [worklist rows]}. Rows shown = distinct invoices the tool showed under each rule and
    lane during the week. Reviewed = invoices she marked agree or disagree that week (her latest mark), counted
    against the rule and lane the Sheet recorded when she marked it (a lane renamed since is found through aliases:
    {old name in lower case: key}). Rate = disagreements / reviewed."""
    shown = collections.defaultdict(set)
    seen = {}                                   # invoice -> (rule, lane_key) as last shown in the week
    days = sorted(d for d in snapshot_rows if start <= d <= end)
    for d in days:
        for r in snapshot_rows[d]:
            k = (r['rule'], r['rule_lane_key'])
            shown[k].add(r['invoice_id'])
            seen[r['invoice_id']] = k
    marks, skipped = _valid_marks(override_log, start, end)
    reviewed, disagreed = collections.defaultdict(set), collections.defaultdict(set)
    disagreements = []
    for iid, m in marks.items():
        rule = (m.get('original_rule') or '').strip() or (seen.get(iid) or ('?', ''))[0]
        lane = lane_key_for(m.get('original_lane'), lane_name, aliases) or (seen.get(iid) or ('', ''))[1]
        reviewed[(rule, lane)].add(iid)
        if m['verdict'] == 'disagree':
            disagreed[(rule, lane)].add(iid)
            disagreements.append(dict(invoice_id=iid, rule=rule, lane=lane_name.get(lane, lane), lane_key=lane,
                                      to_lane=(m.get('lane') or '').strip(), reason=(m.get('reason') or '').strip(),
                                      who=(m.get('who') or '').strip(), date=m['day'].isoformat()))
    order = list(lane_name)
    rows = []
    for k in sorted(set(shown) | set(reviewed), key=lambda k: (order.index(k[1]) if k[1] in order else 99, k[0])):
        n, rv, dg = len(shown[k]), len(reviewed[k]), len(disagreed[k])
        rate = dg / rv if rv else None
        rows.append(dict(rule=k[0], lane_key=k[1], lane=lane_name.get(k[1], k[1]), shown=n, reviewed=rv, disagreed=dg,
                         coverage=rv / n if n else None, rate=rate, rewrite=rate is not None and rate > threshold,
                         few=rv < MIN_REVIEWED))
    lanes = []
    for lk in order:
        rs = [r for r in rows if r['lane_key'] == lk]
        if not rs:
            continue
        n, rv, dg = (sum(r[f] for r in rs) for f in ('shown', 'reviewed', 'disagreed'))
        lanes.append(dict(lane_key=lk, lane=lane_name[lk], shown=n, reviewed=rv, disagreed=dg,
                          coverage=rv / n if n else None, rate=dg / rv if rv else None,
                          rewrite=bool(rv) and dg / rv > threshold, few=rv < MIN_REVIEWED,
                          rules=[r['rule'] for r in rs]))
    tot_rv, tot_dg, tot_n = (sum(r[f] for r in rows) for f in ('reviewed', 'disagreed', 'shown'))
    return dict(start=start.isoformat(), end=end.isoformat(), days=[d.isoformat() for d in days], rows=rows,
                lanes=lanes, threshold=threshold, skipped=skipped,
                disagreements=sorted(disagreements, key=lambda x: (x['date'], x['invoice_id'])),
                total=dict(shown=tot_n, reviewed=tot_rv, disagreed=tot_dg, coverage=tot_rv / tot_n if tot_n else None,
                           rate=tot_dg / tot_rv if tot_rv else None),
                rewrite_rules=[r['rule'] for r in rows if r['rewrite']],
                few_rules=[r['rule'] for r in rows if r['rewrite'] and r['few']], min_reviewed=MIN_REVIEWED)


def weekly_history(snapshot_rows, override_log, lane_name, first_start, as_of, threshold=reports.OVERRIDE_REWRITE_AT,
                   lanes=AUTO_SEND_LANES, aliases=None):
    """One entry per 7-day week from first_start to as_of: the override rate on the lanes auto-send would send from.
    The auto-send gate needs four weeks in a row under 5%."""
    out = []
    ws = first_start
    while ws <= as_of:
        we = min(ws + dt.timedelta(days=6), as_of)
        w = week_overrides({d: r for d, r in snapshot_rows.items() if ws <= d <= we}, override_log, lane_name, ws, we,
                           threshold, aliases)
        sel = [l for l in w['lanes'] if l['lane_key'] in lanes]
        rv, dg = sum(l['reviewed'] for l in sel), sum(l['disagreed'] for l in sel)
        out.append(dict(week_start=ws.isoformat(), week_end=we.isoformat(), complete=(we - ws).days == 6,
                        reviewed=rv, disagreed=dg, rate=dg / rv if rv else None))
        ws += dt.timedelta(days=7)
    return out


def week_lead_overrides(lead_rows, override_rows, start, end, threshold=reports.OVERRIDE_REWRITE_AT):
    """The SDR's lead overrides (from_app/lead_overrides_<name>.csv) by lead rule. The SDR sees every lead in the
    triage list, so the rate is overrides this week / leads in the list under that rule."""
    rule_of = {r['lead_id']: (r['rule'], r['original_lane']) for r in lead_rows}
    shown = collections.Counter(rule_of.values())
    latest = {}
    for o in sorted(override_rows, key=lambda r: r.get('date', '')):
        d = _date(o.get('date'))
        if (d and start <= d <= end and o.get('lead_id') and o.get('lane') and (o.get('reason') or '').strip()
                and o.get('who')):
            latest[o['lead_id']] = dict(o, day=d.isoformat())
    over = collections.Counter()
    items = []
    for lid, o in latest.items():
        k = rule_of.get(lid, (o.get('original_rule') or '?', o.get('original_lane') or '?'))
        over[k] += 1
        items.append(dict(lead_id=lid, rule=k[0], lane=k[1], to_lane=o['lane'], reason=o['reason'].strip(),
                          who=o['who'], date=o['day']))
    rows = []
    for k in sorted(set(shown) | set(over), key=lambda k: (k[1], k[0])):
        n, ov = shown[k], over[k]
        rate = ov / n if n else None
        rows.append(dict(rule=k[0], lane=k[1], shown=n, overridden=ov, rate=rate,
                         rewrite=rate is not None and rate > threshold))
    return dict(rows=rows, overrides=sorted(items, key=lambda x: (x['date'], x['lead_id'])), threshold=threshold,
                total=dict(shown=sum(shown.values()), overridden=sum(over.values())))


def new_marks(override_log, since, until):
    """Marks dated from the previous run's date up to, not including, this run's date, for the daily update. Each
    date falls in exactly one run's window, so no mark is reported twice (a mark made this morning before the run is
    reported tomorrow)."""
    out = []
    for r in override_log:
        d = _date(r.get('date'))
        if d and since <= d < until and (r.get('invoice_id') or '').strip():
            out.append(dict(r, verdict=(r.get('verdict') or 'disagree').strip().lower(), day=d.isoformat()))
    return out


# ---------------------------------------------------------------- hours
def measured_hours(time_log, start, end, baseline_hours=reports.FIN1_HOURS_PER_WEEK):
    entries = []
    for r in time_log:
        d = _date(r.get('date'))
        try:
            m = float(r.get('minutes') or '')
        except ValueError:
            continue
        if d and start <= d <= end and m >= 0:
            entries.append(dict(r, m=m, d=d))
    days = sorted({e['d'] for e in entries})
    minutes = sum(e['m'] for e in entries)
    by_step = collections.OrderedDict((s, 0.0) for s in STEP_TYPES)
    unknown = collections.Counter()
    for e in entries:
        step = TYPE_STEP.get((e.get('type') or '').strip())
        if step:
            by_step[step] += e['m'] / 60
        else:
            unknown[(e.get('type') or '(blank)').strip()] += e['m']
    if unknown:
        by_step['Other'] += sum(unknown.values()) / 60
    hours = minutes / 60
    full_week = hours / len(days) * timemodel.WORKING_DAYS if days else None
    flags = collections.Counter()
    for e in entries:
        for f in ('top50', 'disputed', 'card'):
            if str(e.get(f) or '').strip().lower() in ('yes', 'true', '1', 'y'):
                flags[f] += e['m'] / 60
    return dict(entries=len(entries), days=[d.isoformat() for d in days], hours=hours,
                per_day=hours / len(days) if days else None, full_week=full_week,
                projected=bool(days) and len(days) < timemodel.WORKING_DAYS, baseline_hours=baseline_hours,
                against_baseline=full_week / baseline_hours if full_week is not None else None,
                by_step=[dict(step=k, hours=v) for k, v in by_step.items()], unknown_types=sorted(unknown),
                flagged_hours=dict(flags))


def monday_baseline(rows):
    """Her Monday guess: {step: hours}. Empty until she saves it in the Sheet."""
    steps, who, when = collections.OrderedDict(), '', ''
    for r in rows:
        s = (r.get('step') or '').strip()
        try:
            h = float(r.get('hours') or '')
        except ValueError:
            continue
        if s:
            steps[s] = h
            who, when = r.get('saved_by') or who, r.get('saved_on') or when
    return dict(steps=steps, total=sum(steps.values()), saved_by=who, saved_on=when, saved=bool(steps))


# ---------------------------------------------------------------- the end-of-week page
def end_of_week(week, hours, baseline, check, model, weeks_run=1):
    """The COO's one page. Order as in PITCH.md: measured hours against the 16, override rate by lane, how the
    Check cases closed; then the projection for the two separate decisions."""
    steps = []
    for s in STEP_TYPES:
        measured = next(x['hours'] for x in hours['by_step'] if x['step'] == s)
        model_today = next((x['today'] for x in model['by_step'] if x['step'] == s), None)
        steps.append(dict(step=s, guess=baseline['steps'].get(s), measured=measured if hours['entries'] else None,
                          model_today=model_today))
    # With a time log, each scenario is also projected from her measured week: her hours per step, times the model's
    # ratio for that step (scenario over today). This uses her measured minutes without trusting the model's counts.
    on_measured = None
    if hours['entries'] and hours['hours']:
        scale = hours['full_week'] / hours['hours']
        on_measured = {}
        for sc in timemodel.SCENARIOS:
            total = 0.0
            for st in model['by_step']:
                measured = next(x['hours'] for x in hours['by_step'] if x['step'] == st['step'])
                total += measured * scale * (st[sc] / st['today'] if st['today'] else 1.0)
            on_measured[sc] = total
    gate_lanes = [l for l in week['lanes'] if l['lane_key'] in AUTO_SEND_LANES]
    g_rv = sum(l['reviewed'] for l in gate_lanes)
    g_rate = sum(l['disagreed'] for l in gate_lanes) / g_rv if g_rv else None
    std = next((l for l in week['lanes'] if l['lane_key'] == 'standard'), None)
    decisions = [
        dict(name='Batch approval (stage 1)', hours=model['totals']['batch'], on_baseline=model['on_baseline']['batch'],
             on_measured=on_measured and on_measured['batch'],
             gate='Overrides stay low on the Standard lane.',
             evidence=(f'Standard lane: {std["disagreed"]} of {std["reviewed"]} reviewed rows overridden'
                       + (f' ({std["rate"]:.0%}).' if std['rate'] is not None else '.')) if std
             else 'No Standard rows this week.',
             met=None if not std or std['rate'] is None else std['rate'] <= week['threshold']),
        dict(name='Auto-send (stage 2)', hours=model['totals']['auto'], on_baseline=model['on_baseline']['auto'],
             on_measured=on_measured and on_measured['auto'],
             gate=f'Overrides under {AUTO_SEND_GATE:.0%} for {AUTO_SEND_WEEKS} weeks on what it would send, no '
                  f'complaints, templates signed off by the VP Finance, account managers told first.',
             evidence=(f'Standard and card lanes: {g_rate:.0%} of {g_rv} reviewed rows overridden. Week {weeks_run} of '
                       f'{AUTO_SEND_WEEKS}.') if g_rate is not None else
             f'No reviewed rows in the Standard or card lanes yet. Week {weeks_run} of {AUTO_SEND_WEEKS}.',
             met=False if weeks_run < AUTO_SEND_WEEKS or g_rate is None else g_rate < AUTO_SEND_GATE),
    ]
    return dict(week=dict(start=week['start'], end=week['end'], days=week['days']), hours=hours, baseline=baseline,
                steps=steps, on_measured=on_measured, overrides=dict(lanes=week['lanes'], total=week['total'], threshold=week['threshold'],
                                            rewrite_rules=week['rewrite_rules'], few_rules=week.get('few_rules', []),
                                            min_reviewed=week.get('min_reviewed', MIN_REVIEWED)),
                check=check, decisions=decisions,
                model=dict(totals=model['totals'], on_baseline=model['on_baseline'], ratio=model['ratio'],
                           measured_share=model['measured_share'], volume=model['volume']),
                missing=[m for m, ok in [
                    ('Time log: no entries this week, so hours are the model\'s, all assumed.', hours['entries']),
                    ('Monday baseline guess not saved in the Sheet.', baseline['saved']),
                    ('No overrides marked this week.', week['total']['reviewed']),
                    ('No Check cases logged.', check.get('logged')),
                    ('Monthly invoice count not yet sent by the VP Finance; volume assumed from the ledger.',
                     model['volume']['measured'])] if not ok])


def _pct(x):
    return '-' if x is None else f'{x:.0%}'


def week_as_text(week):
    lines = [f'OVERRIDES, {week["start"]} to {week["end"]} ({len(week["days"])} run(s))',
             f'Disagree rate = disagreements / rows she reviewed. Under the lighter protocol she marks only the rows '
             f'she touches, so coverage is shown. Above {week["threshold"]:.0%} the rule is rewritten; with fewer than '
             f'{week.get("min_reviewed", MIN_REVIEWED)} reviewed rows the rate is too few to rewrite on, so her '
             'reasons are read first.', '',
             f'{"Lane":24} {"Rule":5} {"Shown":>5} {"Reviewed":>8} {"Coverage":>8} {"Disagreed":>9} {"Rate":>5}']
    for r in week['rows']:
        lines.append(f'{r["lane"][:24]:24} {r["rule"]:5} {r["shown"]:5} {r["reviewed"]:8} {_pct(r["coverage"]):>8} '
                     f'{r["disagreed"]:9} {_pct(r["rate"]):>5}'
                     + (('  REWRITE?' + f' (only {r["reviewed"]} reviewed)') if r['rewrite'] and r.get('few')
                        else '  REWRITE' if r['rewrite'] else ''))
    t = week['total']
    lines.append(f'{"All":24} {"":5} {t["shown"]:5} {t["reviewed"]:8} {_pct(t["coverage"]):>8} {t["disagreed"]:9} '
                 f'{_pct(t["rate"]):>5}')
    if week['disagreements']:
        lines += ['', 'Her disagreements:']
        lines += [f'  {d["date"]} {d["invoice_id"]} ({d["rule"]}, {d["lane"]}'
                  + (f' -> {d["to_lane"]}' if d['to_lane'] else '') + f'): {d["reason"]} ({d["who"]})'
                  for d in week['disagreements']]
    if week['skipped']:
        lines.append(f'\n{week["skipped"]} mark(s) not counted: missing verdict, name or reason.')
    return '\n'.join(lines)


def leads_as_text(lw):
    lines = ['', 'LEAD OVERRIDES this week (the SDR sees every lead, so rate = overrides / leads in the list)',
             f'{"Lane":20} {"Rule":14} {"Leads":>5} {"Overridden":>10} {"Rate":>5}']
    for r in lw['rows']:
        lines.append(f'{r["lane"][:20]:20} {r["rule"][:14]:14} {r["shown"]:5} {r["overridden"]:10} {_pct(r["rate"]):>5}'
                     + ('  REWRITE' if r['rewrite'] else ''))
    lines += [f'  {o["date"]} {o["lead_id"]} ({o["rule"]}, {o["lane"]} -> {o["to_lane"]}): {o["reason"]} ({o["who"]})'
              for o in lw['overrides']]
    return '\n'.join(lines)


def update_as_text(du, as_of):
    lines = [f'Account Radar, daily update for {as_of} (draft: read, edit, then send)', '',
             'What the tool got wrong:']
    lines += [f'- {x}' for x in du['wrong']]
    lines += ['', 'What went right:'] + [f'- {x}' for x in du['right']]
    lines += ['', 'Blockers:'] + [f'- {x}' for x in du['blockers']]
    return '\n'.join(lines)


def eow_as_text(eow):
    h, w = eow['hours'], eow['week']
    lines = [f'SHADOW WEEK, {w["start"]} to {w["end"]}: one page for the COO', '']
    lines.append('1. Measured hours against the 16')
    if h['entries']:
        lines.append(f'   Logged {h["hours"]:.1f} h over {len(h["days"])} day(s); '
                     + (f'about {h["full_week"]:.1f} h for a full week at that pace' if h['projected']
                        else f'{h["full_week"]:.1f} h for the week') + f' ({_pct(h["against_baseline"])} of 16).')
    else:
        lines.append('   No time log this week. The figures below are the model\'s, on assumed minutes.')
    b = eow['baseline']
    lines.append(f'   {"Step":48} {"Her guess":>9} {"Measured":>8} {"Model":>6}')
    for s in eow['steps']:
        f = lambda x: '-' if x is None else f'{x:.1f}'
        lines.append(f'   {s["step"]:48} {f(s["guess"]):>9} {f(s["measured"]):>8} {f(s["model_today"]):>6}')
    if b['saved']:
        lines.append(f'   Her baseline guess totals {b["total"]:.0f} h (saved by {b["saved_by"]} on {b["saved_on"]}).')
    o = eow['overrides']
    lines += ['', '2. Override rate by lane']
    for l in o['lanes']:
        lines.append(f'   {l["lane"][:30]:30} {l["disagreed"]:3} of {l["reviewed"]:3} reviewed ({_pct(l["rate"])}), '
                     f'{l["shown"]} shown' + ('  REWRITE' if l['rewrite'] else ''))
    lines.append(f'   All lanes: {_pct(o["total"]["rate"])} of {o["total"]["reviewed"]} reviewed; coverage '
                 f'{_pct(o["total"]["coverage"])}.')
    c = eow['check']
    lines += ['', '3. How the Check cases closed']
    if c.get('logged'):
        bk = c['buckets']
        lines.append(f'   {c["logged"]} logged: {bk.get("closed in <=1 min", 0)} closed in a minute, '
                     f'{bk.get("took 2-10 min", 0)} took 2-10 minutes, {bk.get("dragged (>10 min)", 0)} dragged. '
                     f'{c["quick_no_issue"]} closed in a minute as "no issue - chased".')
    else:
        lines.append('   No Check cases logged.')
    lines += ['', 'The two decisions (separate):']
    for d in eow['decisions']:
        lines.append(f'   {d["name"]}: about {d["on_baseline"]:.1f} h on the 16-hour baseline'
                     + (f', {d["on_measured"]:.1f} h on her measured week' if d['on_measured'] is not None else '')
                     + f' ({d["hours"]:.1f} h modelled). Gate: {d["gate"]} {d["evidence"]}')
    m = eow['model']
    lines.append(f'   Measured share of the model: {_pct(m["measured_share"]["today"])}; volume '
                 f'{m["volume"]["per_month"]:.0f} a month ({"measured" if m["volume"]["measured"] else "assumed"}).')
    if eow['missing']:
        lines += ['', 'Missing:'] + [f'   - {x}' for x in eow['missing']]
    return '\n'.join(lines)
