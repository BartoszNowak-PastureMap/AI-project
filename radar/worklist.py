#!/usr/bin/env python3
"""Collections worklist: puts every overdue invoice in a lane, with the rule and the evidence shown.
Read-only: reads the CSV exports, writes worklist.csv / worklist.html into RADAR_OUT (default radar/out/). Sends nothing.
The rules live in radar/lib/collections_rules.py; normally radar/run_daily.py runs them for the whole app.

Usage: TICKETS_CSV=<sanitised tickets> python3 radar/worklist.py [exports_dir]
Tickets:   TICKETS_CSV must be the sanitised export from Support (radar/sanitise_tickets.py, version 2 or later).
           There is no default: full ticket text never leaves Support, and any other file is refused.
Overrides: RADAR_OVERRIDES (default radar/overrides.csv), the Sheet's Overrides tab:
           invoice_id, verdict (agree|disagree), lane, reason, who, date, original_lane, original_rule.
           The rules always run first; an override is applied on top and both are shown.
Top-50:    RADAR_TOP50 (default radar/top50.csv), owned and confirmed by the VP Finance. If missing, the run stops.
Config:    RADAR_CONFIG (optional), the Sheet's Config tab; defaults in radar/config/defaults.csv.
"""
import collections
import csv
import html
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from radar.lib import collections_rules as rules  # noqa: E402
from radar.lib.config import Config  # noqa: E402
from radar.lib.load import Data, LoadError  # noqa: E402

COL = {'paid': '#d8f0dc', 'hold': '#f8dcdc', 'top50': '#e4dcf5', 'card': '#fde9c9', 'flag': '#fff4bf',
       'check': '#ffe0b3', 'vp': '#e4dcf5', 'standard': '#dbe9fb', 'wait': '#eeeeee'}


def read_rows(path):
    if not path or not os.path.exists(path):
        return []
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def top50_confirmed(rows):
    return bool(rows) and all(r.get('confirmed_by') and r.get('confirmed_on') for r in rows)


def write_outputs(out_dir, rows, rejected, as_of, banner):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'worklist.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=rules.FIELDS)
        w.writeheader()
        w.writerows(rows)
    money = rules.money
    tot = sum(float(r['amount']) for r in rows)
    lanes = collections.OrderedDict()
    for r in rows:
        lanes.setdefault(r['lane'], []).append(r)
    summ = ''.join(f"<tr><td>{html.escape(l)}</td><td>{len(rs)}</td><td>{money(sum(float(r['amount']) for r in rs))}</td></tr>"
                   for l, rs in lanes.items())
    body = ''.join(
        f"<tr style='background:{COL.get(r['lane_key'], '#fff')}'><td><b>{html.escape(r['lane'])}</b><br><small>rule {r['rule']}</small></td>"
        f"<td>{r['invoice_id']}<br>{html.escape(r['customer'])}<br><small>{r['plan']}</small></td>"
        f"<td align=right>{money(r['amount'])}<br>{r['days_past_due']}d"
        + (f"<br><b>write-off in {r['card_countdown']}d</b>" if r['card_countdown'] != '' else '') + "</td>"
        f"<td>{html.escape(r['why'])}" + (f"<br><i>{html.escape(r['override_note'])}</i>" if r['override_note'] else '')
        + (f"<br><b>{html.escape(r['facts_changed'])}</b>" if r['facts_changed'] else '') + "</td>"
        f"<td>{html.escape(r['action'])}" + (f"<br>Card: {html.escape(r['card_action'])}" if r['card_action'] and r['lane_key'] != 'card' else '')
        + f"<br><small>{html.escape(r['am_note'])} {html.escape(r['contact'])} {html.escape(r['contact_note'])}</small></td></tr>"
        for r in rows)
    rej = ''.join(f"<li>{html.escape(r.get('invoice_id', ''))}: {html.escape(r['problem'])}</li>" for r in rejected)
    with open(os.path.join(out_dir, 'worklist.html'), 'w', encoding='utf-8') as f:
        f.write(f"""<!doctype html><meta charset=utf-8><title>Collections worklist</title>
<style>body{{font:14px system-ui;margin:24px;max-width:1200px}}td,th{{padding:6px 8px;vertical-align:top;border-bottom:1px solid #ccc;text-align:left}}table{{border-collapse:collapse}}.warn{{background:#fde8e6;color:#b42318;padding:8px;font-weight:bold}}</style>
{f'<p class=warn>{html.escape(banner)}</p>' if banner else ''}
<h2>Collections worklist as of {as_of} (read-only; sends nothing)</h2><p>{len(rows)} overdue invoices, {money(tot)}. Overrides are entered in the Collections Google Sheet with a reason.</p>
{f'<p class=warn>Overrides not applied:</p><ul>{rej}</ul>' if rej else ''}
<table style='width:auto;margin-bottom:20px'><tr><th>Lane<th>Invoices<th>Dollars</tr>{summ}</table>
<table><tr><th>Lane / rule<th>Invoice<th>Amount<th>Why it landed here<th>Action / contact</tr>{body}</table>""")


def main():
    data_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', 'ledgerline-data-room')
    out_dir = os.environ.get('RADAR_OUT') or os.path.join(HERE, 'out')
    tickets = os.environ.get('TICKETS_CSV')
    if not tickets:
        sys.exit('TICKETS_CSV is not set. Give the sanitised ticket export from Support; full ticket text is never read.')
    top_path = os.environ.get('RADAR_TOP50') or os.path.join(HERE, 'top50.csv')
    if not os.path.exists(top_path):
        sys.exit(f'Top-50 list not found at {top_path}. The list belongs to the VP Finance; the run stops rather than guess.')
    try:
        data = Data(data_dir, tickets)
    except LoadError as e:
        sys.exit(f'RUN STOPPED: {e}')
    cfg = Config(os.environ.get('RADAR_CONFIG'))
    top50 = read_rows(top_path)
    overrides = read_rows(os.environ.get('RADAR_OVERRIDES') or os.path.join(HERE, 'overrides.csv'))
    rows, rejected = rules.build(data, cfg, top50, overrides)
    banner = '' if top50_confirmed(top50) else 'Top-50 list not yet confirmed by VP Finance.'
    write_outputs(out_dir, rows, rejected, data.as_of, banner)
    tot = sum(float(r['amount']) for r in rows)
    print(f"{len(rows)} overdue invoices, {rules.money(tot)}")
    lc = collections.OrderedDict()
    for r in rows:
        lc.setdefault(r['lane'], []).append(float(r['amount']))
    for l, amts in lc.items():
        print(f"  {l:24}{len(amts):3}  {rules.money(sum(amts)):>9}")
    for r in rejected:
        print(f"  OVERRIDE NOT APPLIED {r.get('invoice_id')}: {r['problem']}")
    if banner:
        print(f'  {banner}')


if __name__ == '__main__':
    main()
