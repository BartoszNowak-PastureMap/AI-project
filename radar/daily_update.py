#!/usr/bin/env python3
"""Draft of the daily update to the COO during the shadow week (WP3). It leads with what the tool got wrong: the AR
Specialist's disagreements since the last run with her reasons, rules over the rewrite line, and overrides that were
not applied. Then what went right, then blockers. Radar sends nothing: a person reads it, edits it and sends it.

Usage: python3 radar/daily_update.py [--home <Account Radar folder>]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from radar import run_daily  # noqa: E402
from radar.lib import shadow  # noqa: E402

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--home', default=os.environ.get('RADAR_HOME', run_daily.DEFAULT_HOME))
    sw = run_daily.shadow_from_home(ap.parse_args().home)
    print(shadow.update_as_text(sw['daily_update'], sw['as_of']))
