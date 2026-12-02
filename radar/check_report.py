#!/usr/bin/env python3
"""End-of-shadow-week report on the Check lane. Reads check_log.csv (Priya fills one row per Check case; same tab in the Google Sheet).
Columns: invoice_id, rule (K1 ambiguous receipt / K2 solved dispute), minutes, outcome, note
Outcome vocabulary: no issue - chased | already paid | credit or reissue done | credit or reissue needed | still disputed | handed to AM | other
Usage: python3 radar/check_report.py [check_log.csv]
"""
import csv, collections, os, statistics, sys
path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), 'check_log.csv')
rows = [r for r in csv.DictReader(open(path)) if r.get('invoice_id')]
if not rows: sys.exit('check_log.csv has no rows yet')
for r in rows: r['m'] = float(r['minutes']) if r['minutes'].strip() else None
done = [r for r in rows if r['m'] is not None]
bucket = lambda m: 'closed in <=1 min' if m <= 1 else 'took 2-10 min' if m <= 10 else 'dragged (>10 min)'
print(f"{len(rows)} Check cases logged, {len(done)} with minutes ({len(rows)-len(done)} still open)\n")
for scope, rs in [('ALL', done)] + [(k, [r for r in done if r['rule'] == k]) for k in sorted({r['rule'] for r in done})]:
    c = collections.Counter(bucket(r['m']) for r in rs); n = len(rs)
    print(f"{scope}: n={n}, total {sum(r['m'] for r in rs):.0f} min, median {statistics.median(r['m'] for r in rs):.1f} min")
    for b in ('closed in <=1 min', 'took 2-10 min', 'dragged (>10 min)'):
        print(f"   {b:20} {c[b]:3}  {100*c[b]/n:4.0f}%")
print('\nOutcome by speed (what the quick ones turn out to be decides whether a rule can replace the check):')
t = collections.defaultdict(collections.Counter)
for r in done: t[r['outcome'] or '(blank)'][bucket(r['m'])] += 1
for o, c in sorted(t.items(), key=lambda kv: -sum(kv[1].values())):
    print(f"   {o:28} total {sum(c.values()):3} | <=1min {c['closed in <=1 min']:3} | 2-10 {c['took 2-10 min']:3} | >10 {c['dragged (>10 min)']:3}")
quick = sum(1 for r in done if r['m'] <= 1 and r['outcome'].startswith('no issue'))
print(f"\nCases closed in a minute with 'no issue - chased': {quick} of {len(done)}. These are the only ones a stricter rule could safely move to Standard.")
print("Cases needing a credit/reissue or still disputed are a billing-quality problem, not a collections-speed problem.")
