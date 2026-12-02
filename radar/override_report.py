#!/usr/bin/env python3
"""Overrides by rule and lane for the shadow week so far (WP3, requirement R4).

For each rule and lane: rows the tool showed this week, rows the AR Specialist reviewed, her disagreements, and the
disagree rate as disagreements / reviewed rows, with review coverage alongside (under the lighter protocol she marks
only the rows she touches). A rule above the Config tab's override_rewrite_threshold (15%) is marked REWRITE.
The SDR's lead overrides follow, by lead rule. Reads the shared folder only: out/worklist_<date>.csv snapshots,
from_sheet/overrides.csv, out/leads.csv and from_app/lead_overrides_<name>.csv.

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
    sw = run_daily.shadow_from_home(ap.parse_args().home)
    print(shadow.week_as_text(sw['week']))
    print(shadow.leads_as_text(sw['leads_week']))
