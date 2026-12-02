"""Config: defaults from radar/config/defaults.csv, overridden by the Sheet's Config tab (from_sheet/config.csv).
A missing or invalid value falls back to the default and is reported, never guessed."""
import csv
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS = os.path.join(HERE, '..', 'config', 'defaults.csv')


def _read(path):
    with open(path, newline='', encoding='utf-8') as f:
        return {r['key']: r['value'] for r in csv.DictReader(f) if r.get('key')}


class Config(dict):
    def __init__(self, sheet_path=None):
        defaults = _read(DEFAULTS)
        super().__init__(defaults)
        self.notes = []
        if sheet_path and os.path.exists(sheet_path):
            for k, v in _read(sheet_path).items():
                if k not in defaults:
                    continue  # collections keys belong to the worklist; ignored here
                if self._valid(defaults[k], v):
                    if v != defaults[k]:
                        self.notes.append(f'Config: {k} = {v} (default {defaults[k]})')
                    self[k] = v
                else:
                    self.notes.append(f'Config: {k} = "{v}" is not valid; default {defaults[k]} used')

    @staticmethod
    def _valid(default, value):
        try:
            float(default)
        except ValueError:
            return bool(value.strip())
        try:
            float(value)
            return True
        except ValueError:
            return False

    def num(self, k):
        v = float(self[k])
        return int(v) if v.is_integer() else v
