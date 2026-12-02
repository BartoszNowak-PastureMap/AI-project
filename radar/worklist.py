#!/usr/bin/env python3
"""Collections worklist: puts every overdue invoice in a lane, with the reason shown.
Read-only: reads the CSV exports, writes worklist.csv / worklist.html into RADAR_OUT (default radar/out/). Sends nothing.
Usage: TICKETS_CSV=<sanitised tickets> python3 radar/worklist.py [data_room_dir]
       Normally run through radar/run_daily.py, which sets everything below.
Tickets:   TICKETS_CSV must be the sanitised export from Support (radar/sanitise_tickets.py). There is no default:
           full ticket text never leaves Support.
Overrides: RADAR_OVERRIDES (default radar/overrides.csv): invoice_id,lane,reason,who,date. They win over every rule.
Config:    RADAR_TOP50 (default radar/top50.csv) is the named top-50 list, owned and confirmed by the VP Finance.
           If it is missing the run stops; it is never rebuilt silently.
"""
import csv, collections, html, os, re, sys, datetime as dt

DATA = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), '..', 'ledgerline-data-room')
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get('RADAR_OUT') or os.path.join(HERE, 'out')
os.makedirs(OUT, exist_ok=True)
ASOF = dt.date(2026, 10, 31)
R = lambda f: list(csv.DictReader(open(os.path.join(DATA, f), newline='')))
norm = lambda s: re.sub(r'[^a-z0-9]', '', s.lower().replace('&', 'and').replace('+', 'and'))
money = lambda x: f"${float(x):,.0f}"

cust = {c['customer_id']: c for c in R('customers/customers.csv')}
contacts = R('customers/contacts.csv')
if not os.environ.get('TICKETS_CSV'):
    sys.exit('TICKETS_CSV is not set. Give the sanitised ticket export from Support; full ticket text is never read.')
tickets = R(os.environ['TICKETS_CSV'])   # the sanitised export from Support
if 'requester_email' in (tickets[0] if tickets else {}):
    sys.exit('TICKETS_CSV looks like the full Zendesk export. Use the sanitised export from Support.')
invoices = R('finance/invoices.csv'); INV = {i['invoice_id']: i for i in invoices}
payments = R('finance/payments.csv'); ar = R('finance/ar_aging.csv')

# ---------- config: named top-50 list ----------
top_path = os.environ.get('RADAR_TOP50') or os.path.join(HERE, 'top50.csv')
if not os.path.exists(top_path):
    sys.exit(f'Top-50 list not found at {top_path}. The list belongs to the VP Finance; the run stops rather than guess.')
TOP = {r['customer_id']: int(r['rank']) for r in csv.DictReader(open(top_path))}
rank_of = lambda cid: TOP.get(cid)
_act = sorted((c for c in cust.values() if c['status'] == 'active'), key=lambda c: -float(c['current_arr']))
ARR_RANK = {c['customer_id']: i for i, c in enumerate(_act, 1)}
WATCH_RANK = 75   # accounts ranked 51-75 by ARR are treated like top-50 (policy line is a knife-edge: #50 vs #52 differ by $2k)

ov_path = os.environ.get('RADAR_OVERRIDES') or os.path.join(HERE, 'overrides.csv')
OVR = ({r['invoice_id']: r for r in csv.DictReader(open(ov_path)) if r.get('invoice_id')}
       if os.path.exists(ov_path) else {})

# ---------- payer-name aliases learned from history ----------
alias = collections.defaultdict(collections.Counter)
for p in payments:
    if p['invoice_id'] in INV:
        alias[norm(p['payer_name'])][INV[p['invoice_id']]['customer_id']] += 1
cust_by_norm = collections.defaultdict(set)
for c in cust.values(): cust_by_norm[norm(c['name'])].add(c['customer_id'])
def resolve(payer):
    """payer name -> (customer_id, how) or (None, None). Learned alias first, then exact normalised name.
    Looser suffix matching was dropped: it mis-assigned 4 of 2,559 historical receipts. Unresolved payers go to a person."""
    n = norm(payer); a = alias.get(n)
    if a and len(a) == 1: return next(iter(a)), 'alias'
    if len(cust_by_norm.get(n, ())) == 1: return next(iter(cust_by_norm[n])), 'name'
    return None, None

# ---------- rules ----------
ESC = re.compile(r'\b(legal|lawyer|attorney|solicitor|regulator|chargeback|cancel(l?ation)?|terminate|ombudsman)\b', re.I)
open_t = collections.defaultdict(list)
for t in tickets:
    if t['status'] in ('open', 'pending'): open_t[t['customer_id']].append(t)
recent_t = collections.defaultdict(list)
for t in tickets:
    if t['created_at'][:10] >= '2026-09-01': recent_t[t['customer_id']].append(t)
billing_contact = {}
stale = collections.defaultdict(list)
for p in contacts:
    if 'illing' in p['role'] and p['status'] == 'active': billing_contact.setdefault(p['customer_id'], p)
    if p['status'] != 'active': stale[p['customer_id']].append(p)

def unapplied_matches():
    """Each unapplied receipt claims at most one invoice (oldest first); other candidates are 'ambiguous'."""
    claimed, ambiguous = {}, collections.defaultdict(list)
    open_inv = [a for a in ar if a['status'] != 'paid']
    for p in payments:
        if p['invoice_id']: continue
        cid, how = resolve(p['payer_name'])
        mid = re.search(r'(?:INV[-\s]?)?(2\d{4})\b', p['memo'])
        cands = [a for a in open_inv if abs(float(a['amount']) - float(p['amount'])) < .01 and
                 (a['customer_id'] == cid or (mid and a['invoice_id'].endswith(mid.group(1))))]
        cands.sort(key=lambda a: -int(a['days_past_due']))
        if cands:
            claimed[cands[0]['invoice_id']] = (p, how, len(cands))
            for o in cands[1:]: ambiguous[o['invoice_id']].append(p)
    return claimed, ambiguous
CLAIMED, AMBIG = unapplied_matches()

def classify(a):
    iid, cid = a['invoice_id'], a['customer_id']; dpd = int(a['days_past_due']); rk = rank_of(cid)
    ts = open_t.get(cid, []); checks = []
    if iid in OVR:
        o = OVR[iid]; return o['lane'], f"OVERRIDE by {o['who']} on {o['date']}: {o['reason']}", '', 'override'
    # 1 likely paid
    if iid in CLAIMED:
        p, how, n = CLAIMED[iid]
        why = (f"Receipt {p['payment_id']} {money(p['amount'])} {p['method'].upper()} on {p['received_date']} from '{p['payer_name']}' "
               f"(memo '{p['memo'] or 'none'}') is unapplied; exact amount, payer resolved by {how}.")
        if n > 1: why += f" {n} invoices have this amount; this is the oldest. Confirm which one."
        return 'LIKELY PAID', why, 'Apply the receipt in QuickBooks. Do not chase.', 'P1'
    checks.append('paid-match: none')
    # 2 hold (evidence of a dispute about this invoice, or escalation words)
    for t in ts:
        txt = t['subject'] + ' ' + t['body']
        if iid in txt:
            return 'HOLD', f"Open ticket {t['ticket_id']} ({t['category'] or 'untagged'}, {t['status']}) cites {iid}: \"{t['body'][:110].strip()}...\"", 'Tell the account manager. Resume only when they say so.', 'H1'
        if ESC.search(txt):
            return 'HOLD', f"Open ticket {t['ticket_id']} contains an escalation word (legal/chargeback/cancel).", 'Head of Support handles; tell the account manager.', 'H2'
    for t in recent_t.get(cid, []):
        if t['status'] == 'solved' and iid in t['subject'] + ' ' + t['body']:
            return 'CHECK', (f"Ticket {t['ticket_id']} ({t['created_at'][:10]}, now SOLVED) cites {iid}: \"{t['body'][:160].strip()}\". "
                             "Support closed it but nothing shows the invoice was corrected."), 'Confirm a credit note / reissue happened before chasing.', 'K2'
    checks.append('dispute: no ticket cites this invoice')
    # 3 top-50
    if rk and rk <= 50:
        extra = f" Also open ticket {ts[0]['ticket_id']}: \"{ts[0]['subject']}\"." if ts else ''
        if iid in AMBIG: extra += f" Receipt {AMBIG[iid][0]['payment_id']} has the same amount: check it is not this one."
        return 'TOP-50 (person writes)', f"Named top-50 account (rank {rk}).{extra}", 'Draft for a person to read and send. Never auto-send.', 'T1'
    if 50 < ARR_RANK.get(cid, 999) <= WATCH_RANK and a['status'] != 'payment_failed':
        return 'TOP-50 (person writes)', f"ARR rank {ARR_RANK[cid]}: just outside the named top-50, treated the same (buffer to rank {WATCH_RANK}).", 'Draft for a person to read and send. Never auto-send.', 'T2'
    checks.append(f"top-50: rank {rk or 'not on list'}")
    # 4 card failed
    if a['status'] == 'payment_failed':
        left = 150 - dpd
        if dpd < 8: act = 'Billing engine is still retrying. Do nothing.'
        elif dpd < 30: act = 'Day-8 note: personal "update your card" to billing contact (template needed).'
        elif dpd < 60: act = 'Day-30 note (template needed).'
        elif dpd < 120: act = 'Day-60: call if Growth plan; otherwise second note.'
        else: act = 'Day-120 review: person decides write-off. Send approved help note first.'
        big = ' Above $2,000: write-off approval path to be confirmed.' if float(a['amount']) > 2000 else ''
        return 'CARD FAILED', f"Card payment failed; {dpd} days past due; automatic write-off in {left} days.{big}", act, 'C1'
    checks.append('card: no')
    # 5 ambiguous receipt
    if iid in AMBIG:
        p = AMBIG[iid][0]
        return 'CHECK', f"Receipt {p['payment_id']} {money(p['amount'])} matches this amount but was assigned to an older invoice.", 'Confirm one receipt/two invoices before chasing.', 'K1'
    # 6 flag
    if ts:
        t = ts[0]
        return 'FLAG', f"Open ticket {t['ticket_id']} ({t['category'] or 'untagged'}): \"{t['subject']}\" - {t['body'][:100].strip()}... Does not cite this invoice.", 'Read the ticket, then send or hold. Your call.', 'F1'
    # 7 stage
    if dpd < 7: return 'WAIT', f"{dpd} days past due; first reminder is due at day 7.", 'Nothing yet.', 'S0'
    if dpd >= 45: return 'VP REVIEW', f"{dpd} days past due. The 45-day template threatens suspension/collections, which policy reserves for VP Finance sign-off.", 'Route to VP Finance. No auto draft.', 'S3'
    stage = '21-day' if dpd >= 21 else '7-day'
    return 'STANDARD', f"No payment match, no ticket, not top-50, not card. {dpd} days past due: {stage} reminder.", f"Send the {stage} reminder" + (' and plan a call.' if stage == '21-day' else '.'), 'S1'

rows = []
for a in ar:
    if a['status'] == 'open': continue
    lane, why, action, rule = classify(a)
    cid = a['customer_id']; bc = billing_contact.get(cid)
    note = ''
    if stale.get(cid): note = 'Stale billing contact on file: ' + ', '.join(f"{p['first_name']} {p['last_name']}" for p in stale[cid]) + (f". Use {bc['first_name']} {bc['last_name']}." if bc else '')
    rows.append(dict(invoice_id=a['invoice_id'], customer=a['customer_name'], plan=a['plan'], amount=a['amount'], days_past_due=a['days_past_due'],
                     lane=lane, rule=rule, why=why, action=action, contact=(f"{bc['first_name']} {bc['last_name']} <{bc['email']}>" if bc else ''), contact_note=note))
order = ['LIKELY PAID', 'HOLD', 'TOP-50 (person writes)', 'CARD FAILED', 'FLAG', 'CHECK', 'VP REVIEW', 'STANDARD', 'WAIT']
rows.sort(key=lambda r: (order.index(r['lane']) if r['lane'] in order else 99, -int(r['days_past_due'])))

with open(os.path.join(OUT, 'worklist.csv'), 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)

# ---------- html ----------
COL = {'LIKELY PAID': '#d8f0dc', 'HOLD': '#f8dcdc', 'TOP-50 (person writes)': '#e4dcf5', 'CARD FAILED': '#fde9c9', 'FLAG': '#fff4bf', 'CHECK': '#ffe0b3', 'VP REVIEW': '#e4dcf5', 'STANDARD': '#dbe9fb', 'WAIT': '#eeeeee'}
tot = sum(float(r['amount']) for r in rows); lc = collections.Counter(r['lane'] for r in rows)
summ = ''.join(f"<tr><td>{l}</td><td>{lc[l]}</td><td>{money(sum(float(r['amount']) for r in rows if r['lane']==l))}</td></tr>" for l in order if lc[l])
body = ''.join(f"<tr style='background:{COL.get(r['lane'],'#fff')}'><td><b>{html.escape(r['lane'])}</b><br><small>rule {r['rule']}</small></td>"
               f"<td>{r['invoice_id']}<br>{html.escape(r['customer'])}<br><small>{r['plan']}</small></td><td align=right>{money(r['amount'])}<br>{r['days_past_due']}d</td>"
               f"<td>{html.escape(r['why'])}</td><td>{html.escape(r['action'])}<br><small>{html.escape(r['contact'])} {html.escape(r['contact_note'])}</small></td></tr>" for r in rows)
open(os.path.join(OUT, 'worklist.html'), 'w').write(f"""<!doctype html><meta charset=utf-8><title>Collections worklist</title>
<style>body{{font:14px system-ui;margin:24px;max-width:1200px}}td,th{{padding:6px 8px;vertical-align:top;border-bottom:1px solid #ccc;text-align:left}}table{{border-collapse:collapse}}</style>
<h2>Collections worklist as of {ASOF} (read-only; sends nothing)</h2><p>{len(rows)} overdue invoices, {money(tot)}. Overrides are entered in the Collections Google Sheet with a reason.</p>
<table style='width:auto;margin-bottom:20px'><tr><th>Lane<th>Invoices<th>Dollars</tr>{summ}</table>
<table><tr><th>Lane / rule<th>Invoice<th>Amount<th>Why it landed here<th>Action / contact</tr>{body}</table>""")

# ---------- console summary ----------
print(f"{len(rows)} overdue invoices, {money(tot)}")
for l in order:
    if lc[l]: print(f"  {l:24}{lc[l]:3}  {money(sum(float(r['amount']) for r in rows if r['lane']==l)):>9}")

