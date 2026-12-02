"""Lead triage (WP7): Junk / Existing customer / Real prospect, each with its reason.

Junk rules are one per category, derived from the SDR's disqualified_reason labels on the historical leads.
Learned lists (vendor domains) only use labels from leads created BEFORE the lead being judged, so the back-test
never sees the answer. Hard constraint checked by the back-test: no flagged lead ever has an opportunity_id.
"""
import collections
import datetime as dt
import re

from .identity import email_domain, is_free_mail

JUNK_LABELS = {'Spam or test', 'Student or researcher', 'Vendor pitch', 'Repeat submission', 'Suspected competitor',
               'Existing customer'}
DISPOSABLE = {'mailinator', 'tempmail', 'guerrillamail', '10minutemail', 'trashmail'}
PLACEHOLDER_COMPANY = {'', 'asdf', 'none', 'test', 'n a', 'na', 'xxx', 'qwerty', '-', 'n/a'}
STUDENT_TITLES = {'student', 'mba candidate', 'research assistant', 'phd candidate', 'intern'}
ACADEMIC = re.compile(r'universit|business school|college|\.edu\b|academy', re.I)
NO_COMPANY = {'', 'stealth', 'self employed', 'self-employed', 'independent consultant', 'freelance', 'n/a', 'none'}
COMPETITOR_TITLES = {'consultant', 'analyst', 'product manager'}
VENDOR_TITLES = {'business development', 'partnerships', 'account executive'}
REPEAT_DAYS = 90

SIZE_ORDER = ['1-9', '10-19', '20-49', '50-199', '200-499', '500+', '']


def _company(l):
    return re.sub(r'[^a-z0-9/ -]', '', (l['company'] or '').strip().lower())


def size_lower_bound(band):
    m = re.match(r'(\d+)', band or '')
    return int(m.group(1)) if m else None


def size_upper_bound(band):
    if not band:
        return None
    if band.endswith('+'):
        return float('inf')
    m = re.match(r'\d+-(\d+)', band)
    return int(m.group(1)) if m else None


class LeadRules:
    def __init__(self, data, identity):
        self.data = data
        self.identity = identity
        cust = data.customer_by_id
        self.customer_domain_spans = collections.defaultdict(list)  # domain -> [(cid, signup, churn or None)]
        for c in data.customers:
            if c['website']:
                self.customer_domain_spans[c['website'].lower()].append(
                    (c['customer_id'], c['signup_date'], c['churn_date'] or None))
        self.cust = cust

    def customer_at(self, domain, when):
        """Customer whose website is this domain and who was a customer on that date."""
        for cid, signup, churn in self.customer_domain_spans.get(domain, []):
            if signup <= when and (churn is None or when < churn):
                return cid
        return None

    def classify_all(self, leads):
        """Returns {lead_id: (lane, rule, reason, customer_id)} for leads in time order.
        lane is 'Junk', 'Existing customer' or 'Real prospect'."""
        out = {}
        seen_email = {}
        vendor_domains = collections.Counter()   # learned from earlier SDR labels only
        for l in sorted(leads, key=lambda l: (l['created_at'], l['lead_id'])):
            out[l['lead_id']] = self.classify(l, seen_email, vendor_domains)
            em = l['email'].strip().lower()
            seen_email[em] = l          # J5 compares with the previous submission, so a 90-day gap means 90 days now
            if l['disqualified_reason'] == 'Vendor pitch':
                vendor_domains[email_domain(l['email'])] += 1
        return out

    def classify(self, l, seen_email, vendor_domains):
        dom = email_domain(l['email'])
        first = dom.split('.')[0] if dom else ''
        company = _company(l)
        title = (l['job_title'] or '').strip().lower()
        when = l['created_at'][:10]
        if first in DISPOSABLE:
            return 'Junk', 'J1 spam', f'Disposable email domain ({dom}).', ''
        if company in PLACEHOLDER_COMPANY and not title and not l['company_size_reported']:
            return 'Junk', 'J1 spam', f'Placeholder company "{l["company"] or "(blank)"}", no job title, no size: test or spam entry.', ''
        if title in STUDENT_TITLES or ACADEMIC.search(dom) or ACADEMIC.search(l['company'] or ''):
            what = f'job title "{l["job_title"]}"' if title in STUDENT_TITLES else f'academic domain or company ({dom})'
            return 'Junk', 'J2 student', f'Student or researcher: {what}.', ''
        if is_free_mail(dom) and company in NO_COMPANY and title in COMPETITOR_TITLES:
            return 'Junk', 'J3 competitor', (f'Free-mail address, no company ("{l["company"] or "blank"}"), title '
                                             f'"{l["job_title"]}": pattern the SDR marks as suspected competitor.'), ''
        if vendor_domains.get(dom, 0) >= 2:
            return 'Junk', 'J4 vendor', f'The SDR marked {vendor_domains[dom]} earlier leads from {dom} as vendor pitches.', ''
        prev = seen_email.get(l['email'].strip().lower())
        if prev and (dt.date.fromisoformat(when) - dt.date.fromisoformat(prev['created_at'][:10])).days <= REPEAT_DAYS:
            return 'Junk', 'J5 repeat', f'Same email submitted on {prev["created_at"][:10]} (lead {prev["lead_id"]}).', ''
        cid = self.customer_at(dom, when) if not is_free_mail(dom) else None
        if cid:
            c = self.cust[cid]
            return ('Existing customer', 'E1 domain',
                    f'Email domain {dom} belongs to {c["name"]} ({cid}). Goes to {c["account_manager"]}, not sales.', cid)
        return 'Real prospect', 'P1', 'Passed every junk rule.', ''


def backtest(leads, verdicts):
    """Flagged = Junk or Existing customer lane. Compared with the SDR's labels."""
    flagged = [l for l in leads if verdicts[l['lead_id']][0] != 'Real prospect']
    junk = [l for l in leads if l['disqualified_reason'] in JUNK_LABELS]
    tp = sum(1 for l in flagged if l['disqualified_reason'] in JUNK_LABELS)
    false_pos = [l for l in flagged if l['disqualified_reason'] not in JUNK_LABELS]
    with_opp = [l for l in flagged if l['opportunity_id']]
    by_rule = collections.defaultdict(lambda: [0, 0])
    for l in flagged:
        r = verdicts[l['lead_id']][1]
        by_rule[r][0] += 1
        by_rule[r][1] += l['disqualified_reason'] in JUNK_LABELS
    return dict(
        leads=len(leads), junk_labelled=len(junk), flagged=len(flagged), true_positive=tp,
        precision=tp / len(flagged) if flagged else 0, recall=tp / len(junk) if junk else 0,
        false_positives=len(false_pos), false_positive_examples=[l['lead_id'] for l in false_pos[:10]],
        flagged_with_opportunity=len(with_opp),
        by_rule={k: dict(flagged=v[0], correct=v[1]) for k, v in sorted(by_rule.items())},
    )


# ---------------------------------------------------------------- fit score (docs/icp.md, checked against history)
# The ICP's attributes that leads carry. Industry is not on the lead form, so it cannot be scored.
ICP_SIZE_FIT = {'10-19', '20-49', '50-199', '200-499', '500+'}            # "10 to 1,000 staff"
ICP_BUYERS = {'finance director', 'head of finance', 'practice manager', 'managing partner',
              'director of operations', 'operations manager', 'coo'}   # finance director, operations lead, ...
ICP_COUNTRIES = {'United States', 'United Kingdom', 'Canada'}
FIT_ATTRIBUTES = [
    ('size', 'Company size', lambda l: l['company_size_reported'] or '', '10 to 1,000 staff',
     lambda v: None if v == '' else v in ICP_SIZE_FIT),
    ('buyer', 'Buyer role', lambda l: 'ICP buyer' if (l['job_title'] or '').strip().lower() in ICP_BUYERS else 'other role',
     'finance director, practice manager, operations lead or managing partner', lambda v: v == 'ICP buyer'),
    ('geography', 'Country', lambda l: l['country'] or '', 'United States, United Kingdom, Canada',
     lambda v: v in ICP_COUNTRIES),
]
MIN_VALUE_LEADS = 100       # a value needs this many historical leads before the data can disagree with the ICP
MIN_CELL_LEADS = 50         # a score cell needs this many, or it backs off to fewer attributes
USE_IF_SPREAD = 0.03        # an attribute is scored only if its values' conversion differs by 3 points or more
OPPORTUNITY_LAG_DAYS = 60   # recent leads may not have had time to become opportunities


def _rate(rows):
    return sum(bool(l['opportunity_id']) for l in rows) / len(rows) if rows else 0.0


def fit_model(leads, verdicts, train_before):
    """Conversion of real prospects created before train_before, by ICP attribute. Returns the model: per value the
    leads, rate and what the ICP and the data each say; which attributes are scored; and the cells used to score."""
    train = [l for l in leads if verdicts[l['lead_id']][0] == 'Real prospect' and l['created_at'][:10] < train_before]
    overall = _rate(train)
    attrs, used = [], []
    for key, label, get, icp_text, icp_fit in FIT_ATTRIBUTES:
        groups = collections.defaultdict(list)
        for l in train:
            groups[get(l)].append(l)
        values = []
        for v, rs in sorted(groups.items(), key=lambda kv: (SIZE_ORDER.index(kv[0]) if kv[0] in SIZE_ORDER else 50, kv[0])):
            r = _rate(rs)
            fits = icp_fit(v)
            if len(rs) < MIN_VALUE_LEADS:
                data = 'too few leads to say'
            elif r >= overall * 1.15:
                data = 'converts above average'
            elif r <= overall * 0.85:
                data = 'converts below average'
            else:
                data = 'converts about average'
            disagree = len(rs) >= MIN_VALUE_LEADS and fits is not None and (
                (fits and data == 'converts below average') or (not fits and data != 'converts below average'))
            values.append(dict(value=v or 'not given', leads=len(rs), opportunities=sum(bool(l['opportunity_id']) for l in rs),
                               rate=r, icp='fits' if fits else 'unknown' if fits is None else 'not a fit',
                               data=data, disagrees=disagree))
        solid = [x['rate'] for x in values if x['leads'] >= MIN_VALUE_LEADS]
        spread = max(solid) - min(solid) if len(solid) > 1 else 0.0
        is_used = spread >= USE_IF_SPREAD
        if is_used:
            used.append(key)
        attrs.append(dict(key=key, label=label, icp=icp_text, values=values, spread=spread, used=is_used))
    getters = {k: g for k, _, g, _, _ in FIT_ATTRIBUTES}
    cells = collections.defaultdict(list)
    for l in train:
        vals = tuple(getters[k](l) for k in used)
        for n in range(len(used) + 1):
            cells[vals[:n]].append(l)
    return dict(train_before=train_before, train_leads=len(train), overall=overall, attributes=attrs, used=used,
                cells={'|'.join(k): dict(leads=len(v), rate=_rate(v)) for k, v in cells.items()})


def fit_score(model, lead):
    """Historical conversion of the most specific cell with enough leads, and the attributes that cell used."""
    getters = {k: g for k, _, g, _, _ in FIT_ATTRIBUTES}
    vals = tuple(getters[k](lead) for k in model['used'])
    for n in range(len(vals), -1, -1):
        c = model['cells'].get('|'.join(vals[:n]))
        if c and (c['leads'] >= MIN_CELL_LEADS or n == 0):
            return c['rate'], model['used'][:n]
    return model['overall'], []


def fit_backtest(leads, verdicts, as_of, days=365):
    """Train on leads before the last year, score the last year's real prospects (except the most recent
    OPPORTUNITY_LAG_DAYS) and compare conversion of the higher and lower halves by score."""
    start = (as_of - dt.timedelta(days=days)).isoformat()
    end = (as_of - dt.timedelta(days=OPPORTUNITY_LAG_DAYS)).isoformat()
    model = fit_model(leads, verdicts, start)
    test = [l for l in leads if verdicts[l['lead_id']][0] == 'Real prospect' and start <= l['created_at'][:10] < end]
    scored = sorted(((fit_score(model, l)[0], l['lead_id'], l) for l in test), key=lambda x: -x[0])
    half = len(scored) // 2
    top, bottom = [x[2] for x in scored[:half]], [x[2] for x in scored[half:]]
    quarter = [x[2] for x in scored[:len(scored) // 4]]
    return dict(train_before=start, test_from=start, test_to=end, test_leads=len(test), used=model['used'],
                top_half=_rate(top), bottom_half=_rate(bottom), top_quarter=_rate(quarter), all=_rate(test),
                lift=_rate(top) / _rate(bottom) if _rate(bottom) else None)


def fit_basis(used, lead):
    getters = {k: (label, g) for k, label, g, _, _ in FIT_ATTRIBUTES}
    if not used:
        return 'Average of all real prospects.'
    return 'Leads like this one: ' + ', '.join(f'{getters[k][0].lower()} {getters[k][1](lead) or "not given"}'
                                               for k in used) + '.'


ICP_MIN_STAFF = 10          # the ICP is 10 to 1,000 staff


def route(cfg, band):
    split = cfg.num('lead_size_split')
    lo, hi = size_lower_bound(band), size_upper_bound(band)
    if lo is None:
        return 'SDR to check size', 'Size not given: the SDR checks before routing.'
    if hi is not None and hi < ICP_MIN_STAFF:
        return 'SDR to check fit', (f'{band} staff: under the ICP\'s {ICP_MIN_STAFF}-staff floor, so the SDR checks '
                                    'fit before an executive gets it.')
    if hi is not None and hi < split:
        return cfg['small_account_execs'], f'{band} staff: under {split}.'
    if lo >= split:
        return cfg['large_account_execs'], f'{band} staff: {split} and over.'
    return 'SDR to check size', f'Size band {band} straddles {split}: the SDR decides.'


def triage(data, cfg, identity, overrides=None):
    """Returns (rows for the recent window, backtest, conversion table)."""
    rules = LeadRules(data, identity)
    verdicts = rules.classify_all(data.leads)
    bt = backtest(data.leads, verdicts)
    start = (data.as_of - dt.timedelta(days=cfg.num('lead_triage_days'))).isoformat()
    model = fit_model(data.leads, verdicts, start)
    fit_info = dict(model, backtest=fit_backtest(data.leads, verdicts, data.as_of))
    del fit_info['cells']
    overrides = overrides or {}
    rows = []
    for l in data.leads:
        if l['created_at'][:10] <= start:
            continue
        lane, rule, reason, cid = verdicts[l['lead_id']]
        c = data.customer_by_id.get(cid) if cid else None
        band = l['company_size_reported']
        o = overrides.get(l['lead_id'])
        shown = o['lane'] if o else lane

        fit, fit_on = fit_score(model, l) if shown == 'Real prospect' else ('', [])
        if shown == 'Real prospect':
            routed, route_why = route(cfg, band)
        elif shown == 'Existing customer':
            routed, route_why = ((c['account_manager'], 'Existing customer: account manager, never sales.') if c else
                                 ('SDR to find the customer', 'Marked an existing customer, but Radar did not match a '
                                  'customer: the SDR finds the account manager.'))
        else:
            routed, route_why = 'Set aside', 'Junk is set aside, never deleted.'
        row = dict(lead_id=l['lead_id'], created_at=l['created_at'], name=f'{l["first_name"]} {l["last_name"]}',
                   email=l['email'], company=l['company'], job_title=l['job_title'], size=band,
                   source_form=l['source_form'], channel=l['channel'], message=(l['message'] or '')[:300],
                   lane=lane, rule=rule, reason=reason, customer_id=cid,
                   customer_name=c['name'] if c else '', routed_to=routed, route_reason=route_why,
                   fit_score='' if fit == '' else round(fit * 100, 1),
                   fit_basis=fit_basis(fit_on, l) if shown == 'Real prospect' else '',
                   hubspot_status=l['status'], sdr_label=l['disqualified_reason'],
                   original_lane=lane, override_by='', override_reason='', override_date='')
        if o:
            row.update(lane=o['lane'], override_by=o['who'], override_reason=o['reason'], override_date=o['date'])
        rows.append(row)
    order = {'Real prospect': 0, 'Existing customer': 1, 'Junk': 2}
    rows.sort(key=lambda r: (order.get(r['lane'], 9), -(r['fit_score'] or 0) if r['fit_score'] != '' else 0,
                             r['created_at']))
    return rows, bt, fit_info
