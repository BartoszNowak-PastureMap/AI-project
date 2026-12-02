"""Who is using this copy of the app. Stored locally (never shared), it stamps every override and confirmation."""
import json
import os
import re
import secrets

ROLES = ['Account Manager', 'AR Specialist', 'VP Finance', 'SDR', 'Account Executive', 'Sales Ops Analyst',
         'Head of Customer Success', 'Head of Sales', 'COO', 'Radar team', 'Other']


def default_path():
    return os.environ.get('RADAR_PROFILE') or os.path.join(os.path.expanduser('~'), '.account_radar', 'profile.json')


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(path, name, role):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = load(path)
    data.update(name=name.strip(), role=role)
    data.setdefault('secret', secrets.token_hex(16))
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=1)
    return data


def secret(path):
    """A per-install secret for the session cookie, created on first use."""
    data = load(path)
    if not data.get('secret'):
        data['secret'] = secrets.token_hex(16)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=1)
    return data['secret']


def slug(name):
    return re.sub(r'[^a-z0-9]+', '_', (name or '').lower()).strip('_') or 'unknown'
