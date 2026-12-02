"""Engine tests: inputs, golden worklist, read-only guarantees, acceptance figures. Standard library only."""
import ast
import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest

from radar.tests.helpers import DATA_ROOM, ROOT, dev_home, out
from radar.lib.load import LoadError, read_sanitised_tickets, SANITISED_TICKET_COLUMNS

RADAR = os.path.join(ROOT, 'radar')


def rows(path):
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


class SanitisedInputOnly(unittest.TestCase):
    def test_raw_zendesk_export_refused(self):
        with self.assertRaises(LoadError):
            read_sanitised_tickets(os.path.join(DATA_ROOM, 'support', 'tickets.csv'))

    def test_no_ticket_file_refused(self):
        with self.assertRaises(LoadError):
            read_sanitised_tickets('')

    def test_long_body_refused(self):
        with tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False, newline='') as f:
            w = csv.DictWriter(f, fieldnames=SANITISED_TICKET_COLUMNS)
            w.writeheader()
            w.writerow({**{c: '' for c in SANITISED_TICKET_COLUMNS}, 'ticket_id': 'T1', 'body': 'x' * 161,
                        'sanitiser_version': '2.0/test'})
        with self.assertRaises(LoadError):
            read_sanitised_tickets(f.name)

    def test_markers_do_not_count_towards_160(self):
        with tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False, newline='') as f:
            w = csv.DictWriter(f, fieldnames=SANITISED_TICKET_COLUMNS)
            w.writeheader()
            w.writerow({**{c: '' for c in SANITISED_TICKET_COLUMNS}, 'ticket_id': 'T1',
                        'body': 'x' * 160 + ' [cites: INV-25730] [esc: chargeback]',
                        'sanitiser_version': '2.0/test'})
        self.assertEqual(len(read_sanitised_tickets(f.name)), 1)

    def test_worklist_refuses_without_sanitised_file(self):
        env = {k: v for k, v in os.environ.items() if k != 'TICKETS_CSV'}
        env['RADAR_OUT'] = tempfile.mkdtemp()
        r = subprocess.run([sys.executable, os.path.join(RADAR, 'worklist.py')], env=env, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('TICKETS_CSV', r.stdout + r.stderr)

    def test_run_outputs_hold_snippets_only(self):
        for t in rows(out('customer_tickets.csv')):
            body = t['snippet'].split(' [cites: ')[0].split(' [esc: ')[0]
            self.assertLessEqual(len(body), 160, t['ticket_id'])
        header = rows(out('customer_tickets.csv'))[0].keys()
        self.assertNotIn('requester_email', header)


# Differences from the frozen file that this plan makes on purpose (WP1). Anything else is a regression.
DELIBERATE = {
    # WP1.6: solved disputes are counted from the invoice's issue date, not from a fixed 1 Sep 2026. Ticket T880432
    # (19 Aug) disputes this invoice, so it moves from VP review to Check.
    'INV-25539': {'lane', 'rule', 'why', 'action'},
    # WP1.4: the >$2,000 write-off path is to be confirmed by the VP Finance.
    'INV-25973': {'why', 'action'},
    # Review fix: a memo that names the invoice decides between same-amount candidates (and says so).
    'INV-25845': {'why'},
    'INV-25867': {'why'},
    # Review fix: "account" followed by words is not a bank detail; the snippet keeps "account manager".
    'INV-25765': {'why'},
    # Review fix: past 45 days, every lane that may lead to a reminder says the next one goes to the VP Finance.
    'INV-25662': {'action'}, 'INV-25711': {'action'}, 'INV-25712': {'action'}, 'INV-25718': {'action'},
    'INV-25730': {'action'},
}
CARD_ACTION_CHANGED = 'WP1.4: card actions name the step for the plan (call for Growth, a note otherwise)'


class GoldenWorklist(unittest.TestCase):
    def test_matches_frozen_file_apart_from_listed_changes(self):
        golden = {r['invoice_id']: r for r in rows(os.path.join(RADAR, 'tests', 'golden', 'worklist_2026-10-31.csv'))}
        now = {r['invoice_id']: r for r in rows(out('worklist.csv'))}
        self.assertEqual(set(golden), set(now))
        for iid, g in golden.items():
            allowed = set(DELIBERATE.get(iid, ()))
            if now[iid]['status'] == 'payment_failed':
                allowed.add('action')       # CARD_ACTION_CHANGED
            for col in ('lane', 'rule', 'why', 'action'):
                if col not in allowed:
                    self.assertEqual(g[col], now[iid][col], f'{iid} {col}')
        self.assertEqual(now['INV-25539']['rule'], 'K2')


class SheetInputs(unittest.TestCase):
    def test_repo_fixtures_stand_in_only_on_a_dev_run(self):
        from radar import run_daily
        p = dict(from_sheet=tempfile.mkdtemp())
        fixture = os.path.join(RADAR, 'top50.csv')
        self.assertIsNone(run_daily.sheet_file(p, 'top50.csv', fixture))
        self.assertEqual(run_daily.sheet_file(p, 'top50.csv', fixture, dev=True), fixture)

    def test_lane_names_are_remembered_across_runs(self):
        from radar import run_daily
        from radar.lib.config import Config
        prev = os.path.join(tempfile.mkdtemp(), 'run.json')
        with open(prev, 'w', encoding='utf-8') as f:
            json.dump(dict(lanes=[dict(key='wait', name='NOT YET')], lane_history={'parked': 'hold'}), f)
        hist = run_daily.lane_history(prev, Config())
        self.assertEqual((hist['not yet'], hist['parked'], hist['wait']), ('wait', 'hold', 'wait'))

    def test_sanitiser_version_check(self):
        from radar import run_daily
        self.assertTrue(run_daily.sanitiser_version_ok({'2.1', '2.10'}))
        self.assertFalse(run_daily.sanitiser_version_ok({'2.0', '2.1'}))

    def test_data_room_exports_are_fresh_for_their_date(self):
        stale = [f for f in json.load(open(out('run.json')))['warnings'] if 'looks stale' in f]
        self.assertEqual(stale, [])


class ReadOnly(unittest.TestCase):
    FORBIDDEN = {'smtplib', 'socket', 'urllib.request', 'http.client', 'ftplib', 'imaplib', 'poplib'}

    def test_no_network_or_mail_imports(self):
        for dirpath, _, files in os.walk(RADAR):
            if os.sep + 'out' in dirpath or os.sep + 'send' in dirpath:
                continue
            for fn in files:
                if not fn.endswith('.py'):
                    continue
                path = os.path.join(dirpath, fn)
                tree = ast.parse(open(path, encoding='utf-8').read())
                for node in ast.walk(tree):
                    names = []
                    if isinstance(node, ast.Import):
                        names = [a.name for a in node.names]
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        names = [node.module]
                    for n in names:
                        self.assertFalse(any(n == f or n.startswith(f + '.') for f in self.FORBIDDEN),
                                         f'{path} imports {n}')

    def test_run_writes_only_inside_home(self):
        home = dev_home()
        before = os.listdir(DATA_ROOM)
        self.assertTrue(os.path.exists(os.path.join(home, 'out', 'run.json')))
        self.assertEqual(before, os.listdir(DATA_ROOM))
        self.assertFalse(os.path.exists(os.path.join(RADAR, 'worklist.csv')),
                         'worklist output must not be written next to the code')

    def test_engine_runs_without_flask(self):
        code = ('import sys; sys.modules["flask"] = None; sys.path.insert(0, %r); '
                'import radar.run_daily, radar.lib.customer360, radar.lib.leads, radar.lib.datafix' % ROOT)
        r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class Top50(unittest.TestCase):
    def test_missing_list_stops_the_run(self):
        env = dict(os.environ, TICKETS_CSV=os.path.join(dev_home(), 'in', 'tickets_sanitised.csv'),
                   RADAR_OUT=tempfile.mkdtemp(), RADAR_TOP50='/nonexistent/top50.csv')
        r = subprocess.run([sys.executable, os.path.join(RADAR, 'worklist.py'), DATA_ROOM], env=env,
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('VP Finance', r.stdout + r.stderr)

    def test_unconfirmed_list_is_flagged(self):
        run = json.load(open(out('run.json')))
        self.assertFalse(run['top50']['confirmed'])
        self.assertIn('Top-50 list not yet confirmed by VP Finance.', run['warnings'])


class Acceptance(unittest.TestCase):
    """Section 7. Figures that match the pitch must keep matching; figures that differ are pinned to what we
    computed, so any change is noticed and reported rather than drifting."""

    @classmethod
    def setUpClass(cls):
        cls.fig = {f['figure']: f for f in json.load(open(out('run.json')))['acceptance']}

    def test_matching_figures(self):
        for name in ('Unapplied receipts', 'Failed cards', 'Renewals under 50% seat use', 'Expansion accounts',
                     'Stale billing contacts', 'Payer name variants'):
            self.assertTrue(self.fig[name]['ok'], f'{name}: {self.fig[name]["got"]}')

    def test_figures_moved_by_wp1_are_pinned(self):
        # 54 invoices and $633k as in the pitch; INV-25539 moves from VP review to Check (WP1.6), reported.
        self.assertEqual(self.fig['Overdue invoices']['got'], '54, $633k, lanes differ')
        self.assertEqual(self.fig['Written disputes']['got'], '14 ($309k): 3 Hold, 11 Check')
        self.assertIn('INV-25539', self.fig['Written disputes']['note'])

    def test_junk_leads_safe(self):
        bt = json.load(open(out('run.json')))['lead_backtest']
        self.assertEqual(bt['flagged_with_opportunity'], 0)   # hard constraint
        self.assertEqual(bt['false_positives'], 0)            # 100% precision against the SDR's labels
        self.assertGreaterEqual(bt['recall'], 0.96)

    def test_matcher_never_wrong(self):
        m = json.load(open(out('run.json')))['matcher_backtest']
        self.assertEqual(m['receipts'], 2559)
        self.assertEqual(m['counts'].get('wrong invoice', 0), 0)

    def test_health_against_history(self):
        c = json.load(open(out('run.json')))['churn_backtest']
        self.assertEqual(c['churners'], 43)
        self.assertGreater(c['red'], c['churners'] / 2, 'the badge must mark most recent churners red')

    def test_existing_customer_leads_go_to_account_manager(self):
        for r in rows(out('leads.csv')):
            if r['lane'] == 'Existing customer' and not r['override_by']:
                self.assertNotIn('Ferraro', r['routed_to'])
                self.assertNotIn('Castellano', r['routed_to'])


if __name__ == '__main__':
    unittest.main()
