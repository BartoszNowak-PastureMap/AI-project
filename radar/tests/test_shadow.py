"""WP3: shadow-week reporting. The hours model, the week's override report, the daily update and the end-of-week
page, on synthetic records first and then as a three-day shadow week on the data room."""
import csv
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from radar.tests.helpers import ROOT, dev_home
from radar.lib import collections_rules, reports, shadow, timemodel
from radar.lib.config import Config

D = dt.date
LANES = {k: k.upper() for k in collections_rules.LANE_KEYS}
GS = os.path.join(ROOT, 'radar', 'sheets', 'collections.gs')


def wl_row(iid, rule='S1', lane='standard', days=10):
    return dict(invoice_id=iid, rule=rule, rule_lane_key=lane, rule_lane=LANES[lane], lane_key=lane,
                lane=LANES[lane], days_past_due=str(days), customer=f'Cust {iid}')


def mark(iid, verdict, day, reason='', rule='S1', lane='standard', to=''):
    return dict(invoice_id=iid, verdict=verdict, lane=to, reason=reason, who='priya@x', date=day.isoformat(),
                original_lane=LANES[lane], original_rule=rule)


def gs_list(name):
    src = open(GS, encoding='utf-8').read()
    body = re.search(r'var ' + name + r' = \[(.*?)\];', src, re.S).group(1)
    return re.findall(r"'([^']*)'", body)


class Expressions(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(timemodel.evaluate('(a+b)*vf*0.5', dict(a=3, b=1, vf=2)), 4.0)
        self.assertEqual(timemodel.evaluate('days', dict(days=5)), 5.0)
        self.assertEqual(timemodel.evaluate('', {}), 0.0)

    def test_refuses_anything_else(self):
        for bad in ('__import__("os")', 'a.b', 'f(1)', 'a ** 2', 'unknown', '1 if a else 2', '[1]', 'True'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                timemodel.evaluate(bad, dict(a=1))


class TimeModel(unittest.TestCase):
    ASSUME = [dict(step='S', type='reminder email', count_today='overdue*vf', min_today='10', count_tool='lane_standard*vf',
                   min_tool='2', count_batch='', min_batch='', count_auto='0', min_auto='0'),
              dict(step='T', type='other', count_today='days', min_today='6', count_tool='', min_tool='',
                   count_batch='', min_batch='', count_auto='', min_auto='')]
    WL = [wl_row('A'), wl_row('B'), wl_row('C', 'C1', 'card', 40)]

    def build(self, **kw):
        return timemodel.build(self.WL, collections_rules.LANE_KEYS, 100, assumptions=self.ASSUME, **kw)

    def test_totals_and_inheritance(self):
        m = self.build()
        # today: 3 overdue x 10 + 5 days x 6 = 60 min; tool: 2 standard x 2 + 30 = 34; batch inherits tool; auto 30
        self.assertAlmostEqual(m['totals']['today'], 1.0)
        self.assertAlmostEqual(m['totals']['tool'], 34 / 60)
        self.assertAlmostEqual(m['totals']['batch'], 34 / 60)
        self.assertAlmostEqual(m['totals']['auto'], 0.5)
        self.assertAlmostEqual(m['on_baseline']['tool'], 16 * 34 / 60)
        self.assertEqual(m['measured_share']['today'], 0)
        self.assertFalse(m['volume']['measured'])

    def test_volume_count_scales_only_volume_driven_rows(self):
        m = self.build(invoice_count=200)                # vf = 2
        self.assertTrue(m['volume']['measured'])
        self.assertAlmostEqual(m['totals']['today'], (60 + 30) / 60)

    def test_measured_minutes_replace_assumed(self):
        log = [dict(type='reminder email', minutes='20'), dict(type='reminder email', minutes='10')]   # mean 15
        m = self.build(time_log=log)
        row = m['rows'][0]
        self.assertEqual(row['cells']['today']['basis'], 'measured')
        self.assertEqual(row['cells']['tool']['basis'], 'scaled from measured')
        self.assertAlmostEqual(row['cells']['today']['minutes'], 15)
        self.assertAlmostEqual(row['cells']['tool']['minutes'], 3)          # 2 x 15/10
        self.assertAlmostEqual(m['totals']['today'], (45 + 30) / 60)
        self.assertAlmostEqual(m['measured_share']['today'], 45 / 75)

    def test_bad_expression_is_reported_not_raised(self):
        bad = [dict(self.ASSUME[0], count_today='open(1)')]
        m = timemodel.build(self.WL, collections_rules.LANE_KEYS, 100, assumptions=bad)
        self.assertTrue(m['problems'])

    def test_shipped_assumptions_match_the_sheet(self):
        """Every type is one of the Sheet's Time-log types and every step one of its Monday steps."""
        rows = timemodel.read_assumptions()
        self.assertTrue(set(r['type'] for r in rows) <= set(gs_list('TIME_TYPES')))
        self.assertTrue(set(r['step'] for r in rows) <= set(gs_list('BASELINE_STEPS')))
        self.assertEqual(list(shadow.STEP_TYPES), gs_list('BASELINE_STEPS'))
        self.assertEqual(sorted(shadow.TYPE_STEP), sorted(gs_list('TIME_TYPES')))
        self.assertTrue(all(r['basis'] == 'assumed' for r in rows))

    def test_shipped_model_runs_clean_on_the_data_room(self):
        run = json.load(open(os.path.join(dev_home(), 'out', 'run.json'), encoding='utf-8'))
        m = run['time_model']
        self.assertEqual(m['problems'], [])
        self.assertEqual(m['measured_share']['today'], 0)
        self.assertTrue(m['totals']['today'] > m['totals']['tool'] >= m['totals']['batch'] >= m['totals']['auto'] > 0)
        self.assertAlmostEqual(m['on_baseline']['today'], 16)
        vols = [s['per_month'] for s in run['time_sensitivity']]
        self.assertIn(450, vols)


class WeekOverrides(unittest.TestCase):
    MON, TUE, WED = D(2026, 11, 2), D(2026, 11, 3), D(2026, 11, 4)

    def snaps(self):
        day1 = [wl_row('A'), wl_row('B'), wl_row('C', 'K2', 'check'), wl_row('D', 'K2', 'check')]
        day2 = [wl_row('A'), wl_row('B', 'K2', 'check'), wl_row('C', 'K2', 'check'), wl_row('E')]
        return {self.MON: day1, self.TUE: day2}

    def test_counts_rate_and_coverage(self):
        log = [mark('A', 'agree', self.MON),
               mark('A', 'disagree', self.TUE, 'paid by cheque'),      # latest mark per invoice wins
               mark('C', 'agree', self.MON, rule='K2', lane='check'),
               mark('D', 'disagree', self.TUE, 'customer says fixed', rule='K2', lane='check', to='STANDARD'),
               mark('E', 'disagree', self.TUE),                          # no reason: not counted
               mark('B', 'disagree', D(2026, 10, 30), 'last week'),       # before the week: not counted
               dict(invoice_id='Z', verdict='maybe', who='p', date='2026-11-03')]
        w = shadow.week_overrides(self.snaps(), log, LANES, self.MON, self.TUE, 0.15)
        rows = {(r['rule'], r['lane_key']): r for r in w['rows']}
        s1 = rows[('S1', 'standard')]
        self.assertEqual((s1['shown'], s1['reviewed'], s1['disagreed']), (3, 1, 1))     # A, B (Mon), E
        self.assertAlmostEqual(s1['coverage'], 1 / 3)
        self.assertEqual(s1['rate'], 1.0)
        self.assertTrue(s1['rewrite'])
        k2 = rows[('K2', 'check')]
        self.assertEqual((k2['shown'], k2['reviewed'], k2['disagreed']), (3, 2, 1))     # C, D, B (Tue)
        self.assertEqual(w['skipped'], 2)
        self.assertEqual([d['invoice_id'] for d in w['disagreements']], ['A', 'D'])
        self.assertEqual(w['disagreements'][1]['to_lane'], 'STANDARD')
        self.assertEqual(w['total']['reviewed'], 3)
        self.assertEqual(w['rewrite_rules'], ['K2', 'S1'])                                # 50% and 100%

    def test_counted_against_the_rule_when_marked(self):
        """B was S1 on Monday and K2 on Tuesday; a Monday mark counts against S1."""
        log = [mark('B', 'disagree', self.MON, 'wrong', rule='S1', lane='standard')]
        w = shadow.week_overrides(self.snaps(), log, LANES, self.MON, self.TUE)
        s1 = next(r for r in w['rows'] if r['rule'] == 'S1')
        self.assertEqual(s1['disagreed'], 1)

    def test_threshold_is_strictly_above(self):
        snaps = {self.MON: [wl_row(str(i)) for i in range(20)]}
        log = [mark(str(i), 'disagree' if i < 3 else 'agree', self.MON, 'x') for i in range(20)]   # 3/20 = 15%
        w = shadow.week_overrides(snaps, log, LANES, self.MON, self.MON, 0.15)
        self.assertFalse(w['rows'][0]['rewrite'])
        log[3] = mark('3', 'disagree', self.MON, 'x')                                             # 4/20 = 20%
        self.assertTrue(shadow.week_overrides(snaps, log, LANES, self.MON, self.MON, 0.15)['rows'][0]['rewrite'])

    def test_lane_roll_up(self):
        log = [mark('C', 'agree', self.MON, rule='K2', lane='check')]
        w = shadow.week_overrides(self.snaps(), log, LANES, self.MON, self.TUE)
        check = next(l for l in w['lanes'] if l['lane_key'] == 'check')
        self.assertEqual((check['shown'], check['reviewed'], check['rate']), (3, 1, 0.0))

    def test_week_start(self):
        self.assertEqual(shadow.week_start(self.WED), (self.MON, 1))
        self.assertEqual(shadow.week_start(D(2026, 11, 12), '2026-11-02'), (D(2026, 11, 9), 2))
        self.assertEqual(shadow.week_start(self.WED, '2027-01-01'), (self.MON, 1))    # a future start is ignored
        self.assertEqual(shadow.week_start(self.WED, 'not a date'), (self.MON, 1))

    def test_new_marks_window(self):
        log = [mark('A', 'agree', self.MON), mark('B', 'disagree', self.TUE, 'x'), mark('C', 'agree', self.WED)]
        got = [m['invoice_id'] for m in shadow.new_marks(log, self.TUE, self.WED)]
        self.assertEqual(got, ['B'])        # from the previous run's date up to, not including, today's
        nxt = [m['invoice_id'] for m in shadow.new_marks(log, self.WED, self.WED + dt.timedelta(days=1))]
        self.assertEqual(nxt, ['C'])        # so no mark is reported twice


class DailyUpdate(unittest.TestCase):
    def test_leads_with_her_disagreements_and_reasons(self):
        wl = [wl_row('A'), wl_row('B', 'K2', 'check')]
        snaps = {D(2026, 11, 3): wl}
        log = [mark('A', 'disagree', D(2026, 11, 3), 'paid by cheque on Friday', to='LIKELY PAID'),
               mark('B', 'agree', D(2026, 11, 3), rule='K2', lane='check')]
        week = shadow.week_overrides(snaps, log, LANES, D(2026, 11, 2), D(2026, 11, 3))
        marks = shadow.new_marks(log, D(2026, 11, 3), D(2026, 11, 4))
        du = reports.daily_update(wl, week, [dict(invoice_id='X', problem='a disagreement needs a reason')],
                                  ['Collections override for X not applied: ...', 'Exports late'], (), marks, LANES)
        self.assertIn('A (Cust A): rule S1 put it in STANDARD; she moved it to LIKELY PAID', du['wrong'][0])
        self.assertIn('"paid by cheque on Friday"', du['wrong'][0])
        self.assertTrue(any('over the 15% line' in x for x in du['wrong']))
        self.assertTrue(any('X not applied' in x for x in du['wrong']))
        self.assertTrue(any('1 agreed, 1 disagreed' in x for x in du['right']))
        self.assertEqual(du['blockers'], ['Exports late'])
        text = shadow.update_as_text(du, '2026-11-03')
        self.assertLess(text.index('got wrong'), text.index('went right'))
        self.assertLess(text.index('went right'), text.index('Blockers'))

    def test_quiet_day(self):
        week = shadow.week_overrides({D(2026, 11, 3): [wl_row('A')]}, [], LANES, D(2026, 11, 2), D(2026, 11, 3))
        du = reports.daily_update([wl_row('A')], week, [], [], (), [], LANES)
        self.assertEqual(du['wrong'], ['No disagreements recorded since the last update.'])
        self.assertEqual(du['blockers'], ['None.'])


class Hours(unittest.TestCase):
    def test_measured_hours_and_projection(self):
        log = [dict(date='2026-11-02', type='reminder email', minutes='60', disputed='yes'),
               dict(date='2026-11-03', type='phone call', minutes='90'),
               dict(date='2026-11-03', type='something new', minutes='30'),
               dict(date='2026-10-30', type='phone call', minutes='600'),          # last week
               dict(date='2026-11-03', type='phone call', minutes='abc')]
        h = shadow.measured_hours(log, D(2026, 11, 2), D(2026, 11, 3))
        self.assertEqual(h['entries'], 3)
        self.assertAlmostEqual(h['hours'], 3.0)
        self.assertTrue(h['projected'])
        self.assertAlmostEqual(h['full_week'], 7.5)                 # 1.5 h a day x 5
        self.assertAlmostEqual(h['against_baseline'], 7.5 / 16)
        steps = {s['step']: s['hours'] for s in h['by_step']}
        self.assertAlmostEqual(steps['Write reminder emails'], 1.0)
        self.assertAlmostEqual(steps['Other'], 0.5)
        self.assertEqual(h['unknown_types'], ['something new'])
        self.assertAlmostEqual(h['flagged_hours']['disputed'], 1.0)

    def test_baseline(self):
        b = shadow.monday_baseline([dict(step='Write reminder emails', hours='6', saved_by='p', saved_on='2026-11-02'),
                                    dict(step='Other', hours='10', saved_by='p', saved_on='2026-11-02')])
        self.assertEqual((b['total'], b['saved']), (16, True))
        self.assertFalse(shadow.monday_baseline([])['saved'])


class EndOfWeek(unittest.TestCase):
    def page(self, log, week_no=1, time_log=()):
        wl = [wl_row(str(i)) for i in range(10)] + [wl_row('c', 'C1', 'card', 40)]
        week = shadow.week_overrides({D(2026, 11, 2): wl}, log, LANES, D(2026, 11, 2), D(2026, 11, 6))
        model = timemodel.build(wl, collections_rules.LANE_KEYS, 100, time_log=time_log)
        hours = shadow.measured_hours(time_log, D(2026, 11, 2), D(2026, 11, 6))
        return shadow.end_of_week(week, hours, shadow.monday_baseline([]), reports.check_summary([]), model, week_no)

    def test_gates(self):
        agree = [mark(str(i), 'agree', D(2026, 11, 3)) for i in range(10)]
        e = self.page(agree)
        batch, auto = e['decisions']
        self.assertTrue(batch['met'])
        self.assertFalse(auto['met'])                                # week 1 of 4: never met yet
        self.assertIn('Week 1 of 4', auto['evidence'])
        self.assertTrue(self.page(agree, week_no=4)['decisions'][1]['met'])
        one_off = [mark('0', 'disagree', D(2026, 11, 3), 'x')] + agree[1:]   # 10% Standard: batch ok, auto not
        e = self.page(one_off, week_no=4)
        self.assertTrue(e['decisions'][0]['met'])
        self.assertFalse(e['decisions'][1]['met'])

    def test_missing_items_are_listed(self):
        e = self.page([])
        self.assertEqual(len(e['missing']), 5)
        self.assertIsNone(e['decisions'][0]['met'])
        text = shadow.eow_as_text(e)
        for heading in ('1. Measured hours against the 16', '2. Override rate by lane', '3. How the Check cases closed',
                        'Batch approval (stage 1)', 'Auto-send (stage 2)'):
            self.assertIn(heading, text)
        self.assertLess(text.index('1. Measured'), text.index('2. Override'))


class ConfigKeys(unittest.TestCase):
    def cfg(self, rows):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'config.csv')
        with open(p, 'w', newline='') as f:
            w = csv.writer(f)
            w.writerow(['key', 'value', 'description'])
            w.writerows(rows)
        return Config(p)

    def test_optional_settings(self):
        c = self.cfg([('monthly_invoice_count', '', ''), ('shadow_week_start', '', '')])
        self.assertEqual(c.notes, [])
        c = self.cfg([('monthly_invoice_count', '310', ''), ('shadow_week_start', '2026-11-02', '')])
        self.assertEqual((c['monthly_invoice_count'], c['shadow_week_start']), ('310', '2026-11-02'))
        c = self.cfg([('monthly_invoice_count', 'about 300', ''), ('shadow_week_start', '2/11/2026', '')])
        self.assertEqual((c['monthly_invoice_count'], c['shadow_week_start']), ('', ''))
        self.assertEqual(len([n for n in c.notes if 'used' in n]), 2)


class ShadowWeekOnTheDataRoom(unittest.TestCase):
    """Three runs of a shadow week: snapshots for Thursday and Friday exist; Saturday's run (the data room's
    31 October) reads her Sheet exports and publishes every WP3 report."""

    @classmethod
    def setUpClass(cls):
        from radar import run_daily
        cls.home = home = tempfile.mkdtemp(prefix='radar_shadow_')
        for sub in ('out', 'in'):
            shutil.copytree(os.path.join(dev_home(), sub), os.path.join(home, sub))
        os.makedirs(os.path.join(home, 'from_app'))
        fs = os.path.join(home, 'from_sheet')
        os.makedirs(fs)
        wl = list(csv.DictReader(open(os.path.join(home, 'out', 'worklist_2026-10-31.csv'), encoding='utf-8')))
        for day in ('2026-10-29', '2026-10-30'):
            shutil.copy(os.path.join(home, 'out', 'worklist_2026-10-31.csv'), os.path.join(home, 'out', f'worklist_{day}.csv'))
        std = [r for r in wl if r['rule_lane_key'] == 'standard']
        chk = [r for r in wl if r['rule_lane_key'] == 'check']
        cls.disagree = std[0]
        marks = [dict(invoice_id=std[0]['invoice_id'], verdict='disagree', lane='HOLD', reason='AM says they disputed by phone',
                      who='priya@x', date='2026-10-30', original_lane=std[0]['rule_lane'], original_rule=std[0]['rule'])]
        marks += [dict(invoice_id=r['invoice_id'], verdict='agree', lane='', reason='', who='priya@x', date='2026-10-29',
                       original_lane=r['rule_lane'], original_rule=r['rule']) for r in std[1:5] + chk[:3]]
        cls.write(fs, 'overrides.csv', marks)
        touches = ([('2026-10-29', 'reminder email', '9')] * 5 + [('2026-10-29', 'Check case', '12')]
                   + [('2026-10-30', 'phone call', '20')] * 4 + [('2026-10-30', 'dispute or hold', '6')] * 2
                   + [('2026-10-31', 'worklist review', '15'), ('2026-10-31', 'other', '20')])
        cls.logged_minutes = sum(int(m) for _, _, m in touches)
        cls.write(fs, 'time_log.csv', [dict(date=d, type=t, minutes=m, invoice_id='', top50='', disputed='', card='')
                                       for d, t, m in touches])
        cls.write(fs, 'check_log.csv', [
            dict(invoice_id=chk[0]['invoice_id'], rule='K2', minutes='1', outcome='no issue - chased', note=''),
            dict(invoice_id=chk[1]['invoice_id'], rule='K2', minutes='25', outcome='credit or reissue needed', note='')])
        cls.write(fs, 'monday_baseline.csv', [
            dict(step=s, hours=h, saved_by='priya@x', saved_on='2026-10-26') for s, h in zip(
                shadow.STEP_TYPES, ('1', '2', '4', '4', '1', '1', '1', '2'))])
        cfg = [dict(key='monthly_invoice_count', value='300', description=''),
               dict(key='shadow_week_start', value='2026-10-26', description='')]
        cls.write(fs, 'config.csv', cfg)
        # A real Sheet export also carries the top-50 list.
        shutil.copy(os.path.join(ROOT, 'radar', 'top50.csv'), os.path.join(fs, 'top50.csv'))
        assert run_daily.main(['--dev', '--home', home, '--runner', 'Test']) == 0
        cls.runj = json.load(open(os.path.join(home, 'out', 'run.json'), encoding='utf-8'))

    @staticmethod
    def write(folder, name, rows):
        with open(os.path.join(folder, name), 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    def test_week_overrides(self):
        w = self.runj['week_overrides']
        self.assertEqual(w['start'], '2026-10-26')
        self.assertEqual(w['days'], ['2026-10-29', '2026-10-30', '2026-10-31'])
        self.assertEqual(w['total']['shown'], 54)                    # each invoice once over the three runs
        self.assertEqual((w['total']['reviewed'], w['total']['disagreed']), (8, 1))
        s1 = next(r for r in w['rows'] if r['rule'] == self.disagree['rule'] and r['lane_key'] == 'standard')
        self.assertEqual((s1['reviewed'], s1['disagreed']), (5, 1))
        self.assertTrue(s1['rewrite'])                                 # 20% > 15%

    def test_daily_update_since_previous_run(self):
        self.assertEqual(self.runj['previous_run'], '2026-10-30')
        du = self.runj['daily_update']
        self.assertIn(self.disagree['invoice_id'], du['wrong'][0])
        self.assertIn('AM says they disputed by phone', du['wrong'][0])
        text = open(os.path.join(self.home, 'out', 'daily_update.txt'), encoding='utf-8').read()
        self.assertTrue(text.index('AM says they disputed by phone') < text.index('What went right'))

    def test_end_of_week_page(self):
        e = self.runj['shadow_week']
        self.assertAlmostEqual(e['hours']['hours'], self.logged_minutes / 60)
        # Projections from her measured week: each step's hours times the model's saving for that step.
        m = self.runj['time_model']
        full = self.logged_minutes / 60 / 3 * 5
        self.assertAlmostEqual(e['on_measured']['today'], full)
        phone = next(s for s in m['by_step'] if s['step'] == 'Phone the largest overdue accounts')
        self.assertLess(e['on_measured']['auto'], full)
        self.assertAlmostEqual(e['decisions'][1]['on_measured'], e['on_measured']['auto'])
        self.assertGreater(phone['today'], phone['auto'])
        self.assertEqual(len(e['hours']['days']), 3)
        self.assertTrue(e['baseline']['saved'])
        self.assertEqual(e['baseline']['total'], 16)
        self.assertEqual(e['check']['quick_no_issue'], 1)
        self.assertTrue(self.runj['time_model']['volume']['measured'])
        self.assertEqual(self.runj['time_model']['volume']['per_month'], 300)
        self.assertGreater(self.runj['time_model']['measured_share']['today'], 0)
        self.assertEqual(e['missing'], [])
        self.assertFalse(e['decisions'][0]['met'])                    # Standard lane 20%: over the line

    def test_scripts(self):
        for script, expect in (('override_report.py', 'REWRITE'), ('time_model.py', '300 invoices a month'),
                               ('daily_update.py', 'AM says they disputed by phone'),
                               ('shadow_week_report.py', '1. Measured hours against the 16')):
            with self.subTest(script=script):
                r = subprocess.run([sys.executable, os.path.join(ROOT, 'radar', script), '--home', self.home],
                                   capture_output=True, text=True, timeout=120)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn(expect, r.stdout)

    def test_scripts_without_a_run(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'radar', 'override_report.py'), '--home',
                            tempfile.mkdtemp()], capture_output=True, text=True, timeout=60)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('No run found', r.stdout + r.stderr)

    def test_web_pages(self):
        try:
            from radar.tests.test_web import make_app
            import flask  # noqa: F401
        except ImportError:
            self.skipTest('Flask not installed')
        c = make_app(home=self.home).test_client()
        html = c.get('/reports/week').get_data(as_text=True)
        self.assertIn('Measured hours against the 16', html)
        self.assertIn('%.1f h' % (self.logged_minutes / 60), html)    # logged this week
        self.assertIn('on her measured week', html)
        self.assertIn('Auto-send (stage 2)', html)
        self.assertNotIn('Still missing', html)
        html = c.get('/reports').get_data(as_text=True)
        self.assertIn('AM says they disputed by phone', html)
        self.assertIn('Hours a week by step', html)
        self.assertIn('300 invoices a month, measured', html)
        self.assertIn('Plain text to copy', html)
