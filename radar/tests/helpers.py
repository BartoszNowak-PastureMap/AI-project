"""Shared fixture: one development run on the data room into a temporary Account Radar folder."""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
DATA_ROOM = os.path.join(ROOT, 'ledgerline-data-room')

_HOME = None


def dev_home():
    """Runs radar/run_daily.py --dev once per test process and returns the folder."""
    global _HOME
    if _HOME is None:
        from radar import run_daily
        _HOME = tempfile.mkdtemp(prefix='radar_test_')
        rc = run_daily.main(['--dev', '--home', _HOME, '--runner', 'Test'])
        assert rc == 0, 'development run failed'
    return _HOME


def out(name):
    return os.path.join(dev_home(), 'out', name)
