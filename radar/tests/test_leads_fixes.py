"""WP7 lead triage (fit score against the ICP, lead overrides in the weekly report) and WP8 data fixes (Support's
sender list and the unknown-sender fixes)."""
import csv
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest

from radar.tests.helpers import DATA_ROOM, ROOT, dev_home, out
from radar.lib import datafix, identity, leads, shadow
from radar.lib.load import LoadError, read_sender_list


def rows(path):
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def lead(i, day, size='50-199', title='Finance Director', country='United States', opp=False):
    return dict(lead_id=f'L{i}', created_at=f'{day} 09:00', company_size_reported=size, job_title=title, country=country,
                opportunity_id='O1' if opp else '')


# ---------------------------------------------------------------- WP7
class FitModel(unittest.TestCase):
    def history(self):
        out_, i = [], 0
        for size, n, opps in (('1-9', 200, 0), ('10-19', 200, 2), ('20-49', 200, 30), ('50-199', 200, 24)):
            for k in range(n):
                i += 1
                out_.append(lead(i, '2025-01-10', size, 'Finance Director' if k % 2 else 'Office Manager',
                                 opp=k < opps))
        return out_

    def test_size_scored_title_and_country_not(self):
        hist = self.history()
        verdicts = {l['lead_id']: ('Real prospect',) for l in hist}
        m = leads.fit_model(hist, verdicts, '2026-01-01')
        self.assertEqual(m['used'], ['size'])
        size = next(a for a in m['attributes'] if a['key'] == 'size')
        by = {v['value']: v for v in size['values']}
        self.assertEqual(by['10-19']['icp'], 'fits')
        self.assertTrue(by['10-19']['disagrees'])            # the ICP says fit, the data says below average
        self.assertFalse(by['20-49']['disagrees'])
        self.assertFalse(by['1-9']['disagrees'])             # not a fit, and converts below average: they agree
        score, used = leads.fit_score(m, lead(999, '2026-02-01', '20-49'))
        self.assertAlmostEqual(score, 0.15)
        self.assertEqual(used, ['size'])
        self.assertEqual(leads.fit_score(m, lead(998, '2026-02-01', '500+'))[1], [])   # unseen band: overall rate

    def test_no_peeking_at_later_leads(self):
        hist = self.history() + [lead(5000 + k, '2026-06-01', '1-9', opp=True) for k in range(300)]
        verdicts = {l['lead_id']: ('Real prospect',) for l in hist}
        m = leads.fit_model(hist, verdicts, '2026-01-01')
        by = {v['value']: v for a in m['attributes'] if a['key'] == 'size' for v in a['values']}
        self.assertEqual(by['1-9']['rate'], 0.0)

    def test_on_the_data_room(self):
        run = json.load(open(out('run.json'), encoding='utf-8'))
        f = run['lead_fit']
        self.assertEqual(f['used'], ['size'])
        self.assertGreater(f['backtest']['top_half'], 2 * f['backtest']['bottom_half'])
        size = {v['value']: v for a in f['attributes'] if a['key'] == 'size' for v in a['values']}
        self.assertTrue(size['10-19']['disagrees'])
        for r in rows(out('leads.csv')):
            if r['lane'] == 'Real prospect' and not r['override_by']:
                self.assertTrue(r['fit_basis'])
                self.assertNotEqual(r['fit_score'], '')


class Routing(unittest.TestCase):
    def test_size_split(self):
        from radar.lib.config import Config
        c = Config()
        self.assertEqual(leads.route(c, '50-199')[0], c['small_account_execs'])
        self.assertEqual(leads.route(c, '200-499')[0], c['large_account_execs'])
        self.assertEqual(leads.route(c, '500+')[0], c['large_account_execs'])
        self.assertEqual(leads.route(c, '')[0], 'SDR to check size')
        self.assertEqual(leads.route(c, '150-250')[0], 'SDR to check size')     # straddles 200
        self.assertEqual(leads.route(c, '1-9')[0], 'SDR to check fit')          # under the ICP's 10-staff floor
        self.assertEqual(leads.route(c, '10-19')[0], c['small_account_execs'])


class FixConfirmations(unittest.TestCase):
    def test_every_name_of_one_click_counts(self):
        from radar.lib.outputs import merge_fix_confirmations
        click = [dict(fix_id='name_lead:C1', action='confirm', alias_name=n, customer_id='C1', who='a', date='d1')
                 for n in ('Hume Co', 'Hume Consulting Group')]
        s = merge_fix_confirmations(click)['name_lead:C1']
        self.assertEqual((s['status'], s['alias_names']), ('confirmed', ['Hume Co', 'Hume Consulting Group']))

    def test_confirmed_and_rejected_is_disputed(self):
        from radar.lib.outputs import merge_fix_confirmations
        rows = [dict(fix_id='f', action='confirm', alias_name='X', customer_id='C1', who='a', date='d1'),
                dict(fix_id='f', action='reject', reason='Wrong customer', who='b', date='d2'),
                dict(fix_id='g', action='reject', reason='x', who='b', date='d2')]
        got = merge_fix_confirmations(rows)
        self.assertEqual(got['f']['status'], 'disputed')
        self.assertNotIn('g', got)                     # a one-character reason is not a rejection


class AliasSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from radar.tests.test_collections import Fake
        cls.data = Fake(20).done()
        cls.data.payments = []

    def test_a_name_that_starts_other_names_is_refused(self):
        ident = identity.Identity(self.data)
        self.assertIsNone(ident.alias_problem('Firm 1', 'C001'))
        self.assertIn('start with it', ident.alias_problem('Firm 1', 'C002'))
        self.assertIn('is the name of', ident.alias_problem('Firm 3 Advisory', 'C002'))

    def test_refused_and_colliding_aliases_are_not_used(self):
        ident = identity.Identity(self.data, [
            dict(name='Firm 1', customer_id='C002', confirmations=2, fix_type='payer_name'),
            dict(name='Blue Ledger', customer_id='C004', confirmations=1, fix_type='name_lead'),
            dict(name='Blue Ledger', customer_id='C005', confirmations=1, fix_type='name_lead'),
            dict(name='Green Desk', customer_id='C006', confirmations=2, fix_type='name_lead'),
        ])
        self.assertEqual(sorted(a['name'] for a in ident.refused_aliases), ['Blue Ledger', 'Blue Ledger', 'Firm 1'])
        self.assertEqual(ident.resolve_name('Green Desk'), ('C006', 'confirmed alias'))
        self.assertEqual(ident.resolve_payer('Green Desk'), (None, None))   # receipts: payer-name fixes only

    def test_trivial_spelling_is_not_a_name_fix(self):
        ident = identity.Identity(self.data)
        self.data.leads = [dict(email='a@firm7.example', company='FIRM 7 ADVISORY LLC'),
                           dict(email='b@firm8.example', company='Eight Partners')]
        got = {f['customer_id'] for f in datafix.name_mismatches(self.data, ident) if f['fix_type'] == 'name_lead'}
        self.assertEqual(got, {'C008'})


class LeadOverridesThisWeek(unittest.TestCase):
    def test_counts_and_rate(self):
        lr = [dict(lead_id=f'L{i}', rule='J1 spam', original_lane='Junk') for i in range(4)] + \
             [dict(lead_id='L9', rule='P1', original_lane='Real prospect')]
        ov = [dict(lead_id='L0', lane='Real prospect', reason='a real firm', who='Jules', date='2026-11-03'),
              dict(lead_id='L1', lane='Real prospect', reason='', who='Jules', date='2026-11-03'),         # no reason
              dict(lead_id='L2', lane='Real prospect', reason='old', who='Jules', date='2026-10-20')]       # last week
        w = shadow.week_lead_overrides(lr, ov, dt.date(2026, 11, 2), dt.date(2026, 11, 6))
        j1 = next(r for r in w['rows'] if r['rule'] == 'J1 spam')
        self.assertEqual((j1['shown'], j1['overridden'], j1['rate'], j1['rewrite']), (4, 1, 0.25, True))
        self.assertEqual([o['lead_id'] for o in w['overrides']], ['L0'])

    def test_in_the_run(self):
        run = json.load(open(out('run.json'), encoding='utf-8'))
        self.assertEqual(run['week_lead_overrides']['total']['shown'], len(rows(out('leads.csv'))))


# ---------------------------------------------------------------- WP8
sys.path.insert(0, os.path.join(ROOT, 'radar'))
import sanitise_tickets  # noqa: E402


class SenderList(unittest.TestCase):
    RAW = [dict(ticket_id='T1', created_at='2026-10-01 09:00', customer_id='C1', requester_name='Jo Bloggs',
                requester_email='Jo@Hume.example', subject='secret', body='card 4242 4242 4242 4242'),
           dict(ticket_id='T2', created_at='2026-10-05 09:00', customer_id='C1', requester_name='Jo Bloggs',
                requester_email='jo@hume.example', subject='x', body='y'),
           dict(ticket_id='T3', created_at='2026-10-06 09:00', customer_id='C2', requester_name='Ann',
                requester_email='', subject='x', body='y')]

    def test_no_ticket_text(self):
        sl = sanitise_tickets.sender_list(self.RAW)
        self.assertEqual(sl, [dict(sender_name='Jo Bloggs', sender_email='jo@hume.example', customer_id='C1', tickets=2,
                                   first_ticket='2026-10-01', last_ticket='2026-10-05')])
        self.assertEqual(sanitise_tickets.SENDER_COLUMNS, list(sl[0]))

    def test_cli_flag(self):
        d = tempfile.mkdtemp()
        raw = os.path.join(d, 'raw.csv')
        with open(raw, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=['ticket_id', 'created_at', 'customer_id', 'customer_name', 'requester_name',
                                              'requester_email', 'category', 'priority', 'status', 'resolved_at',
                                              'subject', 'body'])
            w.writeheader()
            for r in self.RAW:
                w.writerow(dict(r, customer_name='', category='', priority='', status='open', resolved_at=''))
        p = subprocess.run([sys.executable, os.path.join(ROOT, 'radar', 'sanitise_tickets.py'), raw,
                            os.path.join(d, 'san.csv'), '--senders', os.path.join(d, 'senders.csv')],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        text = open(os.path.join(d, 'senders.csv'), encoding='utf-8').read()
        self.assertNotIn('4242', text)
        self.assertNotIn('secret', text)
        self.assertEqual(len(read_sender_list(os.path.join(d, 'senders.csv'))), 1)

    def test_loader_refuses_anything_else(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'ticket_senders.csv')
        with open(p, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerows([sanitise_tickets.SENDER_COLUMNS + ['body'], ['a', 'a@x.example', 'C1', '1',
                                                                                  '2026-10-01', '2026-10-01', 'text']])
        with self.assertRaises(LoadError):
            read_sender_list(p)
        self.assertIsNone(read_sender_list(os.path.join(d, 'missing.csv')))


class UnknownSenders(unittest.TestCase):
    def data(self):
        custs = [dict(customer_id='C1', name='Hume', website='hume.example', status='active'),
                 dict(customer_id='C2', name='Acme', website='acme.example', status='active')]
        return types.SimpleNamespace(customers=custs, customer_by_id={c['customer_id']: c for c in custs},
                                     contacts=[dict(email='known@hume.example')], invoices=[], invoice_by_id={},
                                     payments=[])

    def test_suggestions(self):
        d = self.data()
        ident = identity.Identity(d)
        s = lambda email, cid: dict(sender_name='X', sender_email=email, customer_id=cid, tickets='2',
                                    first_ticket='2026-10-01', last_ticket='2026-10-02')
        got = datafix.unknown_senders(d, ident, [s('known@hume.example', 'C1'), s('new@hume.example', 'C1'),
                                                 s('new@acme.example', 'C1'), s('x@gmail.com', 'C1'), s('y@acme.example', '')])
        self.assertEqual([f['fix_id'] for f in got], ['unknown_sender:new@hume.example', 'unknown_sender:new@acme.example',
                                                      'unknown_sender:x@gmail.com', 'unknown_sender:y@acme.example'])
        self.assertIn('domain matches', got[0]['suggestion'])
        self.assertIn('domain belongs to Acme', got[1]['suggestion'])
        self.assertIn('not the customer\'s website', got[2]['suggestion'])
        self.assertEqual(got[3]['customer_id'], 'C2')                 # no customer on the ticket: matched by domain

    def test_placeholder_without_the_list(self):
        got = datafix.unknown_senders(self.data(), identity.Identity(self.data()), None)
        self.assertEqual([f['fix_id'] for f in got], ['unknown_sender:pending'])

    def test_data_room_reproduces_471(self):
        from radar import run_daily
        home = tempfile.mkdtemp(prefix='radar_senders_')
        assert run_daily.main(['--dev', '--dev-senders', '--home', home, '--runner', 'Test']) == 0
        fig = {f['figure']: f for f in json.load(open(os.path.join(home, 'out', 'run.json')))['acceptance']}
        self.assertTrue(fig['Unknown ticket senders']['ok'], fig['Unknown ticket senders'])
        senders = rows(os.path.join(home, 'in', 'ticket_senders.csv'))
        self.assertEqual(list(senders[0]), sanitise_tickets.SENDER_COLUMNS)
        try:
            from radar.tests.test_web import make_app
            import flask  # noqa: F401
        except ImportError:
            return
        html = make_app(home=home).test_client().get('/fixes?type=unknown_sender').get_data(as_text=True)
        self.assertIn('value="unknown_sender:', html)                 # real rows can be confirmed
        self.assertNotIn('Awaiting Head of Support', html)

    def test_default_run_waits_for_approval(self):
        fig = {f['figure']: f for f in json.load(open(out('run.json')))['acceptance']}
        self.assertEqual(fig['Unknown ticket senders']['got'], 'not run')
        pending = [r for r in rows(out('fixes.csv')) if r['fix_type'] == 'unknown_sender']
        self.assertEqual([r['fix_id'] for r in pending], ['unknown_sender:pending'])


class LeadOverrideSurvivesTheRun(unittest.TestCase):
    def test_override_applied_next_run_and_kept(self):
        import shutil
        from radar import run_daily
        home = tempfile.mkdtemp(prefix='radar_leadov_')
        shutil.copytree(os.path.join(dev_home(), 'in'), os.path.join(home, 'in'))
        junk = next(r for r in rows(out('leads.csv')) if r['lane'] == 'Junk')
        os.makedirs(os.path.join(home, 'from_app'))
        with open(os.path.join(home, 'from_app', 'lead_overrides_jules_tan.csv'), 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=['lead_id', 'lane', 'reason', 'who', 'date'])
            w.writeheader()
            w.writerow(dict(lead_id=junk['lead_id'], lane='Real prospect', reason='Known firm, asked for a demo by phone',
                            who='Jules Tan', date='2026-10-31'))
        for _ in range(2):                                            # survives a second run too
            assert run_daily.main(['--dev', '--home', home, '--runner', 'Test']) == 0
            got = next(r for r in rows(os.path.join(home, 'out', 'leads.csv')) if r['lead_id'] == junk['lead_id'])
            self.assertEqual((got['lane'], got['original_lane'], got['rule']), ('Real prospect', 'Junk', junk['rule']))
            self.assertEqual(got['override_by'], 'Jules Tan')
            self.assertNotEqual(got['routed_to'], 'Set aside')           # routed as a prospect now
            self.assertNotEqual(got['fit_score'], '')
        lw = json.load(open(os.path.join(home, 'out', 'run.json')))['week_lead_overrides']
        self.assertEqual(lw['total']['overridden'], 1)
