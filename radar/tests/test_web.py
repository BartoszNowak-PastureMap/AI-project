"""Web app tests (Flask test client). Skipped when Flask is not installed: the engine never needs it."""
import csv
import datetime as dt
import json
import os
import re
import shutil
import tempfile
import unittest

from radar.tests.helpers import dev_home

try:
    import flask  # noqa: F401
    HAVE_FLASK = True
except ImportError:
    HAVE_FLASK = False


def make_app(runner=False, today=None, name='Nadia Upton', role='Account Manager', home=None):
    from radar.web import profile as prof
    from radar.web.app import create_app
    pp = os.path.join(tempfile.mkdtemp(), 'profile.json')
    prof.save(pp, name, role)
    home = home or dev_home()
    app = create_app(home, runner=runner, profile_path=pp, today=today or (lambda: dt.date(2026, 10, 31)))
    app.config['TESTING'] = True
    return app


def token(client, url='/'):
    html = client.get(url).get_data(as_text=True)
    return re.search(r'name="_csrf" value="([^"]+)"', html).group(1)


@unittest.skipUnless(HAVE_FLASK, 'Flask not installed')
class Pages(unittest.TestCase):
    def setUp(self):
        self.c = make_app().test_client()
        self.run = json.load(open(os.path.join(dev_home(), 'out', 'run.json')))

    def test_every_page_renders(self):
        for url in ('/', '/collections', '/collections?am=Nadia+Upton', '/renewals', '/renewals?expansion=1',
                    '/leads', '/leads?lane=Junk', '/fixes', '/fixes?type=stale_contact', '/fixes.csv', '/reports', '/reports/week',
                    '/customer/C1264', '/search?q=consulting'):
            r = self.c.get(url)
            self.assertEqual(r.status_code, 200, url)

    def test_pages_show_the_run_figures(self):
        self.assertIn('54 overdue invoices worth $633,245', self.c.get('/collections').get_data(as_text=True))
        ren = self.c.get('/renewals').get_data(as_text=True)
        self.assertRegex(ren, r'Under half their seats</div>\s*<div class="value">30</div>')
        self.assertIn('$765,720 ARR at stake', ren)
        self.assertRegex(ren, r'Expansion: every seat in use <span class="n">19</span>')
        self.assertIn('true of <b>', ren)   # the churn back-test sentence is filled from the run

    def test_search_resolves_payer_alias(self):
        # HUME is a payer alias of C1210, but other customers' names contain it too: list them, alias match first.
        html = self.c.get('/search?q=HUME').get_data(as_text=True)
        ids = re.findall(r'/customer/(C\d+)', html)
        self.assertEqual(ids[0], 'C1210')
        self.assertGreater(len(set(ids)), 1)

    def test_search_with_one_match_goes_straight_to_the_customer(self):
        r = self.c.get('/search?q=C1210')
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers['Location'].endswith('/customer/C1210'))

    def test_stale_run_shows_red_banner(self):
        c = make_app(today=lambda: dt.date(2026, 12, 2)).test_client()
        html = c.get('/').get_data(as_text=True)
        self.assertIn('data-fresh="stale"', html)
        self.assertIn('callout bad banner-callout', html)
        self.assertIn('not today', html)
        fresh = self.c.get('/').get_data(as_text=True)
        self.assertIn('data-fresh="fresh"', fresh)
        self.assertNotIn('banner-callout', fresh)

    def test_no_unsanitised_ticket_text(self):
        html = self.c.get('/customer/C1264').get_data(as_text=True)
        self.assertNotIn('@westbrookengineeringgr.example', html)   # requester emails never reach the app
        self.assertIn('[cites: INV-25730]', html)

    def test_collections_has_no_override_form(self):
        html = self.c.get('/collections').get_data(as_text=True)
        self.assertNotIn('<form method="post"', html)
        self.assertNotIn('method="post"', html)


@unittest.skipUnless(HAVE_FLASK, 'Flask not installed')
class Writes(unittest.TestCase):
    def setUp(self):
        # A private copy of the run so writes do not leak into other tests.
        self.home = tempfile.mkdtemp()
        shutil.copytree(os.path.join(dev_home(), 'out'), os.path.join(self.home, 'out'))
        self.app = make_app(home=self.home, name='Jules Tan', role='SDR')
        self.c = self.app.test_client()

    def test_only_expected_post_routes(self):
        posts = {r.endpoint for r in self.app.url_map.iter_rules() if 'POST' in r.methods}
        self.assertEqual(posts, {'lead_override', 'fix_decide', 'run_today', 'profile'})
        self.assertFalse(any('collection' in e for e in posts))

    def test_run_button_needs_runner_mode(self):
        self.assertNotIn('Run today', self.c.get('/').get_data(as_text=True))
        self.assertEqual(self.c.post('/run', data={'_csrf': token(self.c, '/leads')}).status_code, 404)
        runner = make_app(runner=True, home=self.home).test_client()
        self.assertIn('Run today', runner.get('/').get_data(as_text=True))

    def test_lead_override_requires_reason_and_writes_one_file_per_person(self):
        lead = next(csv.DictReader(open(os.path.join(self.home, 'out', 'leads.csv'))))['lead_id']
        t = token(self.c, '/leads')
        self.c.post(f'/leads/{lead}/override', data={'_csrf': t, 'lane': 'Junk', 'reason': ''})
        self.assertFalse(os.path.exists(os.path.join(self.home, 'from_app')))
        self.c.post(f'/leads/{lead}/override', data={'_csrf': t, 'lane': 'Junk', 'reason': 'Known vendor'})
        files = os.listdir(os.path.join(self.home, 'from_app'))
        self.assertEqual(files, ['lead_overrides_jules_tan.csv'])
        row = next(csv.DictReader(open(os.path.join(self.home, 'from_app', files[0]))))
        self.assertEqual((row['lead_id'], row['who'], row['role'], row['reason']), (lead, 'Jules Tan', 'SDR', 'Known vendor'))
        written = [os.path.join(dp, f) for dp, _, fs in os.walk(self.home) for f in fs]
        self.assertTrue(all('/out/' in p or '/from_app/' in p for p in written))

    def test_fix_rejection_requires_reason(self):
        fix = next(r for r in csv.DictReader(open(os.path.join(self.home, 'out', 'fixes.csv')))
                   if r['fix_type'] == 'stale_contact')['fix_id']
        t = token(self.c, '/fixes')
        self.c.post('/fixes/decide', data={'_csrf': t, 'fix_id': fix, 'action': 'reject', 'reason': ''})
        self.assertFalse(os.path.exists(os.path.join(self.home, 'from_app')))
        self.c.post('/fixes/decide', data={'_csrf': t, 'fix_id': fix, 'action': 'reject', 'reason': 'Still works there'})
        self.assertTrue(os.path.exists(os.path.join(self.home, 'from_app', 'fix_confirmations_jules_tan.csv')))

    def test_post_without_token_refused(self):
        self.assertEqual(self.c.post('/fixes/decide', data={'fix_id': 'x', 'action': 'confirm'}).status_code, 400)


@unittest.skipUnless(HAVE_FLASK, 'Flask not installed')
class LocalOnly(unittest.TestCase):
    def test_binds_to_localhost(self):
        from radar.web import __main__ as m
        self.assertEqual(m.HOST, '127.0.0.1')
        src = open(m.__file__, encoding='utf-8').read()
        self.assertNotIn("add_argument('--host'", src)


class AliasSafety(unittest.TestCase):
    def test_single_confirmation_not_used_for_receipts(self):
        from radar.lib.identity import Identity
        from radar.lib.load import Data
        from radar.tests.helpers import DATA_ROOM
        data = Data(DATA_ROOM, os.path.join(dev_home(), 'in', 'tickets_sanitised.csv'))
        once = Identity(data, [dict(name='ZZ Unknown Payer Ltd', customer_id='C1264', confirmations=1)])
        self.assertEqual(once.resolve_payer('ZZ Unknown Payer Ltd'), (None, None))
        self.assertEqual(once.resolve_name('ZZ Unknown Payer Ltd')[0], 'C1264')
        twice = Identity(data, [dict(name='ZZ Unknown Payer Ltd', customer_id='C1264', confirmations=2)])
        self.assertEqual(twice.resolve_payer('ZZ Unknown Payer Ltd')[0], 'C1264')


if __name__ == '__main__':
    unittest.main()
