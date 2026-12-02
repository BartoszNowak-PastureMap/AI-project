"""Config: defaults from radar/config/defaults.csv, overridden by the Sheet's Config tab (from_sheet/config.csv).

The AR Specialist edits lane names, reminder days, card days, the top-50 buffer, the override threshold and the
escalation phrases in the Sheet. A missing or invalid value falls back to the default and the Daily summary says so.
Structural rules (rule order, the evidence each lane needs) stay in code and change only through the Radar team.
"""
import csv
import datetime
import os

from radar import sanitise_tickets as _sanitiser

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS = os.path.join(HERE, '..', 'config', 'defaults.csv')

# Day settings that must be whole numbers in strictly increasing order.
ORDERED_DAYS = [
    ('reminder_first_day', 'reminder_second_day', 'reminder_vp_day'),
    ('card_day_first_note', 'card_day_second_note', 'card_day_call', 'card_day_review', 'card_day_writeoff'),
]
FRACTIONS = {'seat_use_low', 'override_rewrite_threshold'}
# Settings that may stay blank until someone supplies them.
OPTIONAL = {'monthly_invoice_count': 'count', 'shadow_week_start': 'date', 'stage1_decided_by': 'text',
            'stage1_decided_on': 'date', 'stage2_decided_by': 'text', 'stage2_decided_on': 'date',
            'account_managers_told_on': 'date'}
RANGES = {'collections_stage': (0, 2)}
# Former defaults: a Sheet value equal to one of these is treated as blank, so the current default applies. The
# Config tab is seeded from the run once and then kept, so without this an old default would stay in use for good.
SUPERSEDED = {'escalation_phrases': _sanitiser.OLD_DEFAULT_PHRASES}


def _phrases(text):
    return [p.strip().lower() for p in (text or '').split(';') if p.strip()]


def _read(path):
    with open(path, newline='', encoding='utf-8') as f:
        return {r['key'].strip(): (r.get('value') or '').strip() for r in csv.DictReader(f) if r.get('key')}


def _is_number(v):
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


class Config(dict):
    def __init__(self, sheet_path=None):
        defaults = _read(DEFAULTS)
        super().__init__(defaults)
        self.defaults = defaults
        with open(DEFAULTS, newline='', encoding='utf-8') as f:
            self.descriptions = {r['key'].strip(): (r.get('description') or '').strip() for r in csv.DictReader(f) if r.get('key')}
        self.notes = []          # for the Daily summary: values in use that differ from the defaults, or were refused
        if not (sheet_path and os.path.exists(sheet_path)):
            return
        for k, v in _read(sheet_path).items():
            if k not in defaults:
                self.notes.append(f'Config: "{k}" is not a setting Radar knows; ignored')
                continue
            if v and k in SUPERSEDED and _phrases(v) == _phrases(SUPERSEDED[k]):
                self.notes.append(f'Config: {k} is the old default list, which held how-to questions as escalations; '
                                  'the new default is used. Clear this row in the Config tab (or paste the new list), '
                                  'and Support re-runs the sanitiser.')
                continue
            problem = self._problem(k, defaults[k], v)
            if problem:
                self.notes.append(f'Config: {k} = "{v}" {problem}; default {defaults[k]} used')
            else:
                self[k] = v
        for group in ORDERED_DAYS:
            vals = [int(float(self[k])) for k in group]
            if any(b <= a for a, b in zip(vals, vals[1:])):
                self.notes.append(f'Config: {", ".join(group)} must increase ({vals}); defaults used for all of them')
                for k in group:
                    self[k] = defaults[k]
        for k in defaults:
            if self[k] != defaults[k]:
                self.notes.append(f'Config: {k} = {self[k]} (default {defaults[k] or "blank"})')

    @staticmethod
    def _problem(key, default, value):
        kind = OPTIONAL.get(key)
        if kind and not value:
            return None
        if kind == 'text':
            return None
        if kind == 'count':
            return None if value.isdigit() and int(value) > 0 else 'must be a whole number above 0'
        if kind == 'date':
            try:
                datetime.date.fromisoformat(value)
                return None
            except ValueError:
                return 'must be a date written YYYY-MM-DD'
        if not value:
            return 'is empty'
        if _is_number(default):
            if not _is_number(value):
                return 'is not a number'
            f = float(value)
            if key in FRACTIONS and not 0 < f < 1:
                return 'must be between 0 and 1'
            if key not in FRACTIONS and (f < 0 or not f.is_integer()):
                return 'must be a whole number of 0 or more'
            if key in RANGES and not RANGES[key][0] <= f <= RANGES[key][1]:
                return f'must be from {RANGES[key][0]} to {RANGES[key][1]}'
        if key == 'escalation_phrases' and value.count('{') != value.count('}'):
            return 'has unbalanced braces'
        return None

    def num(self, k):
        v = float(self[k])
        return int(v) if v.is_integer() else v
