#!/usr/bin/env python3
"""Run by SUPPORT on a Zendesk export before anything goes to Finance.
Usage: python3 radar/sanitise_tickets.py zendesk_export.csv tickets_for_finance.csv

Principle: minimise first, redact second.
- Full ticket text never leaves support. Finance gets a 160-character snippet only.
- What the worklist needs from the full text is computed HERE and appended as markers:
  [cites: INV-25730] and [esc: cancel], so no long body is needed.
- The snippet is then redacted: card numbers, card last-4 phrases, IBAN, sort codes, routing/account numbers,
  long digit runs, emails and phone numbers.
Limits: the redaction patterns were checked against synthetic strings (see --selftest) and the 1,041 tickets in the
data room, which contain no real card/bank details. Support should spot-check the first export by eye.
"""
import csv, re, sys

INVOICE = re.compile(r'INV-\d{5}')
ESC = re.compile(r'\b(legal|lawyer|attorney|solicitor|regulator|chargeback|cancel(?:l?ation)?|terminate|ombudsman)\b', re.I)
REDACT = [
    (re.compile(r'\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,4})?\b'), '[iban]'),
    (re.compile(r'\b(?:\d[ -]?){13,19}\b'), '[card]'),                                             # card-length digit runs
    (re.compile(r'(?i)\b(?:ending|last\s*(?:4|four)(?:\s*digits)?|xxxx|x{4,}|\*{2,})[\s:#-]*\d{4}\b'), '[card-last4]'),
    (re.compile(r'(?i)\b(?:visa|mastercard|amex|american express|debit|credit card|card)\b([^.\n]{0,20}?)\b\d{4}\b'), '[card-last4]'),
    (re.compile(r'\b\d{2}-\d{2}-\d{2}\b'), '[sort-code]'),
    (re.compile(r'(?i)\b(?:routing|aba|account|acct|a/c|sort\s*code|swift|bic)\b(?:\s*(?:no\.?|number|#))?[\s:#-]*[A-Z0-9][A-Z0-9 -]{3,}'), '[bank-detail]'),
    (re.compile(r'(?<![\w-])\d{8,}(?![\w])'), '[number]'),
    (re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+'), '[email]'),
    (re.compile(r'(?<!\w)(?:\+?\d[\d ()-]{8,}\d)(?!\w)'), lambda m: m.group(0) if re.fullmatch(r'\d{4}-\d{2}-\d{2}', m.group(0)) else '[phone]'),
]

def redact(s):
    for rx, rep in REDACT: s = rx.sub(rep, s)   # rep may be a function (keeps ISO dates)
    return s

def sanitise_row(t):
    full = (t['subject'] or '') + ' ' + (t['body'] or '')
    cites = sorted(set(INVOICE.findall(full)))
    esc = sorted({m.group(0).lower() for m in ESC.finditer(full)})
    snippet = redact(re.sub(r'\s+', ' ', t['body'] or '').strip())[:160]
    marks = (f" [cites: {', '.join(cites)}]" if cites else '') + (f" [esc: {', '.join(esc)}]" if esc else '')
    return {'ticket_id': t['ticket_id'], 'created_at': t['created_at'], 'customer_id': t['customer_id'], 'customer_name': t['customer_name'],
            'category': t['category'], 'priority': t['priority'], 'status': t['status'], 'resolved_at': t['resolved_at'],
            'subject': redact(t['subject'] or '')[:100], 'body': snippet + marks}

def selftest():
    cases = {'Card 4242 4242 4242 4242 was declined': '4242', 'our Visa ending 4242': '4242', 'card ending in 1234': '1234',
             'IBAN GB29 NWBK 6016 1331 9268 19': 'NWBK', 'sort code 20-45-45 account 12345678': '12345678',
             'routing number 021000021': '021000021', 'wire to account no. 000123456789': '000123456789',
             'call 0161 555 0198': '555', 'mail jo@firm.example': 'firm.example', 'ACH acct 9876543210': '9876543210'}
    bad = [k for k, leak in cases.items() if leak in redact(k)]
    keep = redact('INV-25730 is $47,904.00 for 24 seats, due 2026-09-04')
    assert 'INV-25730' in keep and '47,904.00' in keep and '2026-09-04' in keep, keep
    print('selftest:', 'OK, all patterns redacted, invoice IDs/amounts/dates kept' if not bad else f'LEAKS: {bad}')
    return not bad

if __name__ == '__main__':
    if len(sys.argv) == 2 and sys.argv[1] == '--selftest': sys.exit(0 if selftest() else 1)
    if len(sys.argv) != 3: sys.exit(__doc__)
    rows = [sanitise_row(t) for t in csv.DictReader(open(sys.argv[1], newline=''))]
    with open(sys.argv[2], 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f'{len(rows)} tickets written to {sys.argv[2]} (snippet only, markers added)')
