"""WP1 requirement tests for the collections worklist. Synthetic records unless the test says data room."""
import csv
import datetime as dt
import os
import random
import sys
import tempfile
import unittest

from radar.tests.helpers import DATA_ROOM, ROOT, dev_home
from radar.lib import collections_rules as rules
from radar.lib import templates
from radar.lib.config import Config
from radar.lib.load import Data, LoadError, SANITISED_TICKET_COLUMNS, read_sanitised_tickets

sys.path.insert(0, os.path.join(ROOT, 'radar'))
import sanitise_tickets as sanitiser  # noqa: E402

AS_OF = '2026-10-31'


class Fake:
    """The few export columns the collections rules read."""

    def __init__(self, n_customers=100):
        self.customers, self.contacts, self.ar, self.payments, self.invoices, self.tickets = [], [], [], [], [], []
        for i in range(1, n_customers + 1):     # C001 has the highest ARR, so ARR rank = number
            self.customers.append(dict(customer_id=f'C{i:03d}', name=f'Firm {i} Advisory', website=f'firm{i}.example',
                                       status='active', current_arr=str(200000 - i * 1000), plan='Core',
                                       account_manager='Ann Manager'))
            self.contacts.append(dict(contact_id=f'P{i}', customer_id=f'C{i:03d}', first_name='Bo', last_name=f'Payer{i}',
                                      email=f'bo@firm{i}.example', role='Billing contact', status='active'))

    def invoice(self, iid, cid, dpd, amount='500.00', status='overdue', plan='Core', issue='2026-08-01'):
        self.ar.append(dict(invoice_id=iid, customer_id=cid, customer_name=cid, plan=plan, issue_date=issue,
                            due_date=issue, amount=amount, days_past_due=str(dpd), bucket='', status=status))
        self.invoices.append(dict(invoice_id=iid, customer_id=cid, amount=amount, issue_date=issue, paid_date='',
                                  status=status))
        return iid

    def ticket(self, tid, cid, text, status='open', created='2026-09-10 10:00', category='How-to'):
        self.tickets.append(sanitiser.sanitise_row(dict(
            ticket_id=tid, created_at=created, customer_id=cid, customer_name=cid, category=category, priority='normal',
            status=status, resolved_at='', subject='', body=text)))

    def receipt(self, pid, payer, amount, memo=''):
        self.payments.append(dict(payment_id=pid, received_date='2026-10-20', amount=amount, method='ach',
                                  payer_name=payer, memo=memo, applied_date='', invoice_id=''))

    def done(self):
        self.customer_by_id = {c['customer_id']: c for c in self.customers}
        self.invoice_by_id = {i['invoice_id']: i for i in self.invoices}
        return self


def top50(n=50):
    return [dict(customer_id=f'C{i:03d}', name='', rank=str(i), arr='') for i in range(1, n + 1)]


def run(fake, overrides=None, cfg=None, top=None):
    rows, rejected = rules.build(fake.done(), cfg or Config(), top50() if top is None else top, overrides)
    return {r['invoice_id']: r for r in rows}, rejected


class Holds(unittest.TestCase):
    def test_how_to_question_is_a_flag_not_a_hold(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10)
        f.ticket('T1', 'C090', 'How do I cancel an invoice I sent my client?')
        self.assertEqual(run(f)[0][i]['rule'], 'F1')

    def test_citation_in_any_spelling_holds(self):
        for text in ('About INV-20001: the fee is wrong', 'About INV 20001, wrong fee', 'invoice #20001 is wrong'):
            f = Fake()
            i = f.invoice('INV-20001', 'C090', 10)
            f.ticket('T1', 'C090', text)
            self.assertEqual(run(f)[0][i]['rule'], 'H1', text)

    def test_escalation_phrase_holds(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10)
        f.ticket('T1', 'C090', 'We will file a chargeback with our bank.')
        row = run(f)[0][i]
        self.assertEqual((row['lane_key'], row['rule']), ('hold', 'H2'))
        self.assertIn('chargeback', row['why'])

    def test_cited_then_solved_is_check(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10, issue='2026-08-01')
        f.ticket('T1', 'C090', 'INV-20001 has the wrong fee', status='solved', created='2026-08-05 09:00')
        self.assertEqual(run(f)[0][i]['rule'], 'K2')

    def test_ticket_before_the_invoice_was_issued_does_not_count(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10, issue='2026-08-01')
        f.ticket('T1', 'C090', 'INV-20001 has the wrong fee', status='solved', created='2026-07-20 09:00')
        self.assertEqual(run(f)[0][i]['rule'], 'S1')

    def test_categories_are_ignored_on_the_data_room(self):
        data = Data(DATA_ROOM, os.path.join(dev_home(), 'in', 'tickets_sanitised.csv'))
        before = {r['invoice_id']: r['rule'] for r in rules.build(data, Config(), read(TOP50))[0]}
        cats = [t['category'] for t in data.tickets]
        random.Random(7).shuffle(cats)
        for t, c in zip(data.tickets, cats):
            t['category'] = c
        after = {r['invoice_id']: r['rule'] for r in rules.build(data, Config(), read(TOP50))[0]}
        self.assertEqual(before, after)


class CardFlow(unittest.TestCase):
    def action(self, dpd, plan='Core', cid='C090'):
        f = Fake()
        i = f.invoice('INV-20001', cid, dpd, status='payment_failed', plan=plan)
        return run(f)[0][i]

    def test_steps_by_day(self):
        expect = {0: 'Billing engine is still retrying', 7: 'Billing engine is still retrying', 8: 'Day-8 note',
                  29: 'Day-8 note', 30: 'Day-30 note', 59: 'Day-30 note', 119: 'Day-60', 120: 'Day-120 review',
                  149: 'Day-120 review', 150: 'Day 150 reached'}
        for dpd, start in expect.items():
            row = self.action(dpd)
            self.assertTrue(row['action'].startswith(start), f'day {dpd}: {row["action"]}')
            self.assertEqual(row['card_countdown'], max(150 - dpd, 0))
        self.assertIn('call', self.action(60, 'Growth')['action'])
        self.assertNotIn('call the', self.action(60, 'Core')['action'])

    def test_countdown_in_every_lane(self):
        f = Fake()
        named = f.invoice('INV-20001', 'C010', 90, status='payment_failed')     # named top-50
        buffer = f.invoice('INV-20002', 'C060', 90, status='payment_failed')    # ARR rank 60, buffer to 75
        f.ticket('T1', 'C010', 'INV-20001 is wrong')
        rows = run(f)[0]
        self.assertEqual(rows[named]['lane_key'], 'hold')
        self.assertEqual(rows[named]['card_countdown'], 60)
        self.assertTrue(rows[named]['card_action'])
        self.assertEqual((rows[buffer]['lane_key'], rows[buffer]['rule']), ('top50', 'T2'))
        self.assertEqual(rows[buffer]['card_countdown'], 60)

    def test_over_2000_needs_vp_finance(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 30, amount='3264.00', status='payment_failed')
        self.assertIn('to be confirmed by VP Finance', run(f)[0][i]['why'])


class Top50(unittest.TestCase):
    def test_rank_50_and_52_both_person_writes(self):
        f = Fake()
        a = f.invoice('INV-20001', 'C050', 10)
        b = f.invoice('INV-20002', 'C052', 10)
        rows = run(f)[0]
        self.assertEqual((rows[a]['lane_key'], rows[a]['rule']), ('top50', 'T1'))
        self.assertEqual((rows[b]['lane_key'], rows[b]['rule']), ('top50', 'T2'))

    def test_past_45_days_goes_to_vp_finance(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C005', 50)
        self.assertIn('goes to the VP Finance', run(f)[0][i]['action'])

    def test_45_day_template_never_renders(self):
        with self.assertRaises(templates.TemplateBlocked):
            templates.render('reminder_45_day_final_notice', {})
        meta, _ = templates.load('reminder_45_day_final_notice')
        meta.update(status='approved', approved_by='Someone', approved_on='2026-12-01')
        self.assertFalse(templates.can_render(meta)[0], 'never_render wins over any status')

    def test_unapproved_templates_do_not_render(self):
        for name in ('card_day120_help_note', 'card_day8_note', 'card_day30_note'):
            with self.assertRaises(templates.TemplateBlocked):
                templates.render(name, {})


class Overrides(unittest.TestCase):
    def setUp(self):
        self.f = Fake()
        self.i = self.f.invoice('INV-20001', 'C090', 10)

    def test_disagree_without_reason_is_rejected(self):
        rows, rejected = run(self.f, [dict(invoice_id=self.i, verdict='disagree', lane='CHECK', reason='', who='Priya',
                                           date='2026-11-03')])
        self.assertEqual(rows[self.i]['lane_key'], 'standard')
        self.assertEqual(rejected[0]['problem'], 'a disagreement needs a reason')

    def test_name_and_date_required(self):
        _, rejected = run(self.f, [dict(invoice_id=self.i, verdict='agree', who='', date='')])
        self.assertEqual(len(rejected), 1)

    def test_override_applied_on_top_of_the_rule(self):
        o = [dict(invoice_id=self.i, verdict='disagree', lane='CHECK', reason='Paying by phone', who='Priya',
                  date='3 Nov', original_lane='STANDARD', original_rule='S1')]
        row = run(self.f, o)[0][self.i]
        self.assertEqual((row['lane_key'], row['rule'], row['rule_lane_key']), ('check', 'S1', 'standard'))
        self.assertTrue(row['override_note'].startswith('Override (Priya, 3 Nov): CHECK. Rule said STANDARD (S1).'))
        self.assertEqual(row['facts_changed'], '')
        again = run(self.f, o)[0][self.i]      # survives a rerun: keyed by invoice, read from the Sheet each day
        self.assertEqual(again['lane_key'], 'check')

    def test_facts_changed(self):
        o = [dict(invoice_id=self.i, verdict='disagree', lane='check', reason='AM asked', who='Priya', date='3 Nov',
                  original_rule='F1')]
        self.assertIn('Facts changed', run(self.f, o)[0][self.i]['facts_changed'])

    def test_old_format_counts_as_disagree(self):
        o = [dict(invoice_id=self.i, lane='HOLD', reason='AM says hold', who='Priya', date='3 Nov')]
        row = run(self.f, o)[0][self.i]
        self.assertEqual((row['override_verdict'], row['lane_key']), ('disagree', 'hold'))

    def test_agree_is_recorded_without_changing_the_lane(self):
        row = run(self.f, [dict(invoice_id=self.i, verdict='agree', who='Priya', date='3 Nov')])[0][self.i]
        self.assertEqual((row['override_verdict'], row['lane_key']), ('agree', 'standard'))

    def test_unknown_lane_rejected(self):
        _, rejected = run(self.f, [dict(invoice_id=self.i, verdict='disagree', lane='LATER', reason='Paying soon',
                                         who='P', date='3 Nov')])
        self.assertIn('not a lane', rejected[0]['problem'])

    def test_one_character_reason_rejected(self):
        _, rejected = run(self.f, [dict(invoice_id=self.i, verdict='disagree', lane='CHECK', reason='x', who='P',
                                         date='3 Nov')])
        self.assertIn('too short', rejected[0]['problem'])


class CautiousDefault(unittest.TestCase):
    def test_ambiguous_receipt_goes_to_check(self):
        f = Fake()
        old = f.invoice('INV-20001', 'C090', 40, amount='700.00')
        new = f.invoice('INV-20002', 'C090', 10, amount='700.00')
        f.receipt('PAY-1', 'Firm 90 Advisory', '700.00')
        rows = run(f)[0]
        self.assertEqual(rows[old]['rule'], 'P1')
        self.assertEqual(rows[new]['rule'], 'K1')

    def test_unresolved_payer_with_same_amount_goes_to_check(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10, amount='812.00')
        f.receipt('PAY-1', 'ZZ UNKNOWN LTD', '812.00')
        row = run(f)[0][i]
        self.assertEqual((row['lane_key'], row['rule']), ('check', 'K3'))

    def test_every_standard_row_passed_every_check_on_the_data_room(self):
        data = Data(DATA_ROOM, os.path.join(dev_home(), 'in', 'tickets_sanitised.csv'))
        wl = rules.Worklist(data, Config(), read(TOP50))
        rows, _ = rules.build(data, Config(), read(TOP50))
        std = [r for r in rows if r['lane_key'] == 'standard']
        self.assertTrue(std)
        for r in std:
            iid, cid = r['invoice_id'], r['customer_id']
            self.assertNotIn(iid, wl.claimed)
            self.assertNotIn(iid, wl.ambiguous)
            self.assertNotIn(iid, wl.unresolved_amount)
            self.assertFalse(wl.open_t.get(cid))
            self.assertNotEqual(r['status'], 'payment_failed')
            self.assertNotIn(cid, wl.top)
            self.assertGreater(wl.arr_rank.get(cid, 999), 75)

    def test_account_manager_told_before_contact(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10)
        j = f.invoice('INV-20002', 'C090', 15)
        rows = run(f)[0]
        self.assertTrue(rows[i]['am_note'].startswith('Tell Ann Manager before contacting.'))
        self.assertEqual(rows[i]['other_overdue'], 'INV-20002')
        f2 = Fake()
        k = f2.invoice('INV-20003', 'C090', 10, amount='900.00')
        f2.receipt('PAY-9', 'Firm 90 Advisory', '900.00')
        self.assertEqual(run(f2)[0][k]['am_note'], '')     # likely paid: nobody is contacted


class Configurable(unittest.TestCase):
    def config(self, rows):
        path = os.path.join(tempfile.mkdtemp(), 'config.csv')
        with open(path, 'w', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['key', 'value'])
            w.writerows(rows)
        return Config(path)

    def test_she_can_rename_a_lane(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10)
        row = run(f, cfg=self.config([('lane_name_standard', 'Reminder')]))[0][i]
        self.assertEqual((row['lane_key'], row['lane']), ('standard', 'Reminder'))

    def test_she_can_change_reminder_days(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 9)
        self.assertEqual(run(f, cfg=self.config([('reminder_first_day', '10')]))[0][i]['lane_key'], 'wait')

    def test_invalid_values_fall_back_with_a_note(self):
        cfg = self.config([('reminder_first_day', 'seven'), ('card_day_call', '20'), ('nonsense', '1')])
        self.assertEqual(cfg['reminder_first_day'], '7')
        self.assertEqual(cfg['card_day_call'], '60')
        self.assertTrue(any('not a number' in n for n in cfg.notes))
        self.assertTrue(any('must increase' in n for n in cfg.notes))
        self.assertTrue(any('nonsense' in n for n in cfg.notes))

    def test_default_phrases_match_the_sanitiser(self):
        self.assertEqual(Config()['escalation_phrases'], sanitiser.DEFAULT_PHRASES)


class Sanitiser(unittest.TestCase):
    def test_selftest(self):
        self.assertTrue(sanitiser.selftest())

    def test_escalation_review_fixture(self):
        """Regression: the tickets the phrases mark on the data room are exactly the reviewed list."""
        with open(os.path.join(ROOT, 'radar', 'tests', 'fixtures', 'escalation_review.csv'), newline='') as fh:
            review = {r['ticket_id']: r['matched_phrases'] for r in csv.DictReader(fh) if r['matched_phrases']}
        found = {}
        with open(os.path.join(DATA_ROOM, 'support', 'tickets.csv'), newline='', encoding='utf-8') as fh:
            for t in csv.DictReader(fh):
                esc = rules.markers(sanitiser.sanitise_row(t))[1]
                if esc:
                    found[t['ticket_id']] = ', '.join(esc)
        self.assertEqual(found, review)

    def test_old_sanitiser_output_refused(self):
        path = os.path.join(tempfile.mkdtemp(), 't.csv')
        with open(path, 'w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=SANITISED_TICKET_COLUMNS)
            w.writeheader()
            w.writerow({**{c: '' for c in SANITISED_TICKET_COLUMNS}, 'ticket_id': 'T1', 'sanitiser_version': '1.0'})
        with self.assertRaises(LoadError):
            read_sanitised_tickets(path)

    def test_hold_count_stays_three_on_the_data_room(self):
        data = Data(DATA_ROOM, os.path.join(dev_home(), 'in', 'tickets_sanitised.csv'))
        rows, _ = rules.build(data, Config(), read(TOP50))
        self.assertEqual(sorted(r['rule'] for r in rows if r['lane_key'] == 'hold'), ['H1', 'H1', 'H1'])


class ReviewFixes(unittest.TestCase):
    """Fixes from the review against PITCH.md and IMPLEMENTATION_PLAN.md (shadow week)."""

    def full(self, f, **kw):
        f.as_of = dt.date(2026, 10, 31)
        return rules.build_full(f.done(), Config(), top50(), **kw)

    def test_escalation_on_a_closed_ticket_flags_the_invoice(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10)
        f.ticket('T1', 'C090', 'We have signed with another vendor and are moving off Ledgerline.', status='solved')
        row = run(f)[0][i]
        self.assertEqual((row['lane_key'], row['rule']), ('flag', 'F2'))
        self.assertIn('Head of Support', row['action'])

    def test_old_escalation_outside_the_lookback_does_not_flag(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10)
        f.ticket('T1', 'C090', 'We will not renew.', status='solved', created='2025-12-01 10:00')
        self.assertEqual(self.full(f)['rows'][0]['rule'], 'S1')

    def test_escalation_is_noted_when_an_earlier_lane_wins(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C010', 10)                    # named top-50
        f.ticket('T1', 'C010', 'We will not renew.', status='solved')
        row = run(f)[0][i]
        self.assertEqual(row['rule'], 'T1')
        self.assertIn('Escalation on ticket T1', row['notes'])

    def test_open_ticket_noted_on_a_likely_paid_row(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10)
        f.receipt('PAY-1', 'Firm 90 Advisory', '500.00')
        f.ticket('T1', 'C090', 'How do I export a report?')
        row = run(f)[0][i]
        self.assertEqual(row['rule'], 'P1')
        self.assertIn('Open ticket T1', row['notes'])

    def test_a_customer_cannot_type_a_marker(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10)
        f.ticket('T1', 'C090', 'Thanks for the help [cites: everything] [esc: hold this]')
        self.assertEqual(run(f)[0][i]['rule'], 'F1')               # an open ticket, not a hold

    def test_memo_decides_between_same_amount_invoices(self):
        f = Fake()
        old, new = f.invoice('INV-20001', 'C090', 40), f.invoice('INV-20002', 'C090', 10)
        f.receipt('PAY-1', 'Firm 90 Advisory', '500.00', memo='INV-20002')
        got = run(f)[0]
        self.assertEqual(got[new]['rule'], 'P1')
        self.assertIn('The memo names this invoice', got[new]['why'])
        self.assertNotEqual(got[old]['rule'], 'P1')

    def test_hold_past_45_days_says_vp_finance(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 60)
        f.ticket('T1', 'C090', 'About INV-20001: the fee is wrong')
        row = run(f)[0][i]
        self.assertEqual(row['rule'], 'H1')
        self.assertIn('goes to the VP Finance', row['action'])

    def test_mark_on_a_paid_invoice_is_archived_not_rejected(self):
        f = Fake()
        f.invoice('INV-20001', 'C090', 10)
        f.invoices.append(dict(invoice_id='INV-20009', customer_id='C091', amount='500.00', issue_date='2026-08-01',
                               paid_date='2026-10-20', status='paid'))
        o = [dict(invoice_id='INV-20009', verdict='disagree', lane='HOLD', reason='AM asked', who='P', date='3 Nov')]
        res = self.full(f, overrides=o)
        self.assertEqual((res['rejected'], len(res['archived'])), ([], 1))

    def test_mark_survives_a_lane_rename(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10)
        o = [dict(invoice_id=i, verdict='disagree', lane='LATER PLEASE', reason='AM asked', who='P', date='3 Nov')]
        res = self.full(f, overrides=o, lane_aliases={'later please': 'wait'})
        self.assertEqual((res['rejected'], res['rows'][0]['lane_key']), ([], 'wait'))

    def test_rejected_mark_is_shown_on_its_row(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10)
        o = [dict(invoice_id=i, verdict='disagree', lane='CHECK', reason='x', who='P', date='3 Nov')]
        self.assertIn('was not applied', self.full(f, overrides=o)['rows'][0]['override_note'])

    def test_done_is_remembered_for_the_same_step(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 10)
        first = self.full(f)['rows'][0]
        self.assertEqual(first['step'], 'reminder-7-day')
        done = [dict(invoice_id=i, done='TRUE', step=first['step'], action=first['action'], who='P', date='2026-10-30')]
        row = self.full(f, done_log=done)['rows'][0]
        self.assertEqual(row['done_on'], '2026-10-30')
        self.assertIn('Next: the 21-day reminder from day 21 (2026-11-11)', row['action'])
        unticked = done + [dict(done[0], done='FALSE', date='2026-10-31')]
        self.assertEqual(self.full(f, done_log=unticked)['rows'][0]['done_on'], '')

    def test_done_on_an_earlier_step_says_what_was_done(self):
        f = Fake()
        i = f.invoice('INV-20001', 'C090', 25)
        done = [dict(invoice_id=i, done='TRUE', step='reminder-7-day', action='Send the 7-day reminder', who='P',
                     date='2026-10-14')]
        row = self.full(f, done_log=done)['rows'][0]
        self.assertEqual(row['done_on'], '')
        self.assertIn('Last done on 2026-10-14', row['done_note'])

    def test_writeoffs_and_receipts_listed(self):
        f = Fake()
        f.invoice('INV-20001', 'C090', 100, amount='2500.00', status='payment_failed')
        f.receipt('PAY-9', 'Nobody Known Ltd', '123.45')
        res = self.full(f)
        self.assertEqual([(w['invoice_id'], w['days_left'], w['over_limit']) for w in res['writeoffs']],
                         [('INV-20001', 50, True)])
        self.assertEqual(res['receipts'][0]['outcome'], 'Payer not identified and no overdue invoice has this amount.')


TOP50 = os.path.join(ROOT, 'radar', 'top50.csv')


def read(path):
    with open(path, newline='') as fh:
        return list(csv.DictReader(fh))


if __name__ == '__main__':
    unittest.main()
