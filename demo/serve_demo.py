#!/usr/bin/env python3
"""Serve the demo copy of Account Radar for recording (no change to the app itself).

  .venv/bin/python demo/serve_demo.py                 # :8060, "today" = the data's as-of date (green data pill)
  .venv/bin/python demo/serve_demo.py --real-date     # :8061, today's real date (shows the stale-data banner)
  .venv/bin/python demo/serve_demo.py --example       # :8062, the scene-6 copy with the example override

Uses create_app()'s own hooks: home= the copy in demo/work/drive, profile_path= demo/work/profile.json (the
capture script swaps its contents to change who is signed in), today= a fixed date.
"""
import argparse
import datetime as dt
import json
import os
import sys

DEMO = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(DEMO)
sys.path.insert(0, ROOT)

from radar.web.app import create_app  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--home', default=os.path.join(DEMO, 'work', 'drive'))
    ap.add_argument('--profile', default=os.path.join(DEMO, 'work', 'profile.json'))
    ap.add_argument('--port', type=int)
    ap.add_argument('--real-date', action='store_true')
    ap.add_argument('--example', action='store_true', help='serve demo/work/drive_example (scene 6 only)')
    a = ap.parse_args()
    if a.example:
        a.home = os.path.join(DEMO, 'work', 'drive_example')
    if a.real_date:
        today, port = None, a.port or 8061
    else:
        with open(os.path.join(a.home, 'out', 'run.json'), encoding='utf-8') as f:
            as_of = dt.date.fromisoformat(json.load(f)['as_of'])
        today, port = (lambda: as_of), a.port or (8062 if a.example else 8060)
    app = create_app(a.home, profile_path=a.profile, today=today)
    # The recording's own files, under /demo/ so they share the app's origin: cards (demo/work/cards) and the
    # Inter web font (demo/assets). Added here, in the launcher; the app itself is unchanged.
    from flask import send_from_directory
    assets, cards = os.path.join(DEMO, 'assets'), os.path.join(DEMO, 'work', 'cards')
    app.add_url_rule('/demo/assets/<path:fn>', 'demo_assets', lambda fn: send_from_directory(assets, fn))
    app.add_url_rule('/demo/<path:fn>', 'demo_cards', lambda fn: send_from_directory(cards, fn))
    print(f'Demo Radar on http://127.0.0.1:{port}/  (home {a.home})', flush=True)
    app.run(host='127.0.0.1', port=port, debug=False)


if __name__ == '__main__':
    main()
