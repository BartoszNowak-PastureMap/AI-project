"""Shadow-week reporting data (WP3) for /reports and the scripts: overrides by rule and lane, Check closure,
time log, acceptance figures and the draft daily update. Every number comes from the run's own inputs."""
import collections
import statistics

OVERRIDE_REWRITE_AT = 0.15
FIN1_HOURS_PER_WEEK = 16   # docs/processes.md, FIN-1


def override_summary(worklist_rows, sheet_overrides):
    """Disagree rate = disagreements / reviewed rows (the lighter protocol: she marks only rows she touches).
    A row in the old overrides format (no verdict column) counts as a disagree."""
    rule_of = {r['invoice_id']: (r.get('original_rule') or r['rule'], r.get('original_lane') or r['lane'])
               for r in worklist_rows}
    shown = collections.Counter(rule_of.values())
    reviewed, disagreed = collections.Counter(), collections.Counter()
    seen = {}
    for o in sheet_overrides:
        if o.get('invoice_id') in rule_of:
            seen[o['invoice_id']] = o      # latest row per invoice
    for iid, o in seen.items():
        key = rule_of[iid]
        reviewed[key] += 1
        if (o.get('verdict') or 'disagree').strip().lower() == 'disagree':
            disagreed[key] += 1
    rows = []
    for (rule, lane), n in sorted(shown.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        rv, dg = reviewed[(rule, lane)], disagreed[(rule, lane)]
        rate = dg / rv if rv else None
        rows.append(dict(rule=rule, lane=lane, shown=n, reviewed=rv, disagreed=dg,
                         coverage=rv / n if n else 0, rate=rate,
                         rewrite=rate is not None and rate > OVERRIDE_REWRITE_AT))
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
                ledger_invoices_per_month=ledger_invoices_per_month, process_doc_invoices_per_month=450)


def daily_update(run, worklist_rows, override_rows, rejected_overrides, warnings):
    """Draft of the COO's short update. Order: what the tool got wrong, what went right, blockers.
    A person reads it and sends it."""
    wrong = [f'Rule {r["rule"]} ({r["lane"]}): {r["disagreed"]} of {r["reviewed"]} reviewed rows overridden'
             for r in override_rows if r['disagreed']]
    wrong += [f'Override for {o.get("invoice_id") or o.get("lead_id")} rejected: missing reason, name or date'
              for o in rejected_overrides]
    lanes = collections.Counter(r['lane'] for r in worklist_rows)
    right = [f'{len(worklist_rows)} overdue invoices placed in lanes: ' +
             ', '.join(f'{k} {v}' for k, v in lanes.most_common())]
    reviewed = sum(r['reviewed'] for r in override_rows)
    if reviewed:
        right.append(f'{reviewed - sum(r["disagreed"] for r in override_rows)} of {reviewed} reviewed rows agreed with.')
    return dict(wrong=wrong or ['No disagreements recorded yet.'], right=right, blockers=warnings or ['None.'])
