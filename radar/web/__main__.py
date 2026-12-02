"""Start the Account Radar web app on this machine only.

  python3 -m radar.web                 # reads the latest run from the Account Radar folder
  python3 -m radar.web --dev           # development: the data-room run in radar/out/drive
  python3 -m radar.web --runner        # the morning runner: adds the "Run today's update" button

The app listens on 127.0.0.1 only. It is never reachable from the network.
"""
import argparse
import os
import sys
import threading
import webbrowser

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from radar.web.app import create_app  # noqa: E402

HOST = '127.0.0.1'   # local only, by design; there is no option to change it


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--home', default=os.environ.get('RADAR_HOME', os.path.join(ROOT, 'radar', 'out', 'drive')),
                    help='the synced "Account Radar" folder (holds out/, from_app/, from_sheet/)')
    ap.add_argument('--port', type=int, default=8050)
    ap.add_argument('--runner', action='store_true', help='show the "Run today\'s update" button')
    ap.add_argument('--data', help='exports folder used by the runner\'s button')
    ap.add_argument('--dev', action='store_true', help='development run on the data room')
    ap.add_argument('--no-browser', action='store_true')
    a = ap.parse_args(argv)
    app = create_app(a.home, runner=a.runner, data_dir=a.data, dev=a.dev)
    url = f'http://{HOST}:{a.port}/'
    print(f'Account Radar running at {url}  (local only; press Ctrl+C to stop)')
    if not a.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    app.run(host=HOST, port=a.port, debug=False)


if __name__ == '__main__':
    main()
