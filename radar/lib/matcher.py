"""Receipt matcher back-test (WP4): hide the invoice ID on every applied historical bank receipt and match it again
with the strict rules the worklist uses, learning aliases only from earlier receipts (learned alias or exact name, exact amount, or the invoice number in the memo).
"""
import collections
import re

from .identity import compact

MEMO_INV = re.compile(r'(?:INV[-\s]?)?(2\d{4})\b')
BANK_METHODS = {'wire', 'ach', 'check', 'cheque'}


def backtest(data, identity):
    by_cust_amount = collections.defaultdict(list)
    for i in data.invoices:
        by_cust_amount[(i['customer_id'], round(float(i['amount']), 2))].append(i)
    by_number = {i['invoice_id'][-5:]: i for i in data.invoices}

    # Aliases are learned only from receipts received BEFORE the one being matched, as a live run would know them.
    applied = sorted((q for q in data.payments if q['invoice_id'] in data.invoice_by_id),
                     key=lambda q: (q['received_date'], q['payment_id']))
    learned = collections.defaultdict(collections.Counter)
    known_before = {}
    for q in applied:
        known_before[q['payment_id']] = learned[compact(q['payer_name'])].copy()
        learned[compact(q['payer_name'])][data.invoice_by_id[q['invoice_id']]['customer_id']] += 1

    def resolve_without(p):
        key = compact(p['payer_name'])
        counts = known_before[p['payment_id']]
        live = [c for c, n in counts.items() if n > 0]
        if len(live) == 1:
            return live[0]
        exact = identity.by_compact.get(key, set())
        return next(iter(exact)) if len(exact) == 1 else None

    results = collections.Counter()
    wrong = []
    receipts = [p for p in data.payments if p['invoice_id'] and p['method'].lower() in BANK_METHODS]
    for p in receipts:
        when = p['received_date']
        amt = round(float(p['amount']), 2)
        cid = resolve_without(p)
        m = MEMO_INV.search(p['memo'] or '')

        def is_open(i):
            return i['issue_date'] <= when and (not i['paid_date'] or i['paid_date'] >= when)

        cands = [i for i in by_cust_amount.get((cid, amt), []) if is_open(i)] if cid else []
        if m and m.group(1) in by_number:
            mi = by_number[m.group(1)]
            if round(float(mi['amount']), 2) == amt and is_open(mi) and mi not in cands:
                cands.append(mi)
        if not cid and not cands:
            results['unresolved payer'] += 1
        elif len(cands) == 1:
            if cands[0]['invoice_id'] == p['invoice_id']:
                results['right invoice'] += 1
            else:
                results['wrong invoice'] += 1
                wrong.append((p['payment_id'], p['payer_name'], cands[0]['invoice_id'], p['invoice_id']))
        elif len(cands) > 1:
            results['several candidates (Check)'] += 1
        else:
            results['no open invoice with that amount'] += 1
    n = len(receipts)
    return dict(receipts=n, counts=dict(results),
                shares={k: v / n for k, v in results.items()} if n else {}, wrong_examples=wrong[:10])
