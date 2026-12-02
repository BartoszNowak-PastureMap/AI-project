"""Writing run outputs and reading the small files the Sheet and the web app write back. Standard library only."""
import csv
import glob
import json
import os


def write_csv(path, rows, fields=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fields = fields or (list(rows[0].keys()) if rows else [])
    tmp = path + '.tmp'
    with open(tmp, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=1, default=str)
    os.replace(tmp, path)


def read_csv_if(path):
    if not path or not os.path.exists(path):
        return []
    with open(path, newline='', encoding='utf-8') as f:
        return [r for r in csv.DictReader(f)]


def read_many(folder, prefix):
    """All per-person files <prefix>_<name>.csv in a folder (one file per writer, merged here)."""
    rows = []
    for p in sorted(glob.glob(os.path.join(folder, f'{prefix}_*.csv'))):
        rows.extend(read_csv_if(p))
    return rows


def merge_lead_overrides(rows):
    """Latest override per lead wins. Rows without a reason, name or date are ignored and reported."""
    good, rejected = {}, []
    for r in sorted(rows, key=lambda r: r.get('date', '')):
        if not (r.get('lead_id') and r.get('lane') and r.get('reason', '').strip() and r.get('who') and r.get('date')):
            rejected.append(r)
            continue
        good[r['lead_id']] = r
    return good, rejected


def merge_fix_confirmations(rows):
    """Per fix: the latest action of each person. Returns {fix_id: dict(status, confirmed_by, rejected_by, ...)}."""
    latest = {}
    for r in sorted(rows, key=lambda r: r.get('date', '')):
        if not (r.get('fix_id') and r.get('action') in ('confirm', 'reject') and r.get('who')):
            continue
        if r['action'] == 'reject' and not r.get('reason', '').strip():
            continue
        latest[(r['fix_id'], r['who'])] = r
    out = {}
    for (fix_id, who), r in latest.items():
        o = out.setdefault(fix_id, dict(confirmed_by=[], rejected_by=[], reasons=[], alias_name='', customer_id=''))
        if r['action'] == 'confirm':
            o['confirmed_by'].append(who)
            o['alias_name'] = r.get('alias_name', '') or o['alias_name']
            o['customer_id'] = r.get('customer_id', '') or o['customer_id']
        else:
            o['rejected_by'].append(who)
        if r.get('reason'):
            o['reasons'].append(f'{who}: {r["reason"]}')
    for o in out.values():
        o['status'] = ('rejected' if o['rejected_by'] and not o['confirmed_by']
                       else 'confirmed twice' if len(o['confirmed_by']) >= 2
                       else 'confirmed' if o['confirmed_by'] else 'open')
    return out
