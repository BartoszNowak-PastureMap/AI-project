"""Identity resolution: which customer does each record belong to?

- The customer list is the master record.
- Standard name form (leads, tickets, data fixes, search): lower case, punctuation removed, "&"/"+" read as "and",
  common suffixes dropped.
- Payer aliases are learned from applied payments. A name that maps to more than one customer is not used.
- Leads and senders match by email domain against customers.website. Free-mail domains never match.
- Receipt matching (collections) stays strict and does not use this module's loose forms.
"""
import collections
import re

SUFFIXES = {'group', 'llp', 'llc', 'inc', 'ltd', 'co', 'partners', 'and co', 'company', 'limited'}
FREE_MAIL = {'gmail', 'googlemail', 'outlook', 'hotmail', 'yahoo', 'ymail', 'icloud', 'me', 'mac', 'aol', 'proton',
             'protonmail', 'pm', 'mailinator', 'tempmail', 'live', 'msn', 'gmx', 'mail', 'zoho', 'fastmail', 'yandex',
             'qq', '163', 'web', 'btinternet', 'comcast', 'verizon', 'att'}


def compact(s):
    """Exact normalised form used by receipt matching: no spaces, no punctuation."""
    return re.sub(r'[^a-z0-9]', '', (s or '').lower().replace('&', 'and').replace('+', 'and'))


def std_name(s):
    """Standard name form: words kept, suffixes dropped. 'Hume Consulting LLP' -> 'hume consulting'."""
    s = (s or '').lower().replace('&', ' and ').replace('+', ' and ')
    s = re.sub(r'[^a-z0-9 ]', ' ', s)
    words = s.split()
    changed = True
    while changed and words:
        changed = False
        for n in (2, 1):
            if len(words) > n and ' '.join(words[-n:]) in SUFFIXES:
                words = words[:-n]
                changed = True
                break
    return ' '.join(words)


def email_domain(email):
    return (email or '').strip().lower().rsplit('@', 1)[-1] if '@' in (email or '') else ''


def is_free_mail(domain):
    first = domain.split('.')[0] if domain else ''
    return first in FREE_MAIL


class Identity:
    def __init__(self, data, confirmed_aliases=None):
        """confirmed_aliases: list of dicts {name, customer_id, confirmations, fix_type} from the Data fix list."""
        self.data = data
        self.customers = data.customer_by_id
        self.by_std = collections.defaultdict(set)
        self.by_compact = collections.defaultdict(set)
        self.by_domain = collections.defaultdict(set)
        for c in data.customers:
            self.by_std[std_name(c['name'])].add(c['customer_id'])
            self.by_compact[compact(c['name'])].add(c['customer_id'])
            if c['website']:
                self.by_domain[c['website'].strip().lower()].add(c['customer_id'])

        # Payer aliases learned from applied payments.
        payer_map = collections.defaultdict(collections.Counter)
        self.payer_raw = collections.defaultdict(set)
        for p in data.payments:
            inv = data.invoice_by_id.get(p['invoice_id'])
            if inv:
                payer_map[compact(p['payer_name'])][inv['customer_id']] += 1
                self.payer_raw[compact(p['payer_name'])].add(p['payer_name'])
        self.aliases = {k: next(iter(v)) for k, v in payer_map.items() if len(v) == 1}
        self.ambiguous_aliases = {k for k, v in payer_map.items() if len(v) > 1}

        # Aliases confirmed by Sales Ops on /fixes. One confirmation: search, leads, tickets.
        # Two different people on a payer-name fix: receipt matching too (a wrong alias puts money on the wrong
        # customer). A name that would point at more than one customer is refused and listed (refused_aliases).
        self.confirmed = {}
        self.confirmed_for_receipts = {}
        self.refused_aliases = []
        targets = collections.defaultdict(set)
        for a in confirmed_aliases or []:
            targets[compact(a['name'])].add(a['customer_id'])
        for a in confirmed_aliases or []:
            key = compact(a['name'])
            problem = self.alias_problem(a['name'], a['customer_id'])
            if not problem and len(targets[key]) > 1:
                problem = ('it was also confirmed for ' +
                           ', '.join(sorted(t for t in targets[key] if t != a['customer_id'])))
            if problem:
                self.refused_aliases.append(dict(a, problem=problem))
                continue
            self.confirmed[key] = a['customer_id']
            if a.get('confirmations', 1) >= 2 and a.get('fix_type', 'payer_name') == 'payer_name':
                self.confirmed_for_receipts[key] = a['customer_id']

    def alias_problem(self, name, cid):
        """Why a name cannot be used as another name for customer cid, or None. A confirmed name must point at one
        customer only: not another customer's name, not the first word(s) of other customers' names, not a payer
        name whose payments went to someone else."""
        key, s = compact(name), std_name(name)
        if not key:
            return 'the name is empty'
        others = sorted((self.by_compact.get(key, set()) | self.by_std.get(s, set())) - {cid})
        if others:
            return f'it is the name of {self.customers[others[0]]["name"]} ({others[0]})'
        if s:
            prefix = [c['customer_id'] for c in self.data.customers
                      if c['customer_id'] != cid and std_name(c['name']).startswith(s + ' ')]
            if prefix:
                return (f'{len(prefix)} other customer name(s) start with it, such as '
                        f'{self.customers[prefix[0]]["name"]} ({prefix[0]})')
        if key in self.ambiguous_aliases:
            return 'payments under this name were applied to more than one customer'
        if self.aliases.get(key) not in (None, cid):
            other = self.aliases[key]
            return f'payments under this name were applied to {self.customers[other]["name"]} ({other})'
        return None

    # --- name variants -------------------------------------------------------------------------
    def payer_variants(self):
        """Distinct payer names (as written) that resolve to one customer and differ from its master name."""
        out = []
        for key, cid in self.aliases.items():
            master = self.customers[cid]['name']
            for raw in self.payer_raw[key]:
                if raw != master:
                    out.append((raw, cid))
        return sorted(out)

    # --- resolution ----------------------------------------------------------------------------
    def resolve_payer(self, payer):
        """Strict: learned alias, then exact normalised name. Used for receipts."""
        k = compact(payer)
        if k in self.aliases:
            return self.aliases[k], 'alias'
        if len(self.by_compact.get(k, ())) == 1:
            return next(iter(self.by_compact[k])), 'name'
        if k in self.confirmed_for_receipts:
            return self.confirmed_for_receipts[k], 'confirmed alias'
        return None, None

    def resolve_name(self, name):
        """Looser: for leads, tickets, search. Strict first, then standard form, then confirmed aliases."""
        cid, how = self.resolve_payer(name)
        if cid:
            return cid, how
        s = std_name(name)
        if s and len(self.by_std.get(s, ())) == 1:
            return next(iter(self.by_std[s])), 'standard name'
        k = compact(name)
        if k in self.confirmed:
            return self.confirmed[k], 'confirmed alias'
        return None, None

    def resolve_email(self, email):
        d = email_domain(email)
        if not d or is_free_mail(d):
            return None
        ids = self.by_domain.get(d, set())
        return next(iter(ids)) if len(ids) == 1 else None

    def search(self, q, limit=25):
        """Customer search by id, name, alias or domain. Returns customer ids, best first."""
        q = (q or '').strip()
        if not q:
            return []
        if q.upper() in self.customers:
            return [q.upper()]
        hits = []
        cid, _ = self.resolve_name(q)
        if cid:
            hits.append(cid)
        dom = q.lower().split('@')[-1]
        for d, ids in self.by_domain.items():
            if dom and dom in d:
                hits.extend(sorted(ids))
        s = std_name(q)
        if s:
            for c in self.data.customers:
                if s in std_name(c['name']):
                    hits.append(c['customer_id'])
            for k, cid2 in self.aliases.items():
                if compact(q) and compact(q) in k:
                    hits.append(cid2)
        seen, out = set(), []
        for h in hits:
            if h not in seen:
                seen.add(h)
                out.append(h)
        return out[:limit]
