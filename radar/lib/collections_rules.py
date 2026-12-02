"""Collections worklist rules (WP1): every overdue invoice in exactly one lane, with the rule and the evidence.

Rule order (structural; changes only through the Radar team, with the AR Specialist's agreement):
  P1 likely paid  ->  H1/H2 hold, K2 solved dispute  ->  T1/T2 top-50  ->  C1 card failed  ->  K1 ambiguous receipt
  ->  F1 flag  ->  S0 wait / S3 VP review / K3 unresolved payer / S1 standard.
Cautious default: an invoice reaches Standard only by passing every check before it.

Rules read the sanitiser's markers ([cites: ...] and [esc: ...]), never search ticket text: the sanitiser is the single
place where citations and escalation phrases are found. The AR Specialist's overrides are applied on top of the rules;
the rule that fired is always kept and shown. Standard library only; read-only.
"""
import collections
import re

from .identity import Identity

# Lane keys are stable; display names come from config (lane_name_<key>) and she can change them.
LANE_KEYS = ['paid', 'hold', 'top50', 'card', 'flag', 'check', 'vp', 'standard', 'wait']
# Lanes whose action leads to someone contacting the customer: the account manager is told first (policy).
CONTACT_LANES = {'top50', 'card', 'flag', 'check', 'vp', 'standard'}
MEMO_INV = re.compile(r'(?:INV[-\s]?)?(2\d{4})\b')
CITES = re.compile(r'\[cites: ([^\]]*)\]')
ESC = re.compile(r'\[esc: ([^\]]*)\]')
NEVER_TEMPLATE = 'The 45-day FINAL NOTICE template is never used.'


def money(x):
    return f'${float(x):,.0f}'


def markers(ticket):
    """(set of cited invoice ids, list of escalation phrases) from the sanitiser's markers."""
    body = ticket.get('body') or ''
    m, e = CITES.search(body), ESC.search(body)
    cites = {c.strip() for c in m.group(1).split(',')} if m else set()
    esc = [x.strip() for x in e.group(1).split(',')] if e else []
    return cites, esc


def read_top50(rows):
    """{customer_id: rank} from the VP Finance's list."""
    out = {}
    for r in rows:
        try:
            out[r['customer_id']] = int(r['rank'])
        except (KeyError, ValueError):
            continue
    return out


class Worklist:
    def __init__(self, data, cfg, top50_rows, identity=None):
        self.data, self.cfg = data, cfg
        self.identity = identity or Identity(data)
        self.lane_name = {k: cfg[f'lane_name_{k}'] for k in LANE_KEYS}
        self.top = read_top50(top50_rows)
        active = sorted((c for c in data.customers if c['status'] == 'active'), key=lambda c: -float(c['current_arr']))
        self.arr_rank = {c['customer_id']: i for i, c in enumerate(active, 1)}

        self.open_t = collections.defaultdict(list)
        self.solved_t = collections.defaultdict(list)
        for t in data.tickets:
            if t['status'] in ('open', 'pending'):
                self.open_t[t['customer_id']].append(t)
            elif t['status'] == 'solved':
                self.solved_t[t['customer_id']].append(t)

        self.billing_contact, self.stale = {}, collections.defaultdict(list)
        for p in data.contacts:
            if 'illing' in p['role'] and p['status'] == 'active':
                self.billing_contact.setdefault(p['customer_id'], p)
            if p['status'] != 'active':
                self.stale[p['customer_id']].append(p)

        self.claimed, self.ambiguous, self.unresolved_amount = self._receipts()

    # ---------------------------------------------------------------- receipts
    def _receipts(self):
        """Each unapplied receipt claims at most one invoice (oldest first); other candidates are 'ambiguous'.
        A receipt whose payer cannot be resolved and that claims nothing marks every overdue invoice of the same
        amount (rule K3): it might pay one of them."""
        claimed, ambiguous = {}, collections.defaultdict(list)
        unresolved = collections.defaultdict(list)
        open_inv = [a for a in self.data.ar if a['status'] != 'paid']
        for p in self.data.payments:
            if p['invoice_id']:
                continue
            cid, how = self.identity.resolve_payer(p['payer_name'])
            mid = MEMO_INV.search(p['memo'])
            cands = [a for a in open_inv if abs(float(a['amount']) - float(p['amount'])) < .01 and
                     (a['customer_id'] == cid or (mid and a['invoice_id'].endswith(mid.group(1))))]
            cands.sort(key=lambda a: -int(a['days_past_due']))
            if cands:
                claimed[cands[0]['invoice_id']] = (p, how, len(cands))
                for o in cands[1:]:
                    ambiguous[o['invoice_id']].append(p)
            elif cid is None:
                for a in open_inv:
                    if a['status'] != 'open' and abs(float(a['amount']) - float(p['amount'])) < .01:
                        unresolved[a['invoice_id']].append(p)
        return claimed, ambiguous, unresolved

    # ---------------------------------------------------------------- card flow
    def card_step(self, a):
        """(action, countdown text) for a failed card invoice, by day. The write-off cannot be stopped by the tool."""
        c = self.cfg.num
        dpd, writeoff = int(a['days_past_due']), c('card_day_writeoff')
        left = writeoff - dpd
        growth = a['plan'] == 'Growth'
        if dpd < c('card_day_first_note'):
            act = 'Billing engine is still retrying. Do nothing.'
        elif dpd < c('card_day_second_note'):
            act = f'Day-{c("card_day_first_note")} note: personal "update your card" note to the billing contact (template not yet written).'
        elif dpd < c('card_day_call'):
            act = f'Day-{c("card_day_second_note")} note: second "update your card" note (template not yet written).'
        elif dpd < c('card_day_review'):
            act = (f'Day-{c("card_day_call")}: call the billing contact (Growth plan).' if growth else
                   f'Day-{c("card_day_call")}: another "update your card" note (not a Growth plan, so no call).')
        elif dpd < writeoff:
            act = (f'Day-{c("card_day_review")} review: send the help note first (awaiting VP Finance approval), '
                   'then a person decides the write-off.')
        else:
            act = f'Day {writeoff} reached: the automatic write-off is due. Radar cannot stop it; check Stripe.'
        countdown = (f'automatic write-off in {left} days' if left > 0 else 'automatic write-off date reached')
        return act, countdown, max(left, 0)

    # ---------------------------------------------------------------- the rules
    def classify(self, a):
        """Returns (lane_key, rule, why, action). Overrides are not applied here."""
        iid, cid = a['invoice_id'], a['customer_id']
        dpd = int(a['days_past_due'])
        rk = self.top.get(cid)
        ts = self.open_t.get(cid, [])
        c = self.cfg.num
        # P1 likely paid
        if iid in self.claimed:
            p, how, n = self.claimed[iid]
            why = (f"Receipt {p['payment_id']} {money(p['amount'])} {p['method'].upper()} on {p['received_date']} from '{p['payer_name']}' "
                   f"(memo '{p['memo'] or 'none'}') is unapplied; exact amount, payer resolved by {how}.")
            if n > 1:
                why += f" {n} invoices have this amount; this is the oldest. Confirm which one."
            return 'paid', 'P1', why, 'Apply the receipt in QuickBooks. Do not chase.'
        # H1 / H2 hold: evidence on an open ticket
        for t in ts:
            cites, esc = markers(t)
            if iid in cites:
                return ('hold', 'H1',
                        f"Open ticket {t['ticket_id']} ({t['category'] or 'untagged'}, {t['status']}) cites {iid}: \"{t['body'][:110].strip()}...\"",
                        'Tell the account manager. Resume only when they say so.')
            if esc:
                return ('hold', 'H2',
                        f"Open ticket {t['ticket_id']} contains an escalation phrase ({', '.join(esc)}).",
                        'Head of Support handles; tell the account manager.')
        # K2 a ticket cited this invoice after it was issued and was then marked solved
        for t in self.solved_t.get(cid, []):
            if t['created_at'][:10] >= a['issue_date'] and iid in markers(t)[0]:
                return ('check', 'K2',
                        f"Ticket {t['ticket_id']} ({t['created_at'][:10]}, now SOLVED) cites {iid}: \"{t['body'][:160].strip()}\". "
                        "Support closed it but nothing shows the invoice was corrected.",
                        'Confirm a credit note / reissue happened before chasing.')
        # T1 / T2 top-50 (a person writes); card failures included, with their card step shown beside
        past_vp = (f" Past {c('reminder_vp_day')} days: this stage goes to the VP Finance. {NEVER_TEMPLATE}"
                   if dpd >= c('reminder_vp_day') else '')
        top_action = 'Draft for a person to read and send. Never auto-send.' + past_vp
        if rk and rk <= 50:
            extra = f" Also open ticket {ts[0]['ticket_id']}: \"{ts[0]['subject']}\"." if ts else ''
            if iid in self.ambiguous:
                extra += f" Receipt {self.ambiguous[iid][0]['payment_id']} has the same amount: check it is not this one."
            return 'top50', 'T1', f"Named top-50 account (rank {rk}).{extra}", top_action
        ar_rank = self.arr_rank.get(cid, 10 ** 6)
        if 50 < ar_rank <= c('top50_buffer_rank'):
            return ('top50', 'T2',
                    f"ARR rank {ar_rank}: just outside the named top-50, treated the same (buffer to rank {c('top50_buffer_rank')}).",
                    top_action)
        # C1 card failed
        if a['status'] == 'payment_failed':
            act, countdown, _ = self.card_step(a)
            big = ' Above $2,000: write-off approval path to be confirmed by VP Finance.' if float(a['amount']) > 2000 else ''
            return 'card', 'C1', f"Card payment failed; {dpd} days past due; {countdown}.{big}", act
        # K1 a receipt with this amount was given to an older invoice
        if iid in self.ambiguous:
            p = self.ambiguous[iid][0]
            return ('check', 'K1', f"Receipt {p['payment_id']} {money(p['amount'])} matches this amount but was assigned to an older invoice.",
                    'Confirm one receipt/two invoices before chasing.')
        # F1 another open ticket: shown beside the draft, never a freeze
        if ts:
            t = ts[0]
            return ('flag', 'F1',
                    f"Open ticket {t['ticket_id']} ({t['category'] or 'untagged'}): \"{t['subject']}\" - {t['body'][:100].strip()}... Does not cite this invoice.",
                    'Read the ticket, then send or hold. Your call.')
        # Stage
        first, second, vp = c('reminder_first_day'), c('reminder_second_day'), c('reminder_vp_day')
        if dpd < first:
            return 'wait', 'S0', f"{dpd} days past due; first reminder is due at day {first}.", 'Nothing yet.'
        if dpd >= vp:
            return ('vp', 'S3',
                    f"{dpd} days past due. The {vp}-day template threatens suspension/collections, which policy reserves for VP Finance sign-off.",
                    'Route to VP Finance. No auto draft.')
        # K3 a receipt from a payer nobody can name has exactly this amount
        if iid in self.unresolved_amount:
            p = self.unresolved_amount[iid][0]
            return ('check', 'K3',
                    f"Receipt {p['payment_id']} {money(p['amount'])} from '{p['payer_name']}' has exactly this amount, and the payer "
                    "cannot be matched to a customer. It might pay this invoice.",
                    'Identify the payer before chasing.')
        stage = f'{second}-day' if dpd >= second else f'{first}-day'
        return ('standard', 'S1', f"No payment match, no ticket, not top-50, not card. {dpd} days past due: {stage} reminder.",
                f"Send the {stage} reminder" + (' and plan a call.' if dpd >= second else '.'))


# ---------------------------------------------------------------- overrides
def lane_key_for(value, lane_name):
    v = (value or '').strip().lower()
    for k, name in lane_name.items():
        if v in (k, name.lower()):
            return k
    return None


def validate_overrides(rows, lane_name, known_invoices):
    """Latest row per invoice. Returns ({invoice_id: override}, [rejected rows with 'problem']).
    A row in the old overrides.csv format (no verdict column) counts as a disagree."""
    good, rejected = {}, []
    for r in rows:
        iid = (r.get('invoice_id') or '').strip()
        if not iid:
            continue
        verdict = (r.get('verdict') or 'disagree').strip().lower()
        problem = None
        if iid not in known_invoices:
            problem = 'invoice is not on the worklist'
        elif verdict not in ('agree', 'disagree'):
            problem = f'verdict "{r.get("verdict")}" is not agree or disagree'
        elif not (r.get('who') or '').strip() or not (r.get('date') or '').strip():
            problem = 'name and date are required'
        elif verdict == 'disagree' and not (r.get('reason') or '').strip():
            problem = 'a disagreement needs a reason'
        elif verdict == 'disagree' and (r.get('lane') or '').strip() and not lane_key_for(r['lane'], lane_name):
            problem = f'lane "{r["lane"]}" is not a lane'
        if problem:
            rejected.append(dict(r, problem=problem))
            continue
        good[iid] = dict(r, verdict=verdict, lane_key=lane_key_for(r.get('lane'), lane_name) if verdict == 'disagree' else None)
    return good, rejected


def apply_override(row, o, lane_name):
    """The rule's verdict stays on the row; the override is applied on top and both are shown."""
    rule_lane = lane_name[row['rule_lane_key']]
    who, date = o['who'].strip(), o['date'].strip()
    row.update(override_verdict=o['verdict'], override_by=who, override_date=date,
               override_reason=(o.get('reason') or '').strip(), override_original_rule=(o.get('original_rule') or '').strip())
    if o['verdict'] == 'agree':
        row['override_note'] = f"Agreed ({who}, {date})."
    elif o['lane_key']:
        row['lane_key'], row['lane'] = o['lane_key'], lane_name[o['lane_key']]
        row['override_lane'] = lane_name[o['lane_key']]
        row['override_note'] = (f"Override ({who}, {date}): {row['lane']}. Rule said {rule_lane} ({row['rule']}). "
                                f"{row['override_reason']}")
    else:
        row['override_note'] = (f"Disagreed ({who}, {date}), lane unchanged. Rule said {rule_lane} ({row['rule']}). "
                                f"{row['override_reason']}")
    orig = row['override_original_rule']
    if orig and orig != row['rule']:
        row['facts_changed'] = f"Facts changed since your override: the rule was {orig} then and is {row['rule']} now."


# ---------------------------------------------------------------- the worklist
FIELDS = ['invoice_id', 'customer_id', 'customer', 'plan', 'amount', 'days_past_due', 'status', 'lane_key', 'lane',
          'rule', 'why', 'action', 'rule_lane_key', 'rule_lane', 'card_countdown', 'card_action', 'account_manager',
          'am_note', 'other_overdue', 'contact', 'contact_note', 'override_verdict', 'override_lane', 'override_reason',
          'override_by', 'override_date', 'override_original_rule', 'override_note', 'facts_changed']


def build(data, cfg, top50_rows, overrides=None, identity=None):
    """Returns (rows, rejected_overrides). Rows are sorted by lane, then oldest first."""
    wl = Worklist(data, cfg, top50_rows, identity)
    overdue = [a for a in data.ar if a['status'] != 'open']
    by_cust = collections.defaultdict(list)
    for a in overdue:
        by_cust[a['customer_id']].append(a['invoice_id'])
    good, rejected = validate_overrides(overrides or [], wl.lane_name, {a['invoice_id'] for a in overdue})
    rows = []
    for a in overdue:
        lane, rule, why, action = wl.classify(a)
        cid = a['customer_id']
        cust = data.customer_by_id.get(cid, {})
        bc = wl.billing_contact.get(cid)
        note = ''
        if wl.stale.get(cid):
            note = ('Stale billing contact on file: ' + ', '.join(f"{p['first_name']} {p['last_name']}" for p in wl.stale[cid])
                    + (f". Use {bc['first_name']} {bc['last_name']}." if bc else ''))
        row = dict.fromkeys(FIELDS, '')
        row.update(invoice_id=a['invoice_id'], customer_id=cid, customer=a['customer_name'], plan=a['plan'],
                   amount=a['amount'], days_past_due=a['days_past_due'], status=a['status'],
                   lane_key=lane, lane=wl.lane_name[lane], rule=rule, why=why, action=action,
                   rule_lane_key=lane, rule_lane=wl.lane_name[lane],
                   account_manager=cust.get('account_manager', ''),
                   other_overdue=' '.join(i for i in by_cust[cid] if i != a['invoice_id']),
                   contact=f"{bc['first_name']} {bc['last_name']} <{bc['email']}>" if bc else '', contact_note=note)
        if a['status'] == 'payment_failed':
            # The countdown shows on every failed-card row, whatever its lane.
            card_action, countdown, left = wl.card_step(a)
            row.update(card_countdown=left, card_action=card_action)
        if a['invoice_id'] in good:
            apply_override(row, good[a['invoice_id']], wl.lane_name)
        card_waiting = a['status'] == 'payment_failed' and int(a['days_past_due']) < cfg.num('card_day_first_note')
        if row['lane_key'] in CONTACT_LANES and row['account_manager'] and not card_waiting:
            row['am_note'] = f"Tell {row['account_manager']} before contacting."
        if row['other_overdue']:
            row['am_note'] = (row['am_note'] + f" Work together with {row['other_overdue']}.").strip()
        rows.append(row)
    rows.sort(key=lambda r: (LANE_KEYS.index(r['lane_key']), -int(r['days_past_due'])))
    return rows, rejected
