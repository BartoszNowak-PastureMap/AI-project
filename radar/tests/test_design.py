"""WP10 design tests: offline assets, page structure, one lane-colour definition, and WCAG AA contrast."""
import os
import re
import unittest

from radar.lib.collections_rules import LANE_KEYS
from radar.tests.test_web import HAVE_FLASK, make_app

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web')
CSS_PATH = os.path.join(WEB, 'static', 'radar.css')


def read(path):
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def css():
    return read(CSS_PATH)


def token_block(text, selector):
    """The custom properties set in the first rule whose selector is exactly `selector`."""
    m = re.search(re.escape(selector) + r'\s*\{(.*?)\n\}', text, re.S)
    if not m:
        raise AssertionError(f'no rule for {selector}')
    return dict(re.findall(r'(--[\w-]+)\s*:\s*([^;]+);', m.group(1)))


def themes():
    text = css()
    light = token_block(text, ':root')
    media = re.search(r'@media \(prefers-color-scheme: dark\)\s*\{\s*:root:not\(\[data-theme="light"\]\)\s*\{(.*?)\n  \}', text, re.S)
    dark_media = dict(re.findall(r'(--[\w-]+)\s*:\s*([^;]+);', media.group(1)))
    dark_toggle = token_block(text, ':root[data-theme="dark"]')
    return light, dark_media, dark_toggle


def luminance(hex_colour):
    h = hex_colour.strip().lstrip('#')
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = out
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# (foreground, background, minimum ratio). 4.5 is AA for body text; 3 for large text and non-text marks.
PAIRS = ([(fg, bg, 4.5) for fg in ('--text', '--text-muted', '--text-subtle', '--accent-text')
          for bg in ('--bg', '--surface', '--surface-2')]
         + [('--on-accent', '--accent', 4.5), ('--bad-fg', '--surface', 4.5)]
         + [(f'--{s}-fg', f'--{s}-bg', 4.5) for s in ('ok', 'warn', 'bad', 'info', 'neutral')]
         + [(f'--lane-{k}-fg', f'--lane-{k}-bg', 4.5) for k in LANE_KEYS])


class Contrast(unittest.TestCase):
    def test_light_and_dark_meet_wcag_aa(self):
        light, dark, _ = themes()
        failures = []
        for name, theme in (('light', light), ('dark', {**light, **dark})):
            for fg, bg, minimum in PAIRS:
                ratio = contrast(theme[fg], theme[bg])
                if ratio < minimum:
                    failures.append(f'{name}: {fg} on {bg} = {ratio:.2f} (< {minimum})')
        self.assertEqual(failures, [])

    def test_dark_theme_is_defined_once(self):
        """The system-dark block and the toggle block must carry the same colours."""
        _, dark_media, dark_toggle = themes()
        self.assertEqual(dark_media, dark_toggle)


class LaneColours(unittest.TestCase):
    def test_every_lane_key_has_one_definition(self):
        text = css()
        light, dark, _ = themes()
        for k in LANE_KEYS:
            for part in ('bg', 'fg', 'dot'):
                self.assertIn(f'--lane-{k}-{part}', light, k)
            for part in ('bg', 'fg'):
                self.assertIn(f'--lane-{k}-{part}', dark, k)
            self.assertRegex(text, r'\.lane-' + k + r'\s*\{', k)
        # No lane colour is hard-coded outside the tokens.
        rules = text.split(':root[data-density')[1]
        self.assertNotRegex(rules, r'\.lane-\w+\s*\{[^}]*#[0-9a-fA-F]{3,6}')

    def test_templates_use_lane_keys_not_names(self):
        for name in os.listdir(os.path.join(WEB, 'templates')):
            src = read(os.path.join(WEB, 'templates', name))
            self.assertNotIn('lane_class', src, name)


class Offline(unittest.TestCase):
    def test_no_external_urls(self):
        found = []
        for folder in ('templates', 'static'):
            for dp, _, files in os.walk(os.path.join(WEB, folder)):
                for f in files:
                    src = read(os.path.join(dp, f))
                    for m in re.finditer(r'(https?:)?//[\w.-]+\.\w{2,}/|@import|url\(\s*["\']?(https?:|//)', src):
                        found.append(f'{f}: {m.group(0)}')
        self.assertEqual(found, [])


@unittest.skipUnless(HAVE_FLASK, 'Flask not installed')
class PageStructure(unittest.TestCase):
    URLS = ('/', '/collections', '/renewals', '/renewals?expansion=1', '/leads', '/fixes', '/reports', '/reports/week',
            '/customer/C1264', '/search?q=consulting', '/profile', '/customer/NOPE')

    def test_one_h1_and_a_skip_link_per_page(self):
        c = make_app().test_client()
        for url in self.URLS:
            html = c.get(url).get_data(as_text=True)
            self.assertEqual(len(re.findall(r'<h1[\s>]', html)), 1, url)
            self.assertIn('class="skip-link" href="#main"', html, url)
            self.assertIn('id="main"', html, url)

    def test_dialogs_have_labels_and_forms_carry_the_token(self):
        c = make_app().test_client()
        for url in ('/leads', '/fixes'):
            html = c.get(url).get_data(as_text=True)
            for dlg in re.findall(r'<dialog[^>]*>', html):
                self.assertIn('aria-labelledby=', dlg, url)
            for form in re.findall(r'<form method="post".*?</form>', html, re.S):
                self.assertIn('name="_csrf"', form, url)


if __name__ == '__main__':
    unittest.main()
