"""Message templates (radar/config/templates/*.md) with front matter: status, approved_by, approved_on, never_render.

Only an approved template renders. A template marked never_render (the 45-day FINAL NOTICE) never renders, whatever
its status says. In stage 0 nothing is sent anyway; this guard is what later stages (WP9) must go through.
"""
import os
import re

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'config', 'templates')


class TemplateBlocked(Exception):
    pass


def load(name, folder=DIR):
    with open(os.path.join(folder, f'{name}.md'), encoding='utf-8') as f:
        text = f.read()
    m = re.match(r'---\n(.*?)\n---\n?(.*)', text, re.S)
    if not m:
        raise TemplateBlocked(f'{name}: no front matter')
    meta = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(':')
        meta[k.strip()] = v.strip()
    return meta, m.group(2)


def can_render(meta):
    if meta.get('never_render', '').lower() == 'true':
        return False, 'marked never_render'
    if meta.get('status') != 'approved' or not meta.get('approved_by') or not meta.get('approved_on'):
        return False, f'status is "{meta.get("status")}", not approved with a name and date'
    return True, ''


def render(name, fields, folder=DIR):
    meta, body = load(name, folder)
    ok, why = can_render(meta)
    if not ok:
        raise TemplateBlocked(f'{meta.get("name", name)} cannot render: {why}.')
    return re.sub(r'\{\{(\w+)\}\}', lambda m: str(fields.get(m.group(1), m.group(0))), body)


def status_table(folder=DIR):
    out = []
    for fn in sorted(os.listdir(folder)):
        if fn.endswith('.md'):
            meta, _ = load(fn[:-3], folder)
            ok, why = can_render(meta)
            out.append(dict(template=fn[:-3], name=meta.get('name', ''), status=meta.get('status', ''),
                            renders=ok, why=why, note=meta.get('note', '')))
    return out
