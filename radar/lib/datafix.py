"""Data fix list (WP8): one row per suggested fix, each with a stable fix_id so confirmations survive reruns."""
import datetime as dt

from .identity import compact, email_domain, is_free_mail, std_name

BILLING_FIRST = ('billing', 'admin')
# Fixes whose evidence is another name for the customer: confirming one records the names as aliases.
ALIAS_FIX_TYPES = {'payer_name', 'name_lead', 'name_ar', 'name_ticket'}


def _fix(fix_type, key, customer_id, customer_name, problem, suggestion, evidence=''):
    return dict(fix_id=f'{fix_type}:{key}', fix_type=fix_type, customer_id=customer_id or '',
                customer_name=customer_name or '', problem=problem, suggestion=suggestion, evidence=evidence)


def stale_billing_contacts(data):
    cust = data.customer_by_id
    by_cust = {}
    for p in data.contacts:
        by_cust.setdefault(p['customer_id'], []).append(p)
    out = []
    for p in data.contacts:
        c = cust.get(p['customer_id'])
        if not c or c['status'] != 'active' or p['status'] == 'active' or 'billing' not in p['role'].lower():
            continue
        others = [o for o in by_cust[p['customer_id']] if o['status'] == 'active' and o['contact_id'] != p['contact_id']]
        others.sort(key=lambda o: next((i for i, w in enumerate(BILLING_FIRST) if w in o['role'].lower()), 9))
        if others:
            o = others[0]
            sug = f'Replace with {o["first_name"]} {o["last_name"]} ({o["role"]}, {o["email"]}).'
        else:
            sug = 'No other active contact on file: ask the account manager.'
        out.append(_fix('stale_contact', p['contact_id'], c['customer_id'], c['name'],
                        f'{p["first_name"]} {p["last_name"]} ({p["role"]}) {p["status"]}.', sug, p['email']))
    return out


def new_payer_names(data, identity):
    """Unapplied receipts whose payer cannot be resolved by the strict receipt rules."""
    out = []
    seen = set()
    for p in data.payments:
        if p['invoice_id']:
            continue
        cid, _ = identity.resolve_payer(p['payer_name'])
        if cid or compact(p['payer_name']) in seen:
            continue
        seen.add(compact(p['payer_name']))
        guess, how = identity.resolve_name(p['payer_name'])
        if not guess:
            # Prefix guess only as a suggestion for a person: truncated bank names such as "NORTHGATE CONSULTING".
            s = std_name(p['payer_name'])
            cands = [c for c in data.customers if s and std_name(c['name']).startswith(s)]
            if len(cands) == 1:
                guess, how = cands[0]['customer_id'], 'name prefix (suggestion only)'
        c = data.customer_by_id.get(guess)
        out.append(_fix('payer_name', compact(p['payer_name']), guess, c['name'] if c else '',
                        f'Payer "{p["payer_name"]}" on {p["payment_id"]} (${float(p["amount"]):,.2f}, {p["received_date"]}, '
                        f'memo "{p["memo"] or "none"}") does not resolve to a customer.',
                        f'Confirm as an alias of {c["name"]} ({guess}), matched by {how}.' if c
                        else 'No suggestion: identify the payer from the bank detail.',
                        p['payer_name']))
    return out


def name_mismatches(data, identity):
    """Company names that differ between systems for the same customer."""
    out = []
    cust = data.customer_by_id
    # Leads: matched by email domain, typed company differs from the master name.
    lead_seen = {}
    for l in data.leads:
        d = email_domain(l['email'])
        if not d or is_free_mail(d):
            continue
        cid = identity.resolve_email(l['email'])
        if not cid or not l['company']:
            continue
        if std_name(l['company']) != std_name(cust[cid]['name']):     # "Hume Consulting LLP" = "Hume Consulting"
            lead_seen.setdefault(cid, set()).add(l['company'].strip())
    for cid, names in sorted(lead_seen.items()):
        c = cust[cid]
        out.append(_fix('name_lead', cid, cid, c['name'],
                        f'Leads from {c["website"]} spell the company {", ".join(sorted(names))!s}.',
                        f'Record as alternative names of {c["name"]} in HubSpot.', '; '.join(sorted(names))))
    # AR aging and tickets: customer_name differs from the master record.
    for source, rows in (('name_ar', data.ar), ('name_ticket', data.tickets)):
        seen = set()
        for r in rows:
            c = cust.get(r['customer_id'])
            if not c or r['customer_name'] == c['name'] or (r['customer_id'], r['customer_name']) in seen:
                continue
            seen.add((r['customer_id'], r['customer_name']))
            where = 'QuickBooks AR aging' if source == 'name_ar' else 'Zendesk'
            out.append(_fix(source, f'{r["customer_id"]}:{compact(r["customer_name"])}', c['customer_id'], c['name'],
                            f'{where} calls this customer "{r["customer_name"]}".',
                            f'Rename to "{c["name"]}" in {where.split()[0]}.', r['customer_name']))
    return out


def consistency(data):
    """Plan, seats and ARR compared across customers, the current contract term and the latest usage month."""
    as_of = data.as_of.isoformat()
    terms = {}
    for t in data.contracts:
        if t['term_start'] <= as_of <= t['term_end']:
            terms[t['customer_id']] = t
    latest = {}
    for u in data.usage:
        if u['customer_id'] not in latest or u['month'] > latest[u['customer_id']]['month']:
            latest[u['customer_id']] = u
    out = []
    for c in data.customers:
        if c['status'] != 'active':
            continue
        cid, problems = c['customer_id'], []
        t, u = terms.get(cid), latest.get(cid)
        if not t:
            problems.append(('no_term', f'No contract term covers {as_of}.'))
        else:
            if t['plan'] != c['plan']:
                problems.append(('plan', f'Plan: customer record {c["plan"]}, contract {t["plan"]}.'))
            if t['seats'] != c['current_seats']:
                problems.append(('seats', f'Seats: customer record {c["current_seats"]}, contract {t["seats"]}.'))
            if abs(float(t['arr'] or 0) - float(c['current_arr'] or 0)) > 0.5:
                problems.append(('arr', f'ARR: customer record ${float(c["current_arr"]):,.0f}, contract ${float(t["arr"]):,.0f}.'))
        if u and u['seats_licensed'] != c['current_seats']:
            problems.append(('usage_seats', f'Seats: customer record {c["current_seats"]}, product admin '
                                            f'{u["seats_licensed"]} licensed ({u["month"]}).'))
        for key, text in problems:
            out.append(_fix('consistency', f'{cid}:{key}', cid, c['name'], text,
                            'Check the contract and correct the system that is wrong.'))
    return out


def unknown_senders(data, identity, senders):
    """Ticket senders not in the contact list, from Support's sender list. One fix per sender.
    Without the list (not yet approved by the Head of Support) a single placeholder row says so."""
    if senders is None:
        return [_fix('unknown_sender', 'pending', '', '',
                     'Ticket senders not in the contacts list (the pitch counts 471 tickets).',
                     'Left out until the Head of Support approves a sender-list file from the sanitiser '
                     '(sender name, email, customer ID, ticket count; no ticket text).')]
    known = {(c['email'] or '').strip().lower() for c in data.contacts}
    out = []
    for s in senders:
        email = s['sender_email'].strip().lower()
        if email in known:
            continue
        c = data.customer_by_id.get(s['customer_id'])
        by_domain = identity.resolve_email(email)
        n = int(float(s['tickets']))
        when = s['first_ticket'] if s['first_ticket'] == s['last_ticket'] else f'{s["first_ticket"]} to {s["last_ticket"]}'
        if c and by_domain == c['customer_id']:
            sug = f'Add {s["sender_name"] or email} as a contact of {c["name"]}: the email domain matches its website.'
        elif c and by_domain:
            other = data.customer_by_id[by_domain]['name']
            sug = (f'Check first: Zendesk files the ticket under {c["name"]}, but the domain belongs to {other}.')
        elif c:
            sug = (f'Check with the account manager whether {s["sender_name"] or email} works for {c["name"]}: '
                   f'the email domain is not the customer\'s website.')
        else:
            sug = 'Zendesk has no customer on the ticket: identify the sender.'
        cid = c['customer_id'] if c else (by_domain or '')
        name = c['name'] if c else (data.customer_by_id[by_domain]['name'] if by_domain else '')
        out.append(_fix('unknown_sender', email, cid, name,
                        f'{s["sender_name"] or "Unnamed sender"} <{email}> wrote {n} ticket(s) ({when}) and is not in '
                        f'the contacts list.', sug, str(n)))
    return out


def build(data, identity, senders=None):
    return (stale_billing_contacts(data) + new_payer_names(data, identity) + name_mismatches(data, identity)
            + consistency(data) + unknown_senders(data, identity, senders))
