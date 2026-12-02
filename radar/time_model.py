#!/usr/bin/env python3
"""The collections hours model (WP3, requirement R6): hours a week today, with the worklist, with batch approval and
with auto-send, by FIN-1 step.

Minutes per touch come from radar/config/time_assumptions.csv and are marked assumed. As the AR Specialist's time
log fills (from_sheet/time_log.csv), measured minutes per touch type replace them. The monthly invoice volume is the
ledger's until the VP Finance's QuickBooks count goes into the Config tab (monthly_invoice_count). The result is
reported as it comes out, never tuned to a target.

Usage: python3 radar/time_model.py [--home <Account Radar folder>]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from radar import run_daily  # noqa: E402
from radar.lib import timemodel  # noqa: E402

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--home', default=os.environ.get('RADAR_HOME', run_daily.DEFAULT_HOME))
    sw = run_daily.shadow_from_home(ap.parse_args().home)
    print(timemodel.as_text(sw['model']))
    print('\nAt other monthly volumes (hours a week: today / worklist / batch / auto-send):')
    for s in sw['sensitivity']:
        t = s['totals']
        print(f'  {s["per_month"]:>4} invoices a month: ' + ' / '.join(f'{t[k]:.1f}' for k in timemodel.SCENARIOS))
