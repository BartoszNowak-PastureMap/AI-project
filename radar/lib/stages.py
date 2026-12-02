"""Collections stages (PITCH.md, WP9). Built switched off: everything here stays at stage 0 until the COO's decision is
recorded in the Config tab, and the stage's own conditions hold on this run's numbers.

  stage 0  shadow: Radar sends nothing (the default)
  stage 1  one-click batch: the AR Specialist approves the Standard lane in one action in the Sheet
  stage 2  auto-send: courtesy and 7-day Standard reminders and the day-8 and day-30 card notes

Batch approval and auto-send are separate COO decisions. Nothing in Radar sends anything: the send connection
(Gmail drafts through Apps Script, or a HubSpot send) is an external integration, built last. When it is built it
must ask may_send() for every message, and may_send() refuses everything outside the allowlist below.
"""
import re

from . import templates

STAGE_NAMES = {0: 'Shadow: Radar sends nothing', 1: 'One-click batch: the Standard lane approved in one action',
               2: 'Auto-send: listed reminders and card notes go out by themselves'}

# Lanes that never send by themselves, in code (PITCH.md: Top-50, Hold, Flag, Check never auto-send; VP review is
# the VP Finance's; Likely paid and Wait have nothing to send).
NEVER_SEND_LANES = frozenset({'top50', 'hold', 'flag', 'check', 'vp', 'paid', 'wait'})
# The only (lane, template) pairs auto-send may ever use. 'not_due' is the courtesy reminder for invoices not yet
# due, which the worklist does not list yet.
SEND_ALLOWLIST = frozenset({('standard', 'reminder_7_day'), ('card', 'card_day8_note'), ('card', 'card_day30_note'),
                            ('not_due', 'courtesy_reminder')})
# What batch approval (stage 1) covers: the Standard lane's 7- and 21-day reminders, each read by her first.
BATCH_LANES = frozenset({'standard'})
BATCH_TEMPLATES = ('reminder_7_day', 'reminder_21_day')
AUTO_SEND_GATE = 0.05
AUTO_SEND_WEEKS = 4

assert not {lane for lane, _ in SEND_ALLOWLIST} & NEVER_SEND_LANES, 'a never-send lane is on the allowlist'
assert not BATCH_LANES & NEVER_SEND_LANES


def may_send(lane_key, template_name, stage, folder=templates.DIR):
    """The one gate a future send connection must call. Returns (ok, reason)."""
    if lane_key in NEVER_SEND_LANES:
        return False, f'the {lane_key} lane never sends by itself'
    if (lane_key, template_name) not in SEND_ALLOWLIST:
        return False, f'{template_name} in the {lane_key} lane is not on the send allowlist'
    if stage < 2:
        return False, f'auto-send needs stage 2; this run is at stage {stage}'
    try:
        meta, _ = templates.load(template_name, folder)
    except (OSError, templates.TemplateBlocked) as e:
        return False, f'template {template_name} cannot be read: {e}'
    ok, why = templates.can_render(meta)
    return (True, 'allowed') if ok else (False, f'template {template_name}: {why}')


def _first_name(contact):
    m = re.match(r'\s*([^\s<]+)', contact or '')
    return m.group(1) if m and '@' not in m.group(1) else ''


def batch_template(row, cfg):
    return 'reminder_7_day' if int(row['days_past_due']) < cfg.num('reminder_second_day') else 'reminder_21_day'


def batch_drafts(worklist_rows, invoice_by_id, cfg, stage, folder=templates.DIR):
    """{invoice_id: dict(template, draft or blocked)} for the Standard rows, only from stage 1. A template renders only
    when it is approved; otherwise the row says why. Placeholders without data (payment link, sender) stay visible
    for the person to fill."""
    if stage < 1:
        return {}
    out = {}
    for r in worklist_rows:
        if r['lane_key'] not in BATCH_LANES:
            continue
        name = batch_template(r, cfg)
        inv = invoice_by_id.get(r['invoice_id'], {})
        fields = dict(invoice_number=r['invoice_id'], amount=f'${float(r["amount"]):,.2f}', due_date=inv.get('due_date', ''),
                      first_name=_first_name(r['contact']), company=r['customer'])
        try:
            out[r['invoice_id']] = dict(template=name, draft=templates.render(name, fields, folder), blocked='')
        except templates.TemplateBlocked as e:
            out[r['invoice_id']] = dict(template=name, draft='', blocked=str(e))
    return out


def stage_status(cfg, history, standard_rate_this_week, folder=templates.DIR):
    """Which stage this run is at, and why. history: one dict per completed or current shadow week with the
    override rate on what auto-send would send (shadow.weekly_history). The requested stage is held back to the
    highest stage whose conditions all hold, and each refused condition is listed."""
    requested = int(float(cfg['collections_stage'] or 0))
    table = {t['template']: t for t in templates.status_table(folder)}
    checks = []

    def check(stage, name, ok, detail):
        checks.append(dict(stage=stage, name=name, ok=bool(ok), detail=detail))

    d1 = cfg['stage1_decided_by'], cfg['stage1_decided_on']
    check(1, 'COO decision recorded', all(d1),
          f'Decided by {d1[0]} on {d1[1]}.' if all(d1) else 'stage1_decided_by and stage1_decided_on are blank.')
    thr = float(cfg['override_rewrite_threshold'])
    check(1, 'Overrides stay low on the Standard lane', standard_rate_this_week is None or standard_rate_this_week <= thr,
          'No reviewed Standard rows this week.' if standard_rate_this_week is None
          else f'{standard_rate_this_week:.0%} this week (line {thr:.0%}).')
    check(1, 'Batch templates approved', all(table.get(t, {}).get('renders') for t in BATCH_TEMPLATES),
          '; '.join(f'{t}: {"approved" if table.get(t, {}).get("renders") else table.get(t, {}).get("why", "missing")}'
                    for t in BATCH_TEMPLATES))
    d2 = cfg['stage2_decided_by'], cfg['stage2_decided_on']
    check(2, 'COO decision recorded (separate from batch)', all(d2),
          f'Decided by {d2[0]} on {d2[1]}.' if all(d2) else 'stage2_decided_by and stage2_decided_on are blank.')
    last = history[-AUTO_SEND_WEEKS:]
    good = [w for w in last if w['reviewed'] and w['rate'] < AUTO_SEND_GATE]
    check(2, f'Overrides under {AUTO_SEND_GATE:.0%} for {AUTO_SEND_WEEKS} weeks on what it would send',
          len(last) == AUTO_SEND_WEEKS and len(good) == AUTO_SEND_WEEKS,
          f'{len(good)} of the last {AUTO_SEND_WEEKS} weeks qualify ({len(history)} week(s) of history).')
    complaints = int(float(cfg['collections_complaints'] or 0))
    check(2, 'No complaints', complaints == 0, f'{complaints} complaint(s) recorded in the Config tab.')
    allow_templates = sorted({t for _, t in SEND_ALLOWLIST})
    check(2, 'Templates signed off by the VP Finance', all(table.get(t, {}).get('renders') for t in allow_templates),
          '; '.join(f'{t}: {"approved" if table.get(t, {}).get("renders") else "not approved"}' for t in allow_templates))
    told = cfg['account_managers_told_on']
    check(2, 'Account managers told first', bool(told), f'Told on {told}.' if told else 'account_managers_told_on is blank.')

    effective = 0
    for s in (1, 2):
        if requested >= s and all(c['ok'] for c in checks if c['stage'] <= s):
            effective = s
        else:
            break
    warnings = []
    if requested > effective:
        missing = [c['name'] for c in checks if c['stage'] <= requested and not c['ok']]
        warnings.append(f'Config asks for stage {requested}, but this run stays at stage {effective}: '
                        + '; '.join(missing) + '.')
    return dict(requested=requested, effective=effective, name=STAGE_NAMES[effective], checks=checks,
                warnings=warnings, send_connection='not built (external integration, built last)')
