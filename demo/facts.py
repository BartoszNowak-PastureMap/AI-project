#!/usr/bin/env python3
"""Every figure the video shows or says, computed from the demo's exact copy of the run.

  demo/.venv/bin/python demo/facts.py        # writes demo/work/facts.json and prints it

The storyboard and the cards use {name} placeholders filled from here, so narration, captions and cards can never
drift from the data. EXPECTED pins the values the approved script was written against: if a re-run of Radar changes
one of them, this stops and names it, so the script is reviewed before anything is rendered.
"""
import csv
import json
import os
import re
import sys

DEMO = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(DEMO, 'work', 'drive', 'out')
FACTS = os.path.join(DEMO, 'work', 'facts.json')

# From documents rather than the run (source in the script's figures table).
STATIC = {
    'last_tool_weeks': 'six',             # docs/tool_stack.md:24 (Paidly, 2025)
    'card_writeoffs_all': '144',          # PITCH.md:34, every write-off since 2022 was a card invoice
    'payer_name_share': 'One payment in five',  # PITCH.md:42 (20%)
    'parked_hours': '58',                 # docs/processes.md: OPS-3 12, CS-2 12, CS-3 6, CS-5 3, SAL-1 22, OPS-2 3
    'disputes_prev': '13 · $306k',        # what Maya was told (COO_DISCUSSION.md, PITCH.md:33)
    'hours_baseline': '16',               # docs/processes.md FIN-1
}

EXPECTED = {
    'overdue_usd': '$633,245', 'overdue_n': '54', 'hold_n': '3', 'check_n': '12', 'standard_n': '10',
    'card_n': '16', 'unapplied_usd': '$87,335', 'unapplied_overdue_usd': '$78,348', 'matcher_n': '2,559',
    'matcher_right_pct1': '88.0%', 'matcher_wrong': '0', 'variants': '352', 'disputes_n': '14',
    'disputes_k': '$309k', 'writeoffs_70_n': '5', 'renewals_n': '123', 'red_n': '33', 'under_half_n': '30',
    'under_half_arr_usd': '$765,720', 'expansion_n': '19', 'churn_under_half': '39', 'churners': '43',
    'leads_n': '14,573', 'leads_flagged': '6,130', 'lead_precision': '100%', 'stale_n': '40', 'hours_model': '8',
    'jessop_usd': '$62,688', 'westbrook_usd': '$47,904', 'eastman_usd': '$3,264', 'thornfield_rank': '53',
    'castell_seat_pct': '39%',
}


def rows(name):
    with open(os.path.join(OUT, name), encoding='utf-8') as f:
        return list(csv.DictReader(f))


def usd(x):
    return f'${x:,.0f}'


def k(x):
    return f'${round(x / 1000):,}k'


def compute():
    run = json.load(open(os.path.join(OUT, 'run.json'), encoding='utf-8'))
    wl = rows('worklist.csv')
    rc = rows('receipts.csv')
    ren = rows('renewals.csv')
    fixes = rows('fixes.csv')
    by_id = {r['invoice_id']: r for r in wl}
    amt = lambda rs: sum(float(r['amount']) for r in rs)  # noqa: E731
    lane = lambda key: [r for r in wl if r['lane_key'] == key]  # noqa: E731

    disputes = [r for r in wl if r['rule'] in ('H1', 'K2')]
    unapplied_overdue = [p for p in rc if p['invoice_status'] == 'overdue']
    low = [r for r in ren if r['seat_use'] and float(r['seat_use']) < float(run['config']['seat_use_low'])]
    m = run['matcher_backtest']
    lb = run['lead_backtest']
    cb = run['churn_backtest']
    acc = {a['figure']: a['got'] for a in run['acceptance']}
    thornfield = re.search(r'rank (\d+)', by_id['INV-25862']['why']).group(1)
    castell = next(r for r in ren if r['customer_id'] == 'C1045')

    f = dict(STATIC)
    f.update(
        overdue_usd=usd(amt(wl)), overdue_k=k(amt(wl)), overdue_n=str(len(wl)),
        hold_n=str(len(lane('hold'))), check_n=str(len(lane('check'))), check_usd=usd(amt(lane('check'))),
        standard_n=str(len(lane('standard'))), card_n=str(len(lane('card'))), card_k=k(amt(lane('card'))),
        paid_n=str(len(lane('paid'))),
        unapplied_usd=usd(amt(rc)), unapplied_k=k(amt(rc)),
        unapplied_overdue_usd=usd(amt(unapplied_overdue)), unapplied_overdue_k=k(amt(unapplied_overdue)),
        matcher_n=f"{m['receipts']:,}", matcher_right_pct=f"{round(100 * m['shares']['right invoice'])}%",
        matcher_right_pct1=f"{100 * m['shares']['right invoice']:.1f}%", matcher_wrong=str(len(m['wrong_examples'])),
        variants=acc['Payer name variants'],
        disputes_n=str(len(disputes)), disputes_k=k(amt(disputes)),
        disputes_pct=f"{round(100 * amt(disputes) / amt(wl))}%",
        writeoffs_70_n=str(len(run['card_writeoffs'])),
        renewals_n=str(len(ren)), red_n=str(sum(1 for r in ren if r['health'] == 'red')),
        under_half_n=str(len(low)), under_half_arr_usd=usd(sum(float(r['arr']) for r in low)),
        under_half_arr_k=k(sum(float(r['arr']) for r in low)),
        expansion_n=str(sum(1 for r in rows('customer_facts.csv') if r['expansion'])),   # as the Renewals page counts
        churn_under_half=str(cb['under_half']), churners=str(cb['churners']),
        leads_n=f"{lb['leads']:,}", leads_flagged=f"{lb['flagged']:,}",
        lead_precision=f"{round(100 * lb['precision'])}%",
        stale_n=str(sum(1 for x in fixes if x['fix_type'] == 'stale_contact' and x['status'] == 'open')),
        hours_model=str(round(run['time_model']['on_baseline']['tool'])),
        hours_auto=f"{run['time_model']['on_baseline']['auto']:.1f}",
        jessop_usd=usd(float(by_id['INV-25784']['amount'])), westbrook_usd=usd(float(by_id['INV-25730']['amount'])),
        eastman_usd=usd(float(by_id['INV-25973']['amount'])), kingsway_usd=usd(float(by_id['INV-25852']['amount'])),
        thornfield_rank=thornfield, castell_seat_pct=f"{round(100 * float(castell['seat_use']))}%",
    )
    return f


def main():
    f = compute()
    bad = {key: (want, f.get(key)) for key, want in EXPECTED.items() if f.get(key) != want}
    if bad:
        for key, (want, got) in bad.items():
            print(f'CHANGED {key}: script says {want}, run says {got}', file=sys.stderr)
        sys.exit('The run no longer matches the approved script: review the script before rendering.')
    with open(FACTS, 'w', encoding='utf-8') as fh:
        json.dump(f, fh, indent=1)
    print(json.dumps(f, indent=1))


if __name__ == '__main__':
    main()
