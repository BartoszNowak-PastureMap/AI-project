#!/usr/bin/env python3
"""The end-of-week page for the COO (WP3, PITCH.md "Shadow-week protocol"):
  1. the AR Specialist's measured hours against the 16, beside her Monday baseline guess
  2. the override rate by lane
  3. how the Check cases closed
then the hours with batch approval and with auto-send, each with its own gate, as input to two separate decisions.
The same page is at /reports/week in the web app.

Usage: python3 radar/shadow_week_report.py [--home <Account Radar folder>]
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
    print(shadow.eow_as_text(run_daily.shadow_from_home(ap.parse_args().home)['eow']))
