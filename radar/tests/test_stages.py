"""WP9, built switched off: the send allowlist, the stage gates and the batch drafts. Nothing here sends; the send
connection is an external integration built last, and it must go through stages.may_send()."""
import csv
import datetime as dt
import os
import shutil
import tempfile
import unittest

from radar.tests.helpers import ROOT
from radar.lib import stages, templates
from radar.lib.config import Config

TEMPLATES = os.path.join(ROOT, 'radar', 'config', 'templates')


def approved_folder(names=None, never=()):
    """A copy of the templates with the named ones (default: all but never_render) approved."""
    d = tempfile.mkdtemp(prefix='radar_tpl_')
    for fn in os.listdir(TEMPLATES):
        text = open(os.path.join(TEMPLATES, fn), encoding='utf-8').read()
        name = fn[:-3]
        if (names is None or name in names) and 'never_render: true' not in text:
            text = (text.replace('status: draft', 'status: approved').replace('status: not written', 'status: approved')
                    .replace('approved_by:\n', 'approved_by: VP Finance\n').replace('approved_on:\n', 'approved_on: 2026-11-20\n'))
            if not text.split('---', 2)[2].strip():
                text += 'Subject: test\n\nHello {{first_name}}, invoice {{invoice_number}}.\n'
        open(os.path.join(d, fn), 'w', encoding='utf-8').write(text)
    return d


def cfg(**kw):
    c = Config()
    for k, v in kw.items():
        c[k] = v
    return c


DECIDED1 = dict(collections_stage='1', stage1_decided_by='COO', stage1_decided_on='2026-11-20')
DECIDED2 = dict(DECIDED1, collections_stage='2', stage2_decided_by='COO', stage2_decided_on='2026-12-18',
                account_managers_told_on='2026-12-15')
GOOD_WEEKS = [dict(week_start=f'2026-11-{d:02d}', reviewed=20, disagreed=0, rate=0.0) for d in (2, 9, 16, 23)]


class Allowlist(unittest.TestCase):
    def test_never_send_lanes_are_not_on_it(self):
        for lane in ('top50', 'hold', 'flag', 'check', 'vp'):
            self.assertIn(lane, stages.NEVER_SEND_LANES)
            for _, t in stages.SEND_ALLOWLIST:
                self.assertFalse(stages.may_send(lane, t, 2, approved_folder())[0], (lane, t))

    def test_allowlisted_templates_exist_and_none_is_never_render(self):
        for _, t in stages.SEND_ALLOWLIST:
            meta, _ = templates.load(t)
            self.assertNotEqual(meta.get('never_render'), 'true', t)
        self.assertNotIn('reminder_45_day_final_notice', {t for _, t in stages.SEND_ALLOWLIST})
        self.assertNotIn('reminder_21_day', {t for _, t in stages.SEND_ALLOWLIST})   # a call is planned at 21 days

    def test_45_day_notice_never_sends(self):
        folder = approved_folder()
        for lane in ('standard', 'card', 'vp'):
            self.assertFalse(stages.may_send(lane, 'reminder_45_day_final_notice', 2, folder)[0])

    def test_needs_stage_2_and_an_approved_template(self):
        self.assertEqual(stages.may_send('standard', 'reminder_7_day', 2)[0], False)          # drafts today
        folder = approved_folder()
        self.assertEqual(stages.may_send('standard', 'reminder_7_day', 1, folder)[0], False)
        self.assertEqual(stages.may_send('standard', 'reminder_7_day', 2, folder), (True, 'allowed'))
        self.assertEqual(stages.may_send('card', 'card_day8_note', 2, folder), (True, 'allowed'))
        self.assertEqual(stages.may_send('standard', 'card_day8_note', 2, folder)[0], False)   # wrong pair

    def test_nothing_in_radar_sends(self):
        for dirpath, _, files in os.walk(os.path.join(ROOT, 'radar')):
            if 'tests' in dirpath:
                continue
            for fn in files:
                if fn.endswith('.py'):
                    text = open(os.path.join(dirpath, fn), encoding='utf-8').read()
                    for word in ('smtplib', 'GmailApp', 'sendEmail', 'MailApp'):
                        self.assertNotIn(word, text, f'{fn} mentions {word}')
        gs = open(os.path.join(ROOT, 'radar', 'sheets', 'collections.gs'), encoding='utf-8').read()
        for word in ('GmailApp', 'MailApp', 'sendEmail', 'createDraft'):
            self.assertNotIn(word, gs)


class StageGates(unittest.TestCase):
    def test_default_is_shadow(self):
        s = stages.stage_status(Config(), [], None)
        self.assertEqual((s['requested'], s['effective'], s['warnings']), (0, 0, []))

    def test_stage_1_needs_the_decision_and_approved_templates(self):
        s = stages.stage_status(cfg(collections_stage='1'), [], None)
        self.assertEqual(s['effective'], 0)
        self.assertIn('COO decision recorded', s['warnings'][0])
        self.assertIn('Batch templates approved', s['warnings'][0])
        s = stages.stage_status(cfg(**DECIDED1), [], 0.0, approved_folder(stages.BATCH_TEMPLATES))
        self.assertEqual((s['effective'], s['warnings']), (1, []))

    def test_stage_1_held_while_standard_overrides_are_high(self):
        s = stages.stage_status(cfg(**DECIDED1), [], 0.2, approved_folder())
        self.assertEqual(s['effective'], 0)
        self.assertIn('Overrides stay low', s['warnings'][0])

    def test_stage_2_is_a_separate_decision_with_four_good_weeks(self):
        folder = approved_folder()
        self.assertEqual(stages.stage_status(cfg(**DECIDED2), GOOD_WEEKS, 0.0, folder)['effective'], 2)
        no_decision = dict(DECIDED2, stage2_decided_by='')
        self.assertEqual(stages.stage_status(cfg(**no_decision), GOOD_WEEKS, 0.0, folder)['effective'], 1)
        self.assertEqual(stages.stage_status(cfg(**DECIDED2), GOOD_WEEKS[1:], 0.0, folder)['effective'], 1)
        bad_week = GOOD_WEEKS[:3] + [dict(GOOD_WEEKS[3], disagreed=1, rate=0.05)]                # 5% is not under 5%
        self.assertEqual(stages.stage_status(cfg(**DECIDED2), bad_week, 0.0, folder)['effective'], 1)
        empty_week = GOOD_WEEKS[:3] + [dict(GOOD_WEEKS[3], reviewed=0, rate=None)]
        self.assertEqual(stages.stage_status(cfg(**DECIDED2), empty_week, 0.0, folder)['effective'], 1)
        self.assertEqual(stages.stage_status(cfg(**dict(DECIDED2, collections_complaints='1')), GOOD_WEEKS, 0.0,
                                             folder)['effective'], 1)
        self.assertEqual(stages.stage_status(cfg(**dict(DECIDED2, account_managers_told_on='')), GOOD_WEEKS, 0.0,
                                             folder)['effective'], 1)

    def test_stage_2_cannot_skip_stage_1(self):
        only2 = dict(DECIDED2, stage1_decided_by='', stage1_decided_on='')
        self.assertEqual(stages.stage_status(cfg(**only2), GOOD_WEEKS, 0.0, approved_folder())['effective'], 0)

    def test_config_values_are_checked(self):
        for bad in ('3', '-1', 'one', '1.5'):
            with self.subTest(bad=bad):
                d = tempfile.mkdtemp()
                p = os.path.join(d, 'config.csv')
                with open(p, 'w', newline='') as f:
                    csv.writer(f).writerows([['key', 'value', 'description'], ['collections_stage', bad, '']])
                c = Config(p)
                self.assertEqual(c['collections_stage'], '0')
                self.assertTrue(any('collections_stage' in n for n in c.notes))


class BatchDrafts(unittest.TestCase):
    ROWS = [dict(invoice_id='INV-1', lane_key='standard', days_past_due='9', amount='1200', customer='Hume',
                 contact='Lucia Kessler <lucia@hume.example>'),
            dict(invoice_id='INV-2', lane_key='standard', days_past_due='22', amount='50', customer='Acme', contact=''),
            dict(invoice_id='INV-3', lane_key='hold', days_past_due='22', amount='50', customer='Acme', contact='')]
    INV = {'INV-1': dict(due_date='2026-10-22'), 'INV-2': dict(due_date='2026-10-09')}

    def test_nothing_at_stage_0(self):
        self.assertEqual(stages.batch_drafts(self.ROWS, self.INV, Config(), 0), {})

    def test_blocked_until_approved(self):
        d = stages.batch_drafts(self.ROWS, self.INV, Config(), 1)
        self.assertEqual(set(d), {'INV-1', 'INV-2'})                 # Standard only
        self.assertEqual((d['INV-1']['template'], d['INV-2']['template']), ('reminder_7_day', 'reminder_21_day'))
        self.assertIn('cannot render', d['INV-1']['blocked'])
        self.assertEqual(d['INV-1']['draft'], '')

    def test_renders_when_approved(self):
        d = stages.batch_drafts(self.ROWS, self.INV, Config(), 1, approved_folder())
        self.assertIn('Dear Lucia,', d['INV-1']['draft'])
        self.assertIn('INV-1 in the amount of $1,200.00, which was due on 2026-10-22', d['INV-1']['draft'])
        self.assertIn('{{payment_link}}', d['INV-2']['draft'])        # no data: left for the person to fill
        self.assertEqual(d['INV-2']['blocked'], '')


class History(unittest.TestCase):
    def test_weekly_history(self):
        from radar.lib import shadow
        lanes = {k: k.upper() for k in ('standard', 'card', 'check')}
        row = lambda i, lane, rule: dict(invoice_id=i, rule=rule, rule_lane_key=lane, rule_lane=lane.upper())
        snaps = {dt.date(2026, 11, 2): [row('A', 'standard', 'S1'), row('B', 'check', 'K2')],
                 dt.date(2026, 11, 10): [row('A', 'standard', 'S1'), row('C', 'card', 'C1')]}
        log = [dict(invoice_id='A', verdict='agree', who='p', date='2026-11-03', original_lane='STANDARD', original_rule='S1'),
               dict(invoice_id='B', verdict='disagree', reason='x', who='p', date='2026-11-03', original_lane='CHECK',
                    original_rule='K2'),
               dict(invoice_id='C', verdict='disagree', reason='x', who='p', date='2026-11-11', original_lane='CARD',
                    original_rule='C1')]
        h = shadow.weekly_history(snaps, log, lanes, dt.date(2026, 11, 2), dt.date(2026, 11, 12))
        self.assertEqual([(w['week_start'], w['reviewed'], w['disagreed'], w['complete']) for w in h],
                         [('2026-11-02', 1, 0, True), ('2026-11-09', 1, 1, False)])   # Check is not an auto-send lane


class Approvals(unittest.TestCase):
    def test_approvals_checked_against_todays_lanes(self):
        from radar.run_daily import batch_approvals
        wl = [dict(invoice_id='INV-1', lane_key='standard'), dict(invoice_id='INV-2', lane_key='hold')]
        rows = [dict(invoice_id='INV-1', approved_by='p', approved_at='2026-11-03 09:00'),
                dict(invoice_id='INV-2', approved_by='p', approved_at='2026-11-03 09:00'),
                dict(invoice_id='INV-3', approved_by='', approved_at='')]                       # unstamped: ignored
        a = batch_approvals(rows, wl)
        self.assertEqual((a['total'], a['changed']), (2, ['INV-2']))
