#!/usr/bin/env python3
"""Build the demo's private copy of the Account Radar folder.

  demo/.venv/bin/python demo/prepare.py

- Copies radar/out/drive (the development run on the data room) to demo/work/drive, byte for byte. Every scene
  is recorded on this copy, so every figure on screen is the real run's. The real folder is never written to.
- Makes a second copy, demo/work/drive_example, for scene 6 only. It seeds ONE example override through the real
  path (the Sheet's overrides.csv in from_sheet/) and re-runs the morning run on that copy, so the worklist shows it
  exactly as it would for Priya. The override moves one invoice from Standard to Hold, so lane totals in that copy
  differ by one invoice: never record scenes other than 6 from it.
- Writes the demo profiles (Priya Nair, AR Specialist; Nadia Upton, Account Manager) under demo/work/.
- Checks that the copy's figures are identical to the original run apart from the example override.
"""
import csv
import json
import os
import shutil
import subprocess
import sys

DEMO = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(DEMO)
SRC = os.path.join(ROOT, 'radar', 'out', 'drive')
WORK = os.path.join(DEMO, 'work')
HOME = os.path.join(WORK, 'drive')
EXAMPLE_HOME = os.path.join(WORK, 'drive_example')
DATA = os.path.join(ROOT, 'ledgerline-data-room')
APP_PY = os.path.join(ROOT, '.venv', 'bin', 'python')   # the app's own interpreter (Flask, standard library)

EXAMPLE = dict(invoice_id='INV-25885', verdict='disagree', lane='HOLD',
               reason='EXAMPLE: customer disputed this invoice by phone with Maria Yardley on 30 Oct.',
               who='Priya Nair', date='2026-10-31', original_lane='STANDARD', original_rule='S1')

PROFILES = {
    'priya': dict(name='Priya Nair', role='AR Specialist'),
    'nadia': dict(name='Nadia Upton', role='Account Manager'),
}
SECRET = 'demo-only-session-secret-0000000000'   # constant, so switching profile files keeps the session cookie


def lanes(path):
    with open(path, encoding='utf-8') as f:
        return {r['invoice_id']: (r['rule_lane'], r['amount']) for r in csv.DictReader(f)}


def main():
    for h in (HOME, EXAMPLE_HOME):
        if os.path.exists(h):
            shutil.rmtree(h)
        shutil.copytree(SRC, h)
    sheet = os.path.join(EXAMPLE_HOME, 'from_sheet')
    os.makedirs(sheet, exist_ok=True)
    with open(os.path.join(sheet, 'overrides.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(EXAMPLE))
        w.writeheader()
        w.writerow(EXAMPLE)

    subprocess.run([APP_PY, os.path.join(ROOT, 'radar', 'run_daily.py'), '--dev', '--data', DATA, '--home', EXAMPLE_HOME,
                    '--runner', 'Morning runner'], check=True, cwd=ROOT)

    before = lanes(os.path.join(SRC, 'out', 'worklist.csv'))
    after = lanes(os.path.join(EXAMPLE_HOME, 'out', 'worklist.csv'))
    if before != after:
        sys.exit('The copy\'s rule lanes differ from the original run: stop and investigate.')
    with open(os.path.join(EXAMPLE_HOME, 'out', 'worklist.csv'), encoding='utf-8') as f:
        row = next(r for r in csv.DictReader(f) if r['invoice_id'] == EXAMPLE['invoice_id'])
    if row['override_lane'] != 'HOLD':
        sys.exit(f'The example override was not applied: {row["override_lane"]!r}')

    for key, p in PROFILES.items():
        with open(os.path.join(WORK, f'profile_{key}.json'), 'w', encoding='utf-8') as f:
            json.dump(dict(p, secret=SECRET), f, indent=1)
    shutil.copyfile(os.path.join(WORK, 'profile_priya.json'), os.path.join(WORK, 'profile.json'))
    print(f'Demo copy ready: {HOME} (exact copy)\nExample copy ready: {EXAMPLE_HOME}: rule lanes identical to '
          f'the original run; example override on {EXAMPLE["invoice_id"]} applied.')


if __name__ == '__main__':
    main()
