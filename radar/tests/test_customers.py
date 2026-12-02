"""WP4 loading and identity resolution, WP5 renewal radar and health, WP6 Customer 360.

Synthetic records for the rules, then the data room for the figures and the links."""
import csv
import datetime as dt
import json
import os
import re
import shutil
import tempfile
import types
import unittest

from radar.tests.helpers import DATA_ROOM, dev_home, out
from radar.lib import customer360, identity, renewals
from radar.lib.config import Config
from radar.lib.load import Data, LoadError, SCHEMA, TYPES, check_types

D = dt.date


def rows(path):
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- WP4: loading
class Loading(unittest.TestCase):
    """Header and type checks stop the run with a message that names the file, the column and the line."""

    def test_types_cover_only_real_columns(self):
        for name, cols in TYPES.items():
            self.assertTrue(set(cols) <= set(SCHEMA[name]), name)

    def test_bad_values_are_named(self):
        good = dict(issue_date='2026-10-01', due_date='2026-10-31', paid_date='', amount='100.00')
        check_types('invoices.csv', [good], TYPES['finance/invoices.csv'])       # blank paid_date is allowed
        for col, bad, want in (('due_date', '31/10/2026', 'YYYY-MM-DD'), ('amount', '$100', 'a number'),
                               ('issue_date', '', 'YYYY-MM-DD (required)'), ('paid_date', '2026-13-01', 'YYYY-MM-DD')):
            with self.subTest(col=col), self.assertRaises(LoadError) as e:
                check_types('invoices.csv', [good, dict(good, **{col: bad})], TYPES['finance/invoices.csv'])
            self.assertIn(f'{col}: 1 row(s) not {want}', str(e.exception))
            self.assertIn('line 3', str(e.exception))

    def test_lead_times_and_usage_months(self):
        with self.assertRaises(LoadError):
            check_types('leads.csv', [dict(created_at='2026-10-01T09:00:00')], TYPES['sales/leads.csv'])
        with self.assertRaises(LoadError):
            check_types('usage.csv', [dict(month='2026-10-01', seats_licensed='5', active_users='3')],
                        TYPES['product/usage_monthly.csv'])

    def test_a_damaged_export_stops_the_run(self):
        """A copy of the data room with one bad date: the loader refuses it."""
        tmp = tempfile.mkdtemp(prefix='radar_load_')
        data = os.path.join(tmp, 'data')
        shutil.copytree(DATA_ROOM, data, ignore=shutil.ignore_patterns('docs', 'marketing', 'people'))
        path = os.path.join(data, 'finance', 'payments.csv')
        with open(path, encoding='utf-8') as f:
            lines = f.read().splitlines()
        first = lines[1].split(',')
        first[1] = '1 Oct 2026'                                    # received_date
        lines[1] = ','.join(first)
        with open(path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
        with self.assertRaises(LoadError) as e:
            Data(data, os.path.join(dev_home(), 'in', 'tickets_sanitised.csv'))
        self.assertIn('payments.csv: received_date', str(e.exception))

    def test_data_room_loads(self):
        d = Data(DATA_ROOM, os.path.join(dev_home(), 'in', 'tickets_sanitised.csv'))
        self.assertEqual(d.as_of, D(2026, 10, 31))


# ---------------------------------------------------------------- WP4: identity
def fake_data(customers, invoices=(), payments=()):
    customers = [dict(dict(website='', status='active'), **c) for c in customers]
    invoices = list(invoices)
    return types.SimpleNamespace(customers=customers, customer_by_id={c['customer_id']: c for c in customers},
                                 invoices=invoices, invoice_by_id={i['invoice_id']: i for i in invoices},
                                 payments=list(payments))


class Names(unittest.TestCase):
    def test_standard_name_form(self):
        for raw, want in (('Hume Consulting LLP', 'hume consulting'), ('Smith & Co', 'smith'),
                          ('Smith + Jones Partners', 'smith and jones'), ('A.B. Holdings, Ltd.', 'a b holdings'),
                          ('Brandt Ashby Group LLC', 'brandt ashby'), ('Group', 'group'), ('', '')):
            self.assertEqual(identity.std_name(raw), want, raw)

    def test_compact_is_exact(self):
        self.assertEqual(identity.compact('Hume Consulting, LLP'), 'humeconsultingllp')
        self.assertNotEqual(identity.compact('Hume Consulting'), identity.compact('Hume Consulting LLP'))

    def test_free_mail_never_matches(self):
        for d in ('gmail.com', 'googlemail.com', 'outlook.co.uk', 'yahoo.fr', 'icloud.com', 'proton.me'):
            self.assertTrue(identity.is_free_mail(d), d)
        self.assertFalse(identity.is_free_mail('humeconsulting.example'))


class Resolution(unittest.TestCase):
    def setUp(self):
        custs = [dict(customer_id='C1', name='Hume Consulting LLP', website='humeconsulting.example'),
                 dict(customer_id='C2', name='Acme Partners', website='acme.example'),
                 dict(customer_id='C3', name='Acme Partners Group', website='acme.example'),   # shared domain
                 dict(customer_id='C4', name='Gmail Lovers Inc', website='gmail.com')]
        inv = [dict(invoice_id='I1', customer_id='C1'), dict(invoice_id='I2', customer_id='C2'),
               dict(invoice_id='I3', customer_id='C3')]
        pay = [dict(payer_name='HUME CONSULTING', invoice_id='I1'),
               dict(payer_name='ACME', invoice_id='I2'), dict(payer_name='ACME', invoice_id='I3')]   # ambiguous
        self.id = identity.Identity(fake_data(custs, inv, pay))

    def test_alias_learned_from_applied_payments(self):
        self.assertEqual(self.id.resolve_payer('Hume Consulting'), ('C1', 'alias'))
        self.assertEqual(self.id.payer_variants(), [('HUME CONSULTING', 'C1')])

    def test_ambiguous_alias_is_not_used(self):
        self.assertIn('acme', self.id.ambiguous_aliases)
        self.assertEqual(self.id.resolve_payer('ACME'), (None, None))
        self.assertEqual(self.id.resolve_name('ACME'), (None, None))

    def test_receipts_stay_strict(self):
        """Suffix stripping is for leads, tickets and search; never for receipts."""
        self.assertEqual(self.id.resolve_payer('Hume Consulting Ltd'), (None, None))
        self.assertEqual(self.id.resolve_name('Hume Consulting Ltd'), ('C1', 'standard name'))
        # two customers share the standard form "acme": not resolved even loosely
        self.assertEqual(self.id.resolve_name('Acme Ltd'), (None, None))

    def test_domains(self):
        self.assertEqual(self.id.resolve_email('jo@HumeConsulting.example'), 'C1')
        self.assertIsNone(self.id.resolve_email('jo@acme.example'))         # two customers: not used
        self.assertIsNone(self.id.resolve_email('jo@gmail.com'))            # free mail, even if a customer lists it
        self.assertIsNone(self.id.resolve_email('not an email'))

    def test_confirmed_aliases(self):
        one = identity.Identity(fake_data(self.id.data.customers), [dict(name='HC London', customer_id='C1',
                                                                        confirmations=1)])
        self.assertEqual(one.resolve_name('HC London'), ('C1', 'confirmed alias'))
        self.assertEqual(one.resolve_payer('HC London'), (None, None))
        two = identity.Identity(fake_data(self.id.data.customers), [dict(name='HC London', customer_id='C1',
                                                                        confirmations=2)])
        self.assertEqual(two.resolve_payer('HC London'), ('C1', 'confirmed alias'))

    def test_search(self):
        self.assertEqual(self.id.search('c1'), ['C1'])
        self.assertEqual(self.id.search('hume consulting')[0], 'C1')
        self.assertEqual(self.id.search('humeconsulting.example'), ['C1'])
        self.assertEqual(set(self.id.search('acme')), {'C2', 'C3'})
        self.assertEqual(self.id.search('   '), [])


# ---------------------------------------------------------------- WP5: health and the renewal radar
class Risk(unittest.TestCase):
    def setUp(self):
        self.cfg = Config()

    def pts(self, seat=0.9, tickets=0, overdue_days=(), nps=None):
        od = [dict(days_past_due=str(d)) for d in overdue_days]
        return renewals.risk(self.cfg, seat, tickets, od, dict(score=str(nps), responded_on='2026-10-01')
                             if nps is not None else None)

    def test_each_signal_and_its_boundary(self):
        self.assertEqual(self.pts()[0], 0)
        self.assertEqual(self.pts(seat=0.5)[0], 0)              # under 50% only
        self.assertEqual(self.pts(seat=0.49)[0], 3)
        self.assertEqual(self.pts(tickets=2)[0], 1)              # one point however many tickets
        self.assertEqual(self.pts(overdue_days=(45,))[0], 1)
        self.assertEqual(self.pts(overdue_days=(10, 46))[0], 2)  # replaces the 1, does not add to it
        self.assertEqual(self.pts(nps=6)[0], 2)
        self.assertEqual(self.pts(nps=7)[0], 0)
        self.assertEqual(self.pts(seat=0.2, tickets=1, overdue_days=(60,), nps=0)[0], 8)

    def test_reasons_show_the_weights(self):
        pts, why = self.pts(seat=0.3, nps=4)
        self.assertEqual(pts, 5)
        self.assertEqual(why, ['Seat use 30% (under 50%): +3', 'Latest NPS 4 (2026-10-01): +2'])

    def test_unknown_usage_is_said_not_hidden(self):
        pts, why = self.pts(seat=None)
        self.assertEqual(pts, 0)
        self.assertIn('No product usage data', why[0])

    def test_badge(self):
        self.assertEqual([renewals.badge(self.cfg, p) for p in (0, 1, 2, 3, 8)],
                         ['green', 'amber', 'amber', 'red', 'red'])

    def test_weights_come_from_config(self):
        self.cfg['risk_low_seat_use'] = '5'
        self.assertEqual(self.pts(seat=0.1)[0], 5)

    def test_escalation_counts_open_or_solved(self):
        t = dict(ticket_id='T1', created_at='2026-09-01 10:00', status='solved',
                 body='We are leaving. [esc: moving off ledgerline]')
        pts, why = renewals.risk(self.cfg, 0.9, 0, [], None, [t])
        self.assertEqual(pts, 3)
        self.assertIn('Ticket T1 (2026-09-01, solved) has an escalation phrase (moving off ledgerline): +3', why)

    def test_old_nps_does_not_count(self):
        as_of = dt.date(2026, 10, 31)
        self.assertTrue(renewals.nps_counts(self.cfg, dict(responded_on='2026-06-01'), as_of))
        self.assertFalse(renewals.nps_counts(self.cfg, dict(responded_on='2026-01-15'), as_of))

    def test_over_45_follows_the_vp_day(self):
        self.cfg['reminder_vp_day'] = '60'
        self.assertEqual(self.pts(overdue_days=(50,))[0], 1)


class RenewalRadar(unittest.TestCase):
    def test_window_rank_and_status(self):
        as_of = D(2026, 10, 31)
        cfg = Config()
        f = lambda cid, days, pts, arr, status='active': dict(
            customer_id=cid, status=status, renewal_date=(as_of + dt.timedelta(days=days)).isoformat(),
            risk_points=pts, arr=str(arr))
        facts = {x['customer_id']: x for x in (
            f('today', 0, 9, 1), f('first', 1, 3, 100), f('last', 120, 3, 900), f('after', 121, 9, 1),
            f('churned', 10, 9, 1, 'churned'), f('safe', 30, 0, 5000))}
        got, end = renewals.renewal_radar(types.SimpleNamespace(as_of=as_of), cfg, facts)
        self.assertEqual(end, D(2027, 2, 28))                     # the pitch's "by February 2027"
        self.assertEqual([r['customer_id'] for r in got], ['last', 'first', 'safe'])
        self.assertEqual(got[0]['days_to_renewal'], 120)

    def test_seat_use_and_expansion_on_facts(self):
        facts = {r['customer_id']: r for r in rows(out('customer_facts.csv'))}
        for r in facts.values():
            if r['status'] != 'active':
                self.assertEqual((r['health'], r['expansion']), ('', ''))
                continue
            self.assertEqual(r['expansion'] == 'yes', int(r['active_users']) >= int(r['seats_licensed']))
            self.assertAlmostEqual(float(r['seat_use']), int(r['active_users']) / int(r['seats_licensed']), delta=0.0006)
            self.assertLessEqual(len(r['seat_trend'].split(';')), 6)

    def test_month_arithmetic(self):
        self.assertEqual(renewals.month_minus('2026-02', 3), '2025-11')
        self.assertEqual(renewals.month_minus('2026-12', 12), '2025-12')


class HealthAgainstHistory(unittest.TestCase):
    def test_pitch_figure(self):
        c = json.load(open(out('run.json'), encoding='utf-8'))['churn_backtest']
        self.assertEqual((c['churners'], c['under_half']), (43, 39))   # the pitch: 39 of 43 under 50%
        self.assertEqual(c['red'], 39)


# ---------------------------------------------------------------- WP6: Customer 360
class Facts(unittest.TestCase):
    REQUIRED = ('plan', 'arr', 'renewal_date', 'account_manager', 'seat_trend', 'open_tickets', 'overdue_invoices',
                'failed_cards', 'latest_nps', 'health', 'health_reasons')

    def test_one_row_per_customer_with_every_field(self):
        facts = rows(out('customer_facts.csv'))
        customers = rows(os.path.join(DATA_ROOM, 'customers', 'customers.csv'))
        self.assertEqual(sorted(r['customer_id'] for r in facts), sorted(c['customer_id'] for c in customers))
        for f in self.REQUIRED:
            self.assertIn(f, facts[0])
        for r in facts:
            if r['status'] == 'active':
                self.assertIn(r['health'], ('red', 'amber', 'green'))
                self.assertTrue(r['health_reasons'])

    def test_ticket_and_invoice_tables_hold_snippets_and_ar_rows_only(self):
        for t in rows(out('customer_tickets.csv')):
            self.assertLessEqual(len(re.split(r' \[(?:cites|esc): ', t['snippet'])[0]), 160)
        ar = {r['invoice_id'] for r in rows(os.path.join(DATA_ROOM, 'finance', 'ar_aging.csv'))}
        self.assertEqual({r['invoice_id'] for r in rows(out('customer_invoices.csv'))}, ar)


try:
    import flask  # noqa: F401
    HAVE_FLASK = True
except ImportError:
    HAVE_FLASK = False


@unittest.skipUnless(HAVE_FLASK, 'Flask not installed')
class EveryNameLinks(unittest.TestCase):
    """Every customer name on every other page links to /customer/<id>."""

    @classmethod
    def setUpClass(cls):
        from radar.tests.test_web import make_app
        cls.c = make_app().test_client()

    def links(self, url):
        html = self.c.get(url).get_data(as_text=True)
        return set(re.findall(r'href="/customer/(C\d+)"', html))

    def test_collections(self):
        # The worklist, plus the receipts waiting to be applied (their payer resolved to a customer).
        want = {r['customer_id'] for r in rows(out('worklist.csv'))} | \
            {r['customer_id'] for r in rows(out('receipts.csv')) if r['customer_id']}
        self.assertEqual(self.links('/collections'), want)

    def test_renewals(self):
        self.assertEqual(self.links('/renewals'), {r['customer_id'] for r in rows(out('renewals.csv'))})

    def test_leads_for_existing_customers(self):
        want = {r['customer_id'] for r in rows(out('leads.csv')) if r['customer_id']}
        self.assertTrue(want)
        self.assertEqual(self.links('/leads') & want, want)

    def test_fixes(self):
        want = {r['customer_id'] for r in rows(out('fixes.csv')) if r['customer_id']}
        self.assertTrue(want)
        self.assertEqual(want - self.links('/fixes'), set())

    def test_search_by_domain_and_alias(self):
        r = self.c.get('/search?q=lowellconsulting.example', follow_redirects=True).get_data(as_text=True)
        self.assertIn('Lowell', r)
        page = self.c.get('/customer/C1264').get_data(as_text=True)
        self.assertIn('Westbrook', page)


class ConsistencyChecks(unittest.TestCase):
    """WP4: plan, seats and ARR compared across the customer record, the current contract term and the latest
    usage month. The data room has no failures, so this proves the check would find one."""

    def test_each_mismatch_becomes_a_fix(self):
        from radar.lib import datafix
        cust = dict(customer_id='C1', name='Hume', status='active', plan='Growth', current_seats='10',
                    current_arr='12000')
        term = dict(customer_id='C1', term_start='2026-01-01', term_end='2026-12-31', plan='Growth', seats='10',
                    arr='12000')
        use = dict(customer_id='C1', month='2026-10', seats_licensed='10')
        data = lambda c=cust, t=term, u=use: types.SimpleNamespace(as_of=D(2026, 10, 31), customers=[c],
                                                                  contracts=[t] if t else [], usage=[u])
        self.assertEqual(datafix.consistency(data()), [])
        cases = (('plan', dict(term, plan='Core')), ('seats', dict(term, seats='12')), ('arr', dict(term, arr='9000')))
        for key, t in cases:
            with self.subTest(key=key):
                self.assertEqual([f['fix_id'] for f in datafix.consistency(data(t=t))], [f'consistency:C1:{key}'])
        self.assertEqual([f['fix_id'] for f in datafix.consistency(data(u=dict(use, seats_licensed='8')))],
                         ['consistency:C1:usage_seats'])
        self.assertEqual([f['fix_id'] for f in datafix.consistency(data(t=None))], ['consistency:C1:no_term'])
        self.assertEqual(datafix.consistency(data(c=dict(cust, status='churned'), t=None)), [])
