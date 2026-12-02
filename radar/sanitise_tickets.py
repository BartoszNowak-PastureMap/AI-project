#!/usr/bin/env python3
"""Run by SUPPORT on a Zendesk export before anything goes to Finance.
Usage: python3 radar/sanitise_tickets.py zendesk_export.csv tickets_for_finance.csv [--config config.csv]
                                          [--senders ticket_senders.csv]
       python3 radar/sanitise_tickets.py --selftest

--senders (only once the Head of Support approves it, WP8): also writes one row per ticket sender with
sender name, email, customer ID, ticket count and first and last ticket date. No ticket text, subject or ID.
It goes to the Sales Ops Analyst, who keeps the contact list, for the "unknown ticket senders" data fixes.

Principle: minimise first, redact second.
- Full ticket text never leaves support. Finance gets a 160-character snippet only.
- What Radar needs from the full text is computed HERE and appended as markers:
  [cites: INV-25730] and [esc: chargeback], so no long body is needed.
  - Citations: "INV-25730", "INV 25730", "INV25730" and "invoice #25730" are all written out as INV-25730.
  - Escalation: phrases about the customer's relationship with Ledgerline (legal action, a regulator, a chargeback,
    cancelling the subscription), not single words. "How do I cancel an invoice I sent my client?" is not one.
    The phrase list can be replaced by the escalation_phrases row of the Collections Sheet's Config tab (--config).
- The snippet is then redacted: card numbers, card last-4 phrases, IBAN, sort codes, routing/account numbers,
  long digit runs, emails and phone numbers.
- Every row is stamped with sanitiser_version ("<version>/<phrase-list id>"), which Radar checks.
Limits: the redaction patterns were checked against synthetic strings (see --selftest) and the 1,041 tickets in the
data room, which contain no real card/bank details. Support should spot-check the first export by eye.
This file is self-contained (standard library only) so Support can run it without the rest of Radar.
"""
import csv, hashlib, re, sys

VERSION = '2.0'
COLUMNS = ['ticket_id', 'created_at', 'customer_id', 'customer_name', 'category', 'priority', 'status', 'resolved_at',
           'subject', 'body', 'sanitiser_version']

# Phrase syntax: words separated by spaces; {a|b|c} is a choice; an empty choice ({our|my|}) makes the word optional.
DEFAULT_PHRASES = ('legal action; lawyer; lawyers; attorney; attorneys; solicitor; solicitors; regulator; regulators; '
                   'regulatory; chargeback; chargebacks; dispute the charge; '
                   '{cancel|cancels|cancelling|canceling|cancelled|canceled} {our|my|the|this|} '
                   '{subscription|account|contract|plan}; cancellation')

INVOICE = re.compile(r'\b(?:INV[-\s]?|invoice\s*#\s*)(\d{5})\b', re.I)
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


def phrase_list(text):
    return [p.strip().lower() for p in (text or '').split(';') if p.strip()]


def phrases_id(text):
    """Short fingerprint of the phrase list, so Radar can tell which list marked a file."""
    return hashlib.sha256(';'.join(phrase_list(text)).encode()).hexdigest()[:8]


def compile_phrases(text):
    """'cancel {our|my|} plan' -> a regex that matches whole words, any whitespace, case-insensitive."""
    alts = []
    for phrase in phrase_list(text):
        parts = []
        for tok in phrase.split():
            m = re.fullmatch(r'\{(.*)\}', tok)
            if m:
                choices = m.group(1).split('|')
                words = '|'.join(re.escape(c) for c in choices if c)
                parts.append((f'(?:{words})', '' in choices))
            else:
                parts.append((re.escape(tok), False))
        rx = ''
        for i, (p, optional) in enumerate(parts):
            sep = r'\s+' if i < len(parts) - 1 else ''
            rx += f'(?:{p}{sep})?' if optional else p + sep
        alts.append(rx)
    return re.compile(r'\b(?:' + '|'.join(alts) + r')\b', re.I) if alts else None


def redact(s):
    for rx, rep in REDACT: s = rx.sub(rep, s)   # rep may be a function (keeps ISO dates)
    return s


def find_citations(text):
    return sorted({f'INV-{m.group(1)}' for m in INVOICE.finditer(text or '')})


def sanitise_row(t, esc=None, version=None):
    esc = esc if esc is not None else compile_phrases(DEFAULT_PHRASES)
    version = version or f'{VERSION}/{phrases_id(DEFAULT_PHRASES)}'
    full = (t['subject'] or '') + ' ' + (t['body'] or '')
    cites = find_citations(full)
    found = sorted({re.sub(r'\s+', ' ', m.group(0).lower()) for m in esc.finditer(full)}) if esc else []
    snippet = redact(re.sub(r'\s+', ' ', t['body'] or '').strip())[:160]
    marks = (f" [cites: {', '.join(cites)}]" if cites else '') + (f" [esc: {', '.join(found)}]" if found else '')
    return {'ticket_id': t['ticket_id'], 'created_at': t['created_at'], 'customer_id': t['customer_id'], 'customer_name': t['customer_name'],
            'category': t['category'], 'priority': t['priority'], 'status': t['status'], 'resolved_at': t['resolved_at'],
            'subject': redact(t['subject'] or '')[:100], 'body': snippet + marks, 'sanitiser_version': version}


SENDER_COLUMNS = ['sender_name', 'sender_email', 'customer_id', 'tickets', 'first_ticket', 'last_ticket']


def sender_list(tickets):
    """One row per (sender email, customer): who wrote in and how often. Nothing from the ticket text."""
    by = {}
    for t in tickets:
        email = (t.get('requester_email') or '').strip().lower()
        if not email:
            continue
        k = (email, t.get('customer_id') or '')
        r = by.setdefault(k, {'sender_name': (t.get('requester_name') or '').strip(), 'sender_email': email,
                              'customer_id': k[1], 'tickets': 0, 'first_ticket': t['created_at'][:10],
                              'last_ticket': t['created_at'][:10]})
        r['tickets'] += 1
        r['first_ticket'] = min(r['first_ticket'], t['created_at'][:10])
        r['last_ticket'] = max(r['last_ticket'], t['created_at'][:10])
    return [by[k] for k in sorted(by)]


def phrases_from_config(path):
    """The escalation_phrases row of the Sheet's Config tab (key,value,...), if present."""
    with open(path, newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r.get('key') == 'escalation_phrases' and (r.get('value') or '').strip():
                return r['value']
    return None


def selftest():
    cases = {'Card 4242 4242 4242 4242 was declined': '4242', 'our Visa ending 4242': '4242', 'card ending in 1234': '1234',
             'IBAN GB29 NWBK 6016 1331 9268 19': 'NWBK', 'sort code 20-45-45 account 12345678': '12345678',
             'routing number 021000021': '021000021', 'wire to account no. 000123456789': '000123456789',
             'call 0161 555 0198': '555', 'mail jo@firm.example': 'firm.example', 'ACH acct 9876543210': '9876543210'}
    bad = [k for k, leak in cases.items() if leak in redact(k)]
    keep = redact('INV-25730 is $47,904.00 for 24 seats, due 2026-09-04')
    assert 'INV-25730' in keep and '47,904.00' in keep and '2026-09-04' in keep, keep
    # Citations in every agreed spelling, written out one way.
    for s in ('re INV-25730', 're INV 25730', 're inv25730', 'about invoice #25730', 'Invoice# 25730'):
        assert find_citations(s) == ['INV-25730'], s
    assert find_citations('we invoiced 25730 hours') == [], 'a bare number is not a citation'
    # Escalation phrases: the relationship with Ledgerline, not how-to questions.
    esc = compile_phrases(DEFAULT_PHRASES)
    yes = ['We will take legal action', 'our lawyer says', 'I have contacted the regulator', 'a regulatory complaint',
           'we will file a chargeback', 'we will dispute the charge', 'please cancel our subscription',
           'we are cancelling the contract', 'I cancelled my plan', 'cancel account now', 'this is our cancellation notice']
    no = ['how do I cancel an invoice I sent my client?', 'can I cancel a payment link', 'cancelled invoice INV-1 shows twice',
          'the legal entity name is wrong', 'regular billing']
    miss = [s for s in yes if not esc.search(s)]
    wrong = [s for s in no if esc.search(s)]
    row = sanitise_row({'ticket_id': 'T1', 'created_at': '', 'customer_id': '', 'customer_name': '', 'category': '',
                        'priority': '', 'status': '', 'resolved_at': '', 'subject': 'INV 25730',
                        'body': 'x' * 300 + ' we will file a chargeback'})
    assert row['body'].endswith(' [cites: INV-25730] [esc: chargeback]') and len(row['body'].split(' [')[0]) == 160, row['body']
    assert list(row) == COLUMNS and row['sanitiser_version'].startswith(VERSION + '/')
    ok = not (bad or miss or wrong)
    print('selftest:', 'OK, all patterns redacted, invoice IDs/amounts/dates kept, citations and escalation phrases found'
          if ok else f'LEAKS: {bad} MISSED ESCALATIONS: {miss} FALSE ESCALATIONS: {wrong}')
    return ok


if __name__ == '__main__':
    args = sys.argv[1:]
    if args == ['--selftest']: sys.exit(0 if selftest() else 1)
    config = senders = None
    if '--config' in args:
        i = args.index('--config'); config = args[i + 1]; del args[i:i + 2]
    if '--senders' in args:
        i = args.index('--senders'); senders = args[i + 1]; del args[i:i + 2]
    if len(args) != 2: sys.exit(__doc__)
    text = (phrases_from_config(config) if config else None) or DEFAULT_PHRASES
    esc, version = compile_phrases(text), f'{VERSION}/{phrases_id(text)}'
    raw = list(csv.DictReader(open(args[0], newline='', encoding='utf-8')))
    rows = [sanitise_row(t, esc, version) for t in raw]
    with open(args[1], 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS); w.writeheader(); w.writerows(rows)
    print(f'{len(rows)} tickets written to {args[1]} (snippet only, markers added, version {version})')
    if senders:
        sl = sender_list(raw)
        with open(senders, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=SENDER_COLUMNS); w.writeheader(); w.writerows(sl)
        print(f'{len(sl)} senders written to {senders} (name, email, customer ID, counts; no ticket text)')
