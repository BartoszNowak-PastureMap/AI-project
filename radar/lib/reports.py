"""Shadow-week reporting data (WP3) for /reports and the scripts: overrides by rule and lane, Check closure,
time log, acceptance figures and the draft daily update. Every number comes from the run's own inputs."""
import collections
import statistics

OVERRIDE_REWRITE_AT = 0.15
FIN1_HOURS_PER_WEEK = 16   # docs/processes.md, FIN-1
PROCESS_DOC_INVOICES_PER_MONTH = 450   # docs/processes.md, FIN-1 volume


def override_summary(worklist_rows, threshold=OVERRIDE_REWRITE_AT):
    """Per rule and the lane the rule gave: rows shown, rows she reviewed (agree or disagree), disagreements.
    Disagree rate = disagreements / reviewed rows (the lighter protocol: she marks only rows she touches).
    An override is counted against the rule that fired when she made it (original_rule), if the Sheet recorded it."""
    shown, reviewed, disagreed = collections.Counter(), collections.Counter(), collections.Counter()
    lane_keys = {}
    for r in worklist_rows:
        key = (r.get('override_original_rule') or r['rule'], r['rule_lane'])
        lane_keys[r['rule_lane']] = r.get('rule_lane_key', '')
        shown[(r['rule'], r['rule_lane'])] += 1
        if r.get('override_verdict'):
            reviewed[key] += 1
            disagreed[key] += r['override_verdict'] == 'disagree'
    rows = []
    for (rule, lane) in sorted(set(shown) | set(reviewed), key=lambda k: (k[1], k[0])):
        n, rv, dg = shown[(rule, lane)], reviewed[(rule, lane)], disagreed[(rule, lane)]
        rate = dg / rv if rv else None
        rows.append(dict(rule=rule, lane=lane, lane_key=lane_keys.get(lane, ''), shown=n, reviewed=rv, disagreed=dg,
                         coverage=rv / n if n else 0, rate=rate, threshold=threshold,
                         rewrite=rate is not None and rate > threshold))
    return rows


def check_summary(check_log):
    """Same buckets and outcome vocabulary as radar/check_report.py."""
    rows = [r for r in check_log if r.get('invoice_id')]
    done = []
    for r in rows:
        try:
            done.append(dict(r, m=float(r['minutes'])))
        except (ValueError, KeyError, TypeError):
            pass
    bucket = lambda m: 'closed in <=1 min' if m <= 1 else 'took 2-10 min' if m <= 10 else 'dragged (>10 min)'
    buckets = collections.Counter(bucket(r['m']) for r in done)
    outcomes = collections.defaultdict(collections.Counter)
    for r in done:
        outcomes[r.get('outcome') or '(blank)'][bucket(r['m'])] += 1
    return dict(logged=len(rows), with_minutes=len(done), open=len(rows) - len(done),
                total_minutes=sum(r['m'] for r in done),
                median=statistics.median(r['m'] for r in done) if done else None,
                buckets=dict(buckets), outcomes={k: dict(v) for k, v in outcomes.items()},
                quick_no_issue=sum(1 for r in done if r['m'] <= 1 and (r.get('outcome') or '').startswith('no issue')))


def invoices_per_month(invoices, as_of, months=12):
    """Average invoices issued per month over the last twelve full months in the ledger."""
    end = as_of.replace(day=1)
    start = end.replace(year=end.year - 1)
    n = sum(1 for i in invoices if start.isoformat() <= i['issue_date'] < end.isoformat())
    return round(n / months)


def time_summary(time_log, ledger_invoices_per_month=None):
    rows = []
    for r in time_log:
        try:
            rows.append(dict(r, m=float(r['minutes'])))
        except (ValueError, KeyError, TypeError):
            pass
    by_type = collections.Counter()
    for r in rows:
        by_type[r.get('type') or '(blank)'] += r['m']
    days = sorted({r.get('date', '') for r in rows if r.get('date')})
    return dict(entries=len(rows), minutes=sum(r['m'] for r in rows), days=days,
                by_type=dict(by_type.most_common()), baseline_hours=FIN1_HOURS_PER_WEEK,
                ledger_invoices_per_month=ledger_invoices_per_month, process_doc_invoices_per_month=PROCESS_DOC_INVOICES_PER_MONTH)


def daily_update(worklist_rows, week, rejected_overrides, warnings, config_changes=(), marks=(), lane_name=None,
                 notes=()):
    """Draft of the COO's short update. Order: what the tool got wrong, what went right, blockers.
    marks are her Sheet marks since the previous run; week is shadow.week_overrides(); notes are plain facts for the
    'went right' part (e.g. marks archived because the invoice was paid). A person reads it and sends it."""
    lane_name = lane_name or {}
    by_id = {r['invoice_id']: r for r in worklist_rows}
    wrong = []
    for m in marks:
        if m['verdict'] != 'disagree':
            continue
        row = by_id.get(m['invoice_id'], {})
        rule = (m.get('original_rule') or '').strip() or row.get('rule', '?')
        was = (m.get('original_lane') or '').strip() or row.get('rule_lane', '?')
        to = (m.get('lane') or '').strip()
        who_cust = row.get('customer', "not on today's list")
        wrong.append(f'{m["invoice_id"]} ({who_cust}): rule {rule} put it in {was}'
                     + (f'; she moved it to {to}' if to else '; she disagreed and left the lane')
                     + f'. Her reason: "{(m.get("reason") or "").strip()}" ({(m.get("who") or "").strip()}, {m["day"]}).')
    for r in week.get('rows', []):
        if r['rewrite']:
            wrong.append(f'Rule {r["rule"]} ({r["lane"]}) is over the {week["threshold"]:.0%} line this week: '
                         f'{r["disagreed"]} of {r["reviewed"]} reviewed rows overridden. '
                         + ('Too few rows to rewrite on yet: the Radar team reads her reasons.' if r.get('few')
                            else 'To be rewritten.'))
    wrong += [f'Override for {o.get("invoice_id") or o.get("lead_id")} not applied: '
              f'{o.get("problem", "missing reason, name or date")}' for o in rejected_overrides]
    wrong += [f'{r["invoice_id"]}: {r["facts_changed"]}' for r in worklist_rows if r.get('facts_changed')]
    lanes = collections.Counter(r['lane'] for r in worklist_rows)
    right = [f'{len(worklist_rows)} overdue invoices placed in lanes: ' +
             ', '.join(f'{k} {v}' for k, v in lanes.most_common())]
    agreed = [m for m in marks if m['verdict'] == 'agree']
    if marks:
        right.append(f'Since the last update she marked {len(marks)} row(s): {len(agreed)} agreed, '
                     f'{len(marks) - len(agreed)} disagreed.')
    t = week.get('total') or {}
    if t.get('reviewed'):
        right.append(f'This week so far: {t["reviewed"] - t["disagreed"]} of {t["reviewed"]} reviewed rows agreed with '
                     f'({t["reviewed"]} of {t["shown"]} rows shown were reviewed).')
    right += list(config_changes)
    right += list(notes)
    blockers = [w for w in warnings if not w.startswith('Collections override')]   # already listed under wrong
    return dict(wrong=wrong or ['No disagreements recorded since the last update.'], right=right,
                blockers=blockers or ['None.'])
