#!/usr/bin/env python3
"""Overrides by rule and lane for the shadow week so far (WP3, requirement R4).

For each rule and lane: rows the tool showed this week, rows the AR Specialist reviewed, her disagreements, and the
disagree rate as disagreements / reviewed rows, with review coverage alongside (under the lighter protocol she marks
only the rows she touches). A rule above the Config tab's override_rewrite_threshold (15%) is marked REWRITE.
Reads the shared folder only: out/worklist_<date>.csv snapshots and from_sheet/overrides.csv.

Usage: python3 radar/override_report.py [--home <Account Radar folder>]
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
    print(shadow.week_as_text(run_daily.shadow_from_home(ap.parse_args().home)['week']))
