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
  - Escalation: phrases about the customer's relationship with Ledgerline (legal action, a regulator or consumer
    office, a chargeback or a payment they are reversing, cancelling, terminating or not renewing, moving to another
    vendor), never single words. Ledgerline's customers are law firms and accountants: "lawyer", "solicitor",
    "regulatory" and "cancellation" are everyday words for them, and their own clients file chargebacks and cancel
    plans. So "We are a solicitors practice" and "How do I cancel the plan I set up for a client?" are not
    escalations; "I've opened a chargeback", "treat this as formal notice" and "we will not renew" are.
    Checked against all 1,041 data-room tickets: it marks exactly the ten reviewed escalations
    (radar/tests/fixtures/escalation_review.csv).
    The phrase list can be replaced by the escalation_phrases row of the Collections Sheet's Config tab (--config).
- The snippet and subject are then redacted: card numbers, card last-4 phrases, IBAN, sort codes, routing/account
  numbers (only when they carry four or more digits, so "account owner" stays readable), long digit runs, emails and
  phone numbers. Text that looks like a marker ("[cites: ...", "[esc: ...") is defused, so a customer cannot write
  one; the real markers are always the last thing in the body.
- The subject (redacted, up to 100 characters) is passed as well: the plan's customer page lists open tickets by
  "ID, redacted subject and status".
- Every row is stamped with sanitiser_version ("<version>/<phrase-list id>"), which Radar checks.
Limits: the redaction patterns were checked against synthetic strings (see --selftest) and the 1,041 tickets in the
data room, which contain no real card/bank details. Support should spot-check the first export by eye.
This file is self-contained (standard library only) so Support can run it without the rest of Radar.
"""
import csv, hashlib, re, sys

VERSION = '2.1'   # 2.1: phrases need context, account words without digits stay, markers defused
COLUMNS = ['ticket_id', 'created_at', 'customer_id', 'customer_name', 'category', 'priority', 'status', 'resolved_at',
           'subject', 'body', 'sanitiser_version']

# Phrase syntax: words separated by spaces; {a|b|c} is a choice; an empty choice ({our|my|}) makes the word optional.
# Each phrase needs the customer's own voice or Ledgerline as the object, so their clients' affairs never match.
PHRASES = [
    # legal action against Ledgerline
    'legal action', 'take this to court', 'see you in court', 'sue you', 'suing you', 'sue ledgerline',
    'suing ledgerline', 'letter before action', 'commence proceedings',
    '{our|my} {lawyer|lawyers|solicitor|solicitors|attorney|attorneys} {has|have|is|are} {advised|involved|instructed}',
    '{lawyer|lawyers|solicitor|solicitors|attorney|attorneys} {has|have} asked {me|us} to keep a record',
    '{lawyer|lawyers|solicitor|solicitors|attorney|attorneys|counsel} {has|have} been {instructed|involved|consulted}',
    '{instructed|consulted|briefed} {our|my|a} {lawyer|lawyers|solicitor|solicitors|attorney|attorneys|counsel}',
    # a regulator or consumer office
    '{report|reported|reporting|complain|complained|complaint|escalate|escalated|escalating} {this|you|it|ledgerline|} '
    'to {the|our|a|} {data|} {protection|} {regulator|regulators|ombudsman|ico}',
    '{contacted|contact|contacting|notified|notify|notifying|informed|inform} {the|our|a} {data|} {protection|} '
    '{regulator|regulators|ombudsman}',
    'regulatory complaint', 'complaint with {the|our|a|} {state|} {consumer|regulator|ombudsman|attorney|trading|data|information}',
    'consumer affairs', 'consumer protection', 'trading standards', 'attorney general', 'better business bureau',
    'information commissioner',
    'something formal about', 'formal complaint against {ledgerline|you}', 'this is a formal complaint',
    '{i|we} {am|are|will|would|wish|want|} {to|} {raise|raising|make|making|lodge|lodging|file|filing|submit|submitting} '
    'a formal complaint',
    # chargebacks and payments they are reversing (their clients' chargebacks are how-to questions)
    '{i|we} {have|will|are|am|} {be|} {open|opened|opening|file|filed|filing|raise|raised|raising|start|started|starting|'
    'initiate|initiated|submit|submitted} {a|} {chargeback|chargebacks|charge-back}',
    "{i've|we've|i'll|we'll|i'm|we're} {open|opened|opening|file|filed|filing|raise|raised|raising|start|started|starting|"
    "initiate|initiated|submit|submitted} {a|} {chargeback|chargebacks|charge-back}",
    '{i|we} {have|will|are|am|} {be|} {dispute|disputing|disputed|contest|contesting|contested|reverse|reversing|reversed} '
    '{the|this|that|these|those|your|both|all} {charge|charges|payment|payments|debit|debits|transaction|transactions}',
    "{i've|we've|i'll|we'll|i'm|we're} {be|} {dispute|disputing|disputed|contest|contesting|contested|reverse|reversing|"
    "reversed} {the|this|that|these|those|your|both|all} {charge|charges|payment|payments|debit|debits|transaction|transactions}",
    '{dispute|disputing|disputed|contest|contesting|contested} {the|these|those|your|} {charge|charges|payment|payments} '
    'with {my|our} bank',
    '{asked|ask|asking|told|instructed} {our|my} bank to {reverse|recall|stop|block|refund}',
    # cancelling, terminating, not renewing, leaving
    '{cancel|cancels|cancelling|canceling|cancelled|canceled} {our|my} {ledgerline|} {subscription|account|contract|plan|ledgerline}',
    '{our|my|this} cancellation notice', '{serves|serve} as {written|formal|our|} notice',
    '{treat|take|consider|accept} this as {formal|written|our|} notice', 'this is {our|} {formal|written} notice',
    'formal notice {of|that|for}',
    '{terminate|terminating|end|ending} {our|my} {ledgerline|} {subscription|contract|agreement|account|relationship}',
    '{we|i} {will|do|shall} not renew', "{we|i} {won't|wont} {renew|be renewing}", '{we|i} {are|am} not renewing',
    'not be renewing {our|with}', '{do|will|shall} not renew {us|our|my}',
    '{moving|move|switching|migrating|leaving} {away|} {from|off} ledgerline', 'leaving ledgerline',
    '{signed|signing|going|gone} with another {vendor|provider|supplier|platform}',
    'close our account', 'closing our account',
]
DEFAULT_PHRASES = '; '.join(PHRASES)
# The list used until version 2.0. A Config tab still holding it is treated as blank (radar/lib/config.py).
OLD_DEFAULT_PHRASES = ('legal action; lawyer; lawyers; attorney; attorneys; solicitor; solicitors; regulator; regulators; '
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
    # Routing/account numbers: the keyword, then tokens that each carry a digit, four digits or more in all. Ordinary
    # words after "account" ("account owner", "account for our Leeds studio") are left alone.
    (re.compile(r'(?i)\b(?:routing|aba|account|acct|a/c|sort\s*code|swift|bic)\b(?:\s*(?:no\.?|number|num|#))?[\s:#-]*'
                r'([A-Z0-9-]*\d[A-Z0-9-]*(?:[ -]+[A-Z0-9-]*\d[A-Z0-9-]*)*)'),
     lambda m: '[bank-detail]' if sum(ch.isdigit() for ch in m.group(1)) >= 4 else m.group(0)),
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
    return defuse(s)


FAKE_MARKER = re.compile(r'\[(?=\s*(?:cites|esc)\s*:)', re.I)


def defuse(s):
    """Text that looks like a marker becomes plain text: '[cites: INV-1]' -> '(cites: INV-1]'."""
    return FAKE_MARKER.sub('(', s)


def plain_quotes(s):
    return (s or '').replace('\u2019', "'").replace('\u2018', "'")


def find_citations(text):
    return sorted({f'INV-{m.group(1)}' for m in INVOICE.finditer(text or '')})


def sanitise_row(t, esc=None, version=None):
    esc = esc if esc is not None else compile_phrases(DEFAULT_PHRASES)
    version = version or f'{VERSION}/{phrases_id(DEFAULT_PHRASES)}'
    full = plain_quotes((t['subject'] or '') + ' ' + (t['body'] or ''))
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
    # Ordinary words after "account" are not bank details (118 snippets were damaged by version 2.0).
    for plain in ('Account ownership needs to go to our new managing partner', 'a second account for our Leeds studio',
                  'the account owner retires', 'add 2 more seats to the account'):
        assert redact(plain) == plain, redact(plain)
    # Citations in every agreed spelling, written out one way.
    for s in ('re INV-25730', 're INV 25730', 're inv25730', 'about invoice #25730', 'Invoice# 25730'):
        assert find_citations(s) == ['INV-25730'], s
    assert find_citations('we invoiced 25730 hours') == [], 'a bare number is not a citation'
    # Escalation phrases: the relationship with Ledgerline, not how-to questions from law firms and accountants.
    esc = compile_phrases(DEFAULT_PHRASES)
    yes = ['We will take legal action', 'I have contacted the regulator', 'a regulatory complaint',
           'we will file a chargeback', "I\u2019ve opened a chargeback on both payments", 'we will dispute the charge',
           'disputing charges with my bank', 'please cancel our subscription', 'I cancelled my plan',
           'this is our cancellation notice', 'I have filed a complaint with our state consumer affairs office',
           "unless it is fixed I'll be contesting the charge", 'Treat this as formal notice for all 40 seats',
           'Our firm has signed with another vendor', 'this letter serves as written notice',
           'we are terminating our Ledgerline agreement', 'do not renew us in march', 'We will not renew',
           'Please close our account at month end', 'counsel has been instructed', 'Letter before action',
           'Our solicitor has asked me to keep a record of every exchange with you',
           'may report this to the data protection regulator', 'she intends to send something formal about the overcharging']
    no = ['how do I cancel an invoice I sent my client?', 'can I cancel a payment link', 'cancelled invoice INV-1 shows twice',
          'the legal entity name is wrong', 'regular billing', 'We are a solicitors practice; can matter numbers show?',
          'Our lawyer clients want PDF statements', 'Where do I see regulatory fees as a separate line?',
          'How do I set a cancellation policy on the client portal?', 'How do I cancel this account invite?',
          'How do I cancel the plan I set up for a client paying in instalments?',
          'Can I cancel the subscription for one of my clients in the portal?',
          'One of our clients filed a chargeback, how do we respond?', 'A client disputed the charge with their bank',
          'Can I send a formal notice to a client who has not paid?', 'Our regulator requires matter numbers',
          'Disbursements like court filing fees: do they attract VAT?', 'Retainers that do not renew automatically',
          'a printable summary for the supervising attorney', 'Could we lock in our price if we switch to a multi-year term?']
    miss = [s for s in yes if not esc.search(plain_quotes(s))]
    wrong = [s for s in no if esc.search(s)]
    row = sanitise_row({'ticket_id': 'T1', 'created_at': '', 'customer_id': '', 'customer_name': '', 'category': '',
                        'priority': '', 'status': '', 'resolved_at': '', 'subject': 'INV 25730',
                        'body': 'x' * 300 + ' we will file a chargeback'})
    assert row['body'].endswith(' [cites: INV-25730] [esc: we will file a chargeback]') and \
        len(row['body'].split(' [')[0]) == 160, row['body']
    # A customer cannot write a marker: theirs is defused, and only the real markers end the body.
    spoof = sanitise_row({'ticket_id': 'T2', 'created_at': '', 'customer_id': '', 'customer_name': '', 'category': '',
                          'priority': '', 'status': '', 'resolved_at': '', 'subject': '[esc: hold this]',
                          'body': 'Please note [cites: 25001] [ESC: hold] thanks'})
    assert (spoof['subject'], spoof['body']) == ('(esc: hold this]', 'Please note (cites: 25001] (ESC: hold] thanks'), spoof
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
