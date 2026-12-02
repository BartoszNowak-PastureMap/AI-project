"""Collections worklist rules (WP1): every overdue invoice in exactly one lane, with the rule and the evidence.

Rule order (structural; changes only through the Radar team, with the AR Specialist's agreement):
  P1 likely paid  ->  H1/H2 hold, K2 solved dispute  ->  T1/T2 top-50  ->  C1 card failed  ->  K1 ambiguous receipt
  ->  F2 recent escalation on a closed ticket, F1 other open ticket
  ->  S0 wait / S3 VP review / K3 unresolved payer / S1 standard.
Cautious default: an invoice reaches Standard only by passing every check before it.

Whatever lane an invoice lands in, the facts the later rules would have used still show on its row (notes): the
top-50 rank, open tickets, an escalation on a recently closed ticket, a receipt of the same amount, a failed card over
$2,000. Past the 45-day stage every lane that may lead to a reminder says the next one goes to the VP Finance.

Rules read the sanitiser's markers ([cites: ...] and [esc: ...]), never search ticket text: the sanitiser is the single
place where citations and escalation phrases are found. Only the markers at the very end of the body count. The AR
Specialist's overrides are applied on top of the rules; the rule that fired is always kept and shown. Standard library
only; read-only.
"""
import collections
import datetime as dt
import re

from . import templates
from .identity import Identity

# Lane keys are stable; display names come from config (lane_name_<key>) and she can change them.
LANE_KEYS = ['paid', 'hold', 'top50', 'card', 'flag', 'check', 'vp', 'standard', 'wait']
# Lanes whose action leads to someone contacting the customer: the account manager is told first (policy).
CONTACT_LANES = {'top50', 'card', 'flag', 'check', 'vp', 'standard'}
# Lanes where a reminder may follow once the question is settled: past the 45-day stage it goes to the VP Finance.
RESUME_LANES = {'hold', 'flag', 'check'}
MEMO_INV = re.compile(r'(?:INV[-\s]?)?(2\d{4})\b')
# The sanitiser's markers, only at the end of the body (text a customer typed is defused by the sanitiser).
MARKERS = re.compile(r'(?: \[cites: ([^\]]*)\])?(?: \[esc: ([^\]]*)\])?\s*$')
NEVER_TEMPLATE = 'The 45-day FINAL NOTICE template is never used.'
HELP_NOTE = 'card_day120_help_note'
MIN_REASON = 3      # characters: "a" or "ok" does not explain a disagreement
WRITEOFF_LIMIT = 2000           # collections policy: the VP Finance approves write-offs up to $2,000
WRITEOFF_HORIZON_DAYS = 70      # failed cards this close to the automatic write-off are listed for a decision


def money(x):
    return f'${float(x):,.0f}'


def markers(ticket):
    """(set of cited invoice ids, list of escalation phrases) from the sanitiser's markers at the end of the body."""
    m = MARKERS.search(ticket.get('body') or '')
    cites = {c.strip() for c in m.group(1).split(',')} if m and m.group(1) else set()
    esc = [x.strip() for x in m.group(2).split(',')] if m and m.group(2) else []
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


def latest_done(rows):
    """{invoice_id: row} from the Sheet's Done log: her latest tick per invoice, only where it is still ticked."""
    latest = {}
    for r in rows or []:
        iid = (r.get('invoice_id') or '').strip()
        if iid:
            latest[iid] = r
    return {k: v for k, v in latest.items() if str(v.get('done', '')).strip().upper() in ('TRUE', 'YES', '1')}


class Worklist:
    def __init__(self, data, cfg, top50_rows, identity=None):
        self.data, self.cfg = data, cfg
        self.identity = identity or Identity(data)
        self.lane_name = {k: cfg[f'lane_name_{k}'] for k in LANE_KEYS}
        self.top = read_top50(top50_rows)
        active = sorted((c for c in data.customers if c['status'] == 'active'), key=lambda c: -float(c['current_arr']))
        self.arr_rank = {c['customer_id']: i for i, c in enumerate(active, 1)}
        self.as_of = getattr(data, 'as_of', None)
        lookback = cfg.num('escalation_lookback_days')
        since = (self.as_of - dt.timedelta(days=lookback)).isoformat() if self.as_of else ''

        self.open_t = collections.defaultdict(list)
        self.solved_t = collections.defaultdict(list)
        self.recent_esc = collections.defaultdict(list)     # closed tickets with an escalation, within the lookback
        for t in data.tickets:
            if t['status'] in ('open', 'pending'):
                self.open_t[t['customer_id']].append(t)
            else:
                if t['status'] == 'solved':
                    self.solved_t[t['customer_id']].append(t)
                if markers(t)[1] and t['created_at'][:10] >= since:
                    self.recent_esc[t['customer_id']].append(t)
        for ts in self.recent_esc.values():
            ts.sort(key=lambda t: t['created_at'], reverse=True)

        self.billing_contact, self.stale = {}, collections.defaultdict(list)
        for p in data.contacts:
            if 'illing' in p['role'] and p['status'] == 'active':
                self.billing_contact.setdefault(p['customer_id'], p)
            if 'illing' in p['role'] and p['status'] != 'active':
                self.stale[p['customer_id']].append(p)

        try:
            self.help_note_ok = templates.can_render(templates.load(HELP_NOTE)[0])[0]
        except (OSError, templates.TemplateBlocked):
            self.help_note_ok = False
        self.claimed, self.ambiguous, self.unresolved_amount, self.receipts = self._receipts()

    # ---------------------------------------------------------------- receipts
    def _receipts(self):
        """Each unapplied receipt claims at most one invoice of the same amount: the one its memo names, else the
        oldest; with no memo match the other candidates are 'ambiguous'. A receipt whose payer cannot be resolved and
        that claims nothing marks every overdue invoice of the same amount (rule K3): it might pay one of them.
        Also returns one line per unapplied receipt saying what it matched, for the receipts view."""
        claimed, ambiguous = {}, collections.defaultdict(list)
        unresolved = collections.defaultdict(list)
        open_inv = [a for a in self.data.ar if a['status'] != 'paid']
        lines = []
        for p in self.data.payments:
            if p['invoice_id']:
                continue
            cid, how = self.identity.resolve_payer(p['payer_name'])
            mid = MEMO_INV.search(p['memo'] or '')
            cands = [a for a in open_inv if abs(float(a['amount']) - float(p['amount'])) < .01 and
                     (a['customer_id'] == cid or (mid and a['invoice_id'].endswith(mid.group(1))))]
            cands.sort(key=lambda a: -int(a['days_past_due']))
            by_memo = [a for a in cands if mid and a['invoice_id'].endswith(mid.group(1))]
            line = dict(payment_id=p['payment_id'], received_date=p['received_date'], amount=p['amount'],
                        method=p['method'], payer_name=p['payer_name'], memo=p['memo'], customer_id=cid or '',
                        customer=self.data.customer_by_id.get(cid, {}).get('name', '') if cid else '',
                        resolved_by=how or '', invoice_id='', invoice_status='', others='', outcome='')
            if by_memo:
                pick, others = by_memo[0], []
                claimed[pick['invoice_id']] = (p, how or 'memo', 1, True)
            elif cands:
                pick, others = cands[0], cands[1:]
                claimed[pick['invoice_id']] = (p, how, len(cands), False)
                for o in others:
                    ambiguous[o['invoice_id']].append(p)
            else:
                pick, others = None, []
                if cid is None:
                    for a in open_inv:
                        if a['status'] != 'open' and abs(float(a['amount']) - float(p['amount'])) < .01:
                            unresolved[a['invoice_id']].append(p)
            if pick:
                due = pick['status'] == 'open'
                others_text = ' '.join(o['invoice_id'] for o in others)
                line.update(invoice_id=pick['invoice_id'], invoice_status='not yet due' if due else 'overdue',
                            others=others_text,
                            outcome=(f"Likely pays {pick['invoice_id']}" + (' (the memo names it)' if by_memo else '')
                                     + (f", which is not due yet (due {pick['due_date']}): apply it before a reminder goes out."
                                        if due else ', on the worklist as Likely paid.')
                                     + (f' Same amount: {others_text} (Check).' if others else '')))
            elif cid:
                line['outcome'] = (f'Payer is {line["customer"]} ({cid}), but no open invoice has this amount: '
                                   'a part payment, an advance or a payment for several invoices.')
            else:
                same = sorted(iid for iid, ps in unresolved.items() if any(x is p for x in ps))
                line['outcome'] = ('Payer not identified. Same amount as ' + ', '.join(same) + ' (Check).' if same
                                   else 'Payer not identified and no overdue invoice has this amount.')
            lines.append(line)
        order = {'overdue': 0, 'not yet due': 1, '': 2}
        lines.sort(key=lambda r: (order[r['invoice_status']], r['received_date'], r['payment_id']))
        return claimed, ambiguous, unresolved, lines

    # ---------------------------------------------------------------- card flow
    def card_step(self, a):
        """(action, countdown text, days left, step key) for a failed card invoice, by day. The write-off cannot be
        stopped by the tool."""
        c = self.cfg.num
        dpd, writeoff = int(a['days_past_due']), c('card_day_writeoff')
        left = writeoff - dpd
        left_days = f"{left} day{'' if left == 1 else 's'}"
        growth = a['plan'] == 'Growth'
        if dpd < c('card_day_first_note'):
            act, step = 'Billing engine is still retrying. Do nothing.', 'card-retrying'
        elif dpd < c('card_day_second_note'):
            act = f'Day-{c("card_day_first_note")} note: personal "update your card" note to the billing contact (template not yet written).'
            step = f'card-{c("card_day_first_note")}'
        elif dpd < c('card_day_call'):
            act = f'Day-{c("card_day_second_note")} note: second "update your card" note (template not yet written).'
            step = f'card-{c("card_day_second_note")}'
        elif dpd < c('card_day_review'):
            act = (f'Day-{c("card_day_call")}: call the billing contact (Growth plan).' if growth else
                   f'Day-{c("card_day_call")}: another "update your card" note (not a Growth plan, so no call).')
            step = f'card-{c("card_day_call")}'
        elif dpd < writeoff:
            if self.help_note_ok:
                act = (f'Day-{c("card_day_review")} review: send the help note first, then a person decides the '
                       f'write-off before day {writeoff} ({left_days} left).')
            else:
                act = (f'Day-{c("card_day_review")} review: the help note is not approved yet, so write to or call the '
                       f'billing contact yourself, then get the write-off decided before day {writeoff} ({left_days} left): '
                       'the VP Finance approves up to $2,000.')
            step = f'card-{c("card_day_review")}'
        else:
            act, step = f'Day {writeoff} reached: the automatic write-off is due. Radar cannot stop it; check Stripe.', 'card-writeoff'
        countdown = (f'automatic write-off in {left} days' if left > 0 else 'automatic write-off date reached')
        return act, countdown, max(left, 0), step

    # ---------------------------------------------------------------- the rules
    def past_vp(self, dpd):
        vp = self.cfg.num('reminder_vp_day')
        return f" Past {vp} days: this stage goes to the VP Finance. {NEVER_TEMPLATE}" if dpd >= vp else ''

    def reminder_action(self, dpd):
        """(action, step) for an invoice in Standard."""
        first, second = self.cfg.num('reminder_first_day'), self.cfg.num('reminder_second_day')
        stage = f'{second}-day' if dpd >= second else f'{first}-day'
        return f"Send the {stage} reminder" + (' and plan a call.' if dpd >= second else '.'), f'reminder-{stage}'

    def lane_action(self, lane, a):
        """What to do with an invoice she moved into a lane (the rule's own action no longer fits)."""
        dpd = int(a['days_past_due'])
        if lane == 'card' and a['status'] == 'payment_failed':
            return self.card_step(a)[0]
        if lane == 'standard':
            if dpd >= self.cfg.num('reminder_vp_day'):
                return 'Route to VP Finance: past the 45-day stage. No auto draft.'
            return self.reminder_action(dpd)[0]
        return {'paid': 'Apply the receipt in QuickBooks. Do not chase.',
                'hold': 'Tell the account manager. Resume only when they say so.' + self.past_vp(dpd),
                'top50': 'Draft for a person to read and send. Never auto-send.' + self.past_vp(dpd),
                'card': 'Follow the card steps.',
                'flag': 'Read the ticket, then send or hold. Your call.' + self.past_vp(dpd),
                'check': 'Confirm what your reason says before chasing.' + self.past_vp(dpd),
                'vp': 'Route to VP Finance. No auto draft.',
                'wait': 'Nothing yet.'}[lane]

    def classify(self, a):
        """Returns (lane_key, rule, why, action). Overrides are not applied here."""
        return self.classify_step(a)[:4]

    def classify_step(self, a):
        """(lane_key, rule, why, action, step): step is a stable key for the next action, so the Done log can tell
        whether what she ticked yesterday is still the next thing to do."""
        iid, cid = a['invoice_id'], a['customer_id']
        dpd = int(a['days_past_due'])
        rk = self.top.get(cid)
        ts = self.open_t.get(cid, [])
        c = self.cfg.num
        # P1 likely paid
        if iid in self.claimed:
            p, how, n, by_memo = self.claimed[iid]
            why = (f"Receipt {p['payment_id']} {money(p['amount'])} {p['method'].upper()} on {p['received_date']} from '{p['payer_name']}' "
                   f"(memo '{p['memo'] or 'none'}') is unapplied; exact amount, payer resolved by {how}.")
            if by_memo:
                why += ' The memo names this invoice.'
            elif n > 1:
                why += f" {n} invoices have this amount; this is the oldest. Confirm which one."
            return 'paid', 'P1', why, 'Apply the receipt in QuickBooks. Do not chase.', 'P1'
        # H1 / H2 hold: evidence on an open ticket
        for t in ts:
            cites, esc = markers(t)
            if iid in cites:
                return ('hold', 'H1',
                        f"Open ticket {t['ticket_id']} ({t['category'] or 'untagged'}, {t['status']}) cites {iid}: \"{t['body'][:110].strip()}...\"",
                        'Tell the account manager. Resume only when they say so.' + self.past_vp(dpd), 'H1')
            if esc:
                return ('hold', 'H2',
                        f"Open ticket {t['ticket_id']} contains an escalation phrase ({', '.join(esc)}).",
                        'Head of Support handles; tell the account manager.' + self.past_vp(dpd), 'H2')
        # K2 a ticket cited this invoice after it was issued and was then marked solved
        for t in self.solved_t.get(cid, []):
            if t['created_at'][:10] >= a['issue_date'] and iid in markers(t)[0]:
                return ('check', 'K2',
                        f"Ticket {t['ticket_id']} ({t['created_at'][:10]}, now SOLVED) cites {iid}: \"{t['body'][:160].strip()}\". "
                        "Support closed it but nothing shows the invoice was corrected.",
                        'Confirm a credit note / reissue happened before chasing.' + self.past_vp(dpd), 'K2')
        # T1 / T2 top-50 (a person writes); card failures included, with their card step shown beside
        top_action = 'Draft for a person to read and send. Never auto-send.' + self.past_vp(dpd)
        if rk and rk <= 50:
            extra = f" Also open ticket {ts[0]['ticket_id']}: \"{ts[0]['subject']}\"." if ts else ''
            if iid in self.ambiguous:
                extra += f" Receipt {self.ambiguous[iid][0]['payment_id']} has the same amount: check it is not this one."
            return 'top50', 'T1', f"Named top-50 account (rank {rk}).{extra}", top_action, 'T1'
        ar_rank = self.arr_rank.get(cid, 10 ** 6)
        if 50 < ar_rank <= c('top50_buffer_rank'):
            return ('top50', 'T2',
                    f"ARR rank {ar_rank}: just outside the named top-50, treated the same (buffer to rank {c('top50_buffer_rank')}).",
                    top_action, 'T2')
        # C1 card failed
        if a['status'] == 'payment_failed':
            act, countdown, _, step = self.card_step(a)
            big = ' Above $2,000: write-off approval path to be confirmed by VP Finance.' if float(a['amount']) > 2000 else ''
            return 'card', 'C1', f"Card payment failed; {dpd} days past due; {countdown}.{big}", act, step
        # K1 a receipt with this amount was given to an older invoice
        if iid in self.ambiguous:
            p = self.ambiguous[iid][0]
            return ('check', 'K1', f"Receipt {p['payment_id']} {money(p['amount'])} matches this amount but was assigned to an older invoice.",
                    'Confirm one receipt/two invoices before chasing.' + self.past_vp(dpd), 'K1')
        # F2 an escalation on a ticket closed within the lookback: the complaint, chargeback or notice may still stand
        if self.recent_esc.get(cid):
            t = self.recent_esc[cid][0]
            return ('flag', 'F2',
                    f"Ticket {t['ticket_id']} ({t['created_at'][:10]}, now {t['status']}) has an escalation phrase "
                    f"({', '.join(markers(t)[1])}): \"{t['subject']}\". Closed in Zendesk, but the complaint, chargeback "
                    "or notice may still stand.",
                    'Ask the Head of Support whether it is settled and tell the account manager before chasing. Your call.'
                    + self.past_vp(dpd), 'F2')
        # F1 another open ticket: shown beside the draft, never a freeze
        if ts:
            t = ts[0]
            return ('flag', 'F1',
                    f"Open ticket {t['ticket_id']} ({t['category'] or 'untagged'}): \"{t['subject']}\" - {t['body'][:100].strip()}... Does not cite this invoice.",
                    'Read the ticket, then send or hold. Your call.' + self.past_vp(dpd), 'F1')
        # Stage
        first, vp = c('reminder_first_day'), c('reminder_vp_day')
        if dpd < first:
            return 'wait', 'S0', f"{dpd} days past due; first reminder is due at day {first}.", 'Nothing yet.', 'S0'
        if dpd >= vp:
            return ('vp', 'S3',
                    f"{dpd} days past due. The {vp}-day template threatens suspension/collections, which policy reserves for VP Finance sign-off.",
                    'Route to VP Finance. No auto draft.', 'S3')
        # K3 a receipt from a payer nobody can name has exactly this amount
        if iid in self.unresolved_amount:
            p = self.unresolved_amount[iid][0]
            return ('check', 'K3',
                    f"Receipt {p['payment_id']} {money(p['amount'])} from '{p['payer_name']}' has exactly this amount, and the payer "
                    "cannot be matched to a customer. It might pay this invoice.",
                    'Identify the payer before chasing.', 'K3')
        action, step = self.reminder_action(dpd)
        stage = step.split('-', 1)[1]
        return ('standard', 'S1', f"No payment match, no ticket, not top-50, not card. {dpd} days past due: {stage} reminder.",
                action, step)

    def notes(self, a, rule):
        """Facts the later rules would have used, shown on the row whatever lane it is in."""
        iid, cid = a['invoice_id'], a['customer_id']
        out = []
        rk, ar_rank = self.top.get(cid), self.arr_rank.get(cid, 10 ** 6)
        if rule not in ('T1', 'T2'):
            if rk and rk <= 50:
                out.append(f'Named top-50 account (rank {rk}): a person reads anything sent to them.')
            elif 50 < ar_rank <= self.cfg.num('top50_buffer_rank'):
                out.append(f'ARR rank {ar_rank}, inside the top-50 buffer: a person reads anything sent to them.')
        ts = self.open_t.get(cid, [])
        shown = {'H1': 1, 'H2': 1, 'F1': 1, 'T1': 1}.get(rule, 0)
        for t in ts[shown:shown + 2]:
            out.append(f"Open ticket {t['ticket_id']} ({t['category'] or 'untagged'}): \"{t['subject']}\".")
        if len(ts) > shown + 2:
            out.append(f'{len(ts) - shown - 2} more open ticket(s).')
        if rule != 'F2':
            for t in self.recent_esc.get(cid, [])[:1]:
                out.append(f"Escalation on ticket {t['ticket_id']} ({t['created_at'][:10]}, now {t['status']}: "
                           f"{', '.join(markers(t)[1])}). Ask the Head of Support whether it is settled before anyone "
                           "contacts them.")
        if iid in self.ambiguous and rule not in ('K1', 'T1'):
            p = self.ambiguous[iid][0]
            out.append(f"Receipt {p['payment_id']} {money(p['amount'])} has this amount and went to an older invoice: "
                       "check it is not this one.")
        if iid in self.unresolved_amount and rule != 'K3':
            p = self.unresolved_amount[iid][0]
            out.append(f"Receipt {p['payment_id']} from '{p['payer_name']}' (payer unknown) has exactly this amount.")
        if a['status'] == 'payment_failed' and rule != 'C1' and float(a['amount']) > 2000:
            out.append('Failed card above $2,000: write-off approval path to be confirmed by VP Finance.')
        return ' '.join(out)


# ---------------------------------------------------------------- overrides
def lane_key_for(value, lane_name, aliases=None):
    """The lane key for what the Sheet recorded: a key, a lane's current name, or a name it had before (aliases:
    {lower-case former name: key}, from the defaults and earlier runs), so renaming a lane does not orphan marks."""
    v = (value or '').strip().lower()
    if not v:
        return None
    for k, name in lane_name.items():
        if v in (k, name.lower()):
            return k
    return (aliases or {}).get(v)


def validate_overrides(rows, lane_name, known_invoices, aliases=None, ledger_invoices=None):
    """Latest valid row per invoice. Returns ({invoice_id: override}, [rejected rows with 'problem'], [archived rows]).
    A row in the old overrides.csv format (no verdict column) counts as a disagree.
    Archived: marks on invoices that are in the ledger but no longer overdue (paid, credited or not yet due); they
    are counted, not reported as problems every day. A rejected row is dropped once a later valid mark replaces it."""
    good, rejected, archived = {}, {}, []
    for r in rows:
        iid = (r.get('invoice_id') or '').strip()
        if not iid:
            continue
        verdict = (r.get('verdict') or 'disagree').strip().lower()
        reason = (r.get('reason') or '').strip()
        problem = None
        if iid not in known_invoices:
            if ledger_invoices is not None and iid in ledger_invoices:
                archived.append(r)
                continue
            problem = 'invoice is not on the worklist'
        elif verdict not in ('agree', 'disagree'):
            problem = f'verdict "{r.get("verdict")}" is not agree or disagree'
        elif not (r.get('who') or '').strip() or not (r.get('date') or '').strip():
            problem = 'name and date are required'
        elif verdict == 'disagree' and not reason:
            problem = 'a disagreement needs a reason'
        elif verdict == 'disagree' and len(reason) < MIN_REASON:
            problem = f'the reason "{reason}" is too short to explain the disagreement'
        elif verdict == 'disagree' and (r.get('lane') or '').strip() and not lane_key_for(r['lane'], lane_name, aliases):
            problem = f'lane "{r["lane"]}" is not a lane'
        if problem:
            rejected.setdefault(iid, []).append(dict(r, problem=problem))
            continue
        rejected.pop(iid, None)
        good[iid] = dict(r, verdict=verdict,
                         lane_key=lane_key_for(r.get('lane'), lane_name, aliases) if verdict == 'disagree' else None)
    return good, [x for rs in rejected.values() for x in rs], archived


def apply_override(row, o, lane_name, action_for=None):
    """The rule's verdict stays on the row; the override is applied on top and both are shown. action_for(lane_key)
    gives the next action for a lane she moved the invoice into."""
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
        if action_for and o['lane_key'] != row['rule_lane_key']:
            row['action'] = action_for(o['lane_key'])
            row['step'] = f"override-{o['lane_key']}"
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
          'override_by', 'override_date', 'override_original_rule', 'override_note', 'facts_changed', 'notes', 'step',
          'done_on', 'done_note']


def _done(row, d, wl, a):
    """Her Done tick from the Sheet: on the same step, the row says so (and a Standard row says when the next reminder
    is due, so the same reminder is not sent twice); on an earlier step, it says what was done last."""
    when, who = (d.get('date') or '').strip(), (d.get('who') or '').strip()
    step = (d.get('step') or '').strip()
    same = (step == row['step']) if step else (d.get('action') or '').strip() == row['action'].strip()
    by = f' ({who})' if who else ''
    if not same:
        row['done_note'] = f"Last done on {when}{by}: \"{(d.get('action') or step).strip()}\""
        return
    row['done_on'] = when
    row['done_note'] = f'Done on {when}{by}.'
    if row['lane_key'] == 'standard' and row['step'].startswith('reminder-'):
        dpd, c = int(a['days_past_due']), wl.cfg.num
        nxt = c('reminder_second_day') if dpd < c('reminder_second_day') else c('reminder_vp_day')
        on = f" ({(wl.as_of + dt.timedelta(days=nxt - dpd)).isoformat()})" if wl.as_of else ''
        what = (f'the {nxt}-day reminder' if nxt == c('reminder_second_day')
                else f'day {nxt}, which goes to the VP Finance')
        row['action'] = f"The {row['step'].split('-', 1)[1]} reminder was sent on {when}. Next: {what} from day {nxt}{on}."


def build_full(data, cfg, top50_rows, overrides=None, identity=None, lane_aliases=None, done_log=None):
    """Everything the collections views need: rows (sorted by lane, then oldest first), rejected and archived
    overrides, the unapplied receipts and the card write-offs coming up."""
    wl = Worklist(data, cfg, top50_rows, identity)
    overdue = [a for a in data.ar if a['status'] != 'open']
    by_cust = collections.defaultdict(list)
    for a in overdue:
        by_cust[a['customer_id']].append(a['invoice_id'])
    aliases = {cfg.defaults[f'lane_name_{k}'].lower(): k for k in LANE_KEYS if hasattr(cfg, 'defaults')}
    aliases.update(lane_aliases or {})
    ledger = set(getattr(data, 'invoice_by_id', {}) or {}) | {a['invoice_id'] for a in data.ar}
    good, rejected, archived = validate_overrides(overrides or [], wl.lane_name, {a['invoice_id'] for a in overdue},
                                                  aliases, ledger)
    rejected_by = collections.defaultdict(list)
    for r in rejected:
        rejected_by[r['invoice_id'].strip()].append(r)
    done = latest_done(done_log)
    rows = []
    for a in overdue:
        lane, rule, why, action, step = wl.classify_step(a)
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
                   contact=f"{bc['first_name']} {bc['last_name']} <{bc['email']}>" if bc else '', contact_note=note,
                   notes=wl.notes(a, rule), step=step)
        if a['status'] == 'payment_failed':
            # The countdown shows on every failed-card row, whatever its lane.
            card_action, countdown, left, _ = wl.card_step(a)
            row.update(card_countdown=left, card_action=card_action)
        if a['invoice_id'] in good:
            apply_override(row, good[a['invoice_id']], wl.lane_name, lambda k, a=a: wl.lane_action(k, a))
        for r in rejected_by.get(a['invoice_id'], []):
            row['override_note'] = (row['override_note'] + f" Your mark of {r.get('date') or '?'} was not applied: "
                                    f"{r['problem']}. Fix it in the Overrides tab.").strip()
        if a['invoice_id'] in done:
            _done(row, done[a['invoice_id']], wl, a)
        card_waiting = a['status'] == 'payment_failed' and int(a['days_past_due']) < cfg.num('card_day_first_note')
        if row['lane_key'] in CONTACT_LANES and row['account_manager'] and not card_waiting:
            row['am_note'] = f"Tell {row['account_manager']} before contacting."
        if row['other_overdue']:
            row['am_note'] = (row['am_note'] + f" Work together with {row['other_overdue']}.").strip()
        rows.append(row)
    rows.sort(key=lambda r: (LANE_KEYS.index(r['lane_key']), -int(r['days_past_due'])))
    writeoffs = sorted(
        (dict(invoice_id=r['invoice_id'], customer_id=r['customer_id'], customer=r['customer'], amount=r['amount'],
              days_past_due=r['days_past_due'], days_left=r['card_countdown'], lane=r['lane'], action=r['card_action'],
              over_limit=float(r['amount']) > WRITEOFF_LIMIT)
         for r in rows if r['card_countdown'] != '' and r['card_countdown'] <= WRITEOFF_HORIZON_DAYS),
        key=lambda w: (w['days_left'], -float(w['amount'])))
    return dict(rows=rows, rejected=rejected, archived=archived, receipts=wl.receipts, writeoffs=writeoffs)


def build(data, cfg, top50_rows, overrides=None, identity=None, lane_aliases=None, done_log=None):
    """Returns (rows, rejected_overrides). Rows are sorted by lane, then oldest first."""
    out = build_full(data, cfg, top50_rows, overrides, identity, lane_aliases, done_log)
    return out['rows'], out['rejected']
