"""Loads every export Radar reads, with header checks.

This is the only module that knows where data comes from. API pulls can replace it later
without changing any view. Standard library only.
"""
import csv
import datetime as dt
import os

# Expected headers, taken from the data-room exports. A mismatch stops the run.
SCHEMA = {
    'customers/customers.csv': ['customer_id', 'name', 'website', 'industry', 'country', 'employees', 'plan', 'status',
                                'signup_date', 'churn_date', 'churn_reason', 'billing_frequency', 'payment_method',
                                'current_seats', 'current_arr', 'renewal_date', 'account_manager', 'acquisition_channel',
                                'accounting_integration'],
    'customers/contacts.csv': ['contact_id', 'customer_id', 'first_name', 'last_name', 'email', 'role', 'status'],
    'customers/contracts.csv': ['customer_id', 'term_start', 'term_end', 'plan', 'seats', 'price_per_seat_per_month',
                                'platform_fee', 'arr', 'change_type', 'prior_arr'],
    'finance/invoices.csv': ['invoice_id', 'customer_id', 'customer_name', 'type', 'issue_date', 'due_date',
                             'service_period_months', 'amount', 'currency', 'status', 'paid_date', 'payment_method'],
    'finance/payments.csv': ['payment_id', 'received_date', 'amount', 'method', 'payer_name', 'memo', 'applied_date',
                             'invoice_id'],
    'finance/ar_aging.csv': ['invoice_id', 'customer_id', 'customer_name', 'plan', 'issue_date', 'due_date', 'amount',
                             'days_past_due', 'bucket', 'status'],
    'sales/leads.csv': ['lead_id', 'created_at', 'source_form', 'channel', 'first_name', 'last_name', 'email', 'company',
                        'job_title', 'country', 'company_size_reported', 'message', 'status', 'owner',
                        'first_response_at', 'disqualified_reason', 'opportunity_id'],
    'sales/opportunities.csv': ['opportunity_id', 'type', 'account_name', 'customer_id', 'industry', 'employees',
                                'source_channel', 'owner', 'created_date', 'stage', 'close_date', 'expected_close_date',
                                'amount_arr', 'prior_arr', 'plan', 'loss_reason', 'competitor'],
    'support/nps_responses.csv': ['response_id', 'survey', 'responded_on', 'customer_id', 'respondent_email', 'score'],
    'product/usage_monthly.csv': ['month', 'customer_id', 'seats_licensed', 'active_users', 'logins', 'invoices_sent',
                                  'payments_collected_usd', 'uses_retainers', 'uses_milestones', 'uses_client_portal',
                                  'accounting_integration'],
}

# Typed columns, checked on load: a value that does not parse stops the run (blank is allowed where marked).
# 'date' is YYYY-MM-DD, 'minute' is YYYY-MM-DD HH:MM, 'month' is YYYY-MM, 'number' is a decimal number.
TYPES = {
    'customers/customers.csv': dict(signup_date='date', churn_date='date?', renewal_date='date?',
                                    current_seats='number?', current_arr='number?', employees='number?'),
    'customers/contracts.csv': dict(term_start='date', term_end='date', seats='number', arr='number',
                                    price_per_seat_per_month='number?', platform_fee='number?', prior_arr='number?'),
    'finance/invoices.csv': dict(issue_date='date', due_date='date', paid_date='date?', amount='number'),
    'finance/payments.csv': dict(received_date='date', applied_date='date?', amount='number'),
    'finance/ar_aging.csv': dict(issue_date='date', due_date='date', amount='number', days_past_due='number'),
    'sales/leads.csv': dict(created_at='minute', first_response_at='minute?'),
    'sales/opportunities.csv': dict(created_date='date', close_date='date?', expected_close_date='date?',
                                    amount_arr='number?', prior_arr='number?'),
    'support/nps_responses.csv': dict(responded_on='date', score='number'),
    'product/usage_monthly.csv': dict(month='month', seats_licensed='number', active_users='number'),
}
_FORMATS = {'date': '%Y-%m-%d', 'minute': '%Y-%m-%d %H:%M', 'month': '%Y-%m'}


def _value_ok(kind, v):
    if kind == 'number':
        try:
            float(v)
            return True
        except ValueError:
            return False
    try:
        dt.datetime.strptime(v, _FORMATS[kind])
        return True
    except ValueError:
        return False


def check_types(name, rows, types):
    """Raises LoadError naming the column, how many rows fail and the first one."""
    problems = []
    for col, spec in types.items():
        kind, optional = spec.rstrip('?'), spec.endswith('?')
        bad = [(i, r.get(col, '')) for i, r in enumerate(rows, 2)
               if not (optional and not (r.get(col) or '').strip()) and not _value_ok(kind, (r.get(col) or '').strip())]
        if bad:
            line, val = bad[0]
            want = 'a number' if kind == 'number' else _FORMATS[kind].replace('%Y', 'YYYY').replace('%m', 'MM') \
                .replace('%d', 'DD').replace('%H', 'HH').replace('%M', 'MM')
            problems.append(f'{col}: {len(bad)} row(s) not {want}{"" if optional else " (required)"}, '
                            f'first on line {line}: "{val}"')
    if problems:
        raise LoadError(f'{name}: ' + '; '.join(problems) + '. Check the export before running again.')


# The sanitiser's output columns. Anything else is refused (ground rule 3: full ticket text never leaves Support).
SANITISED_TICKET_COLUMNS = ['ticket_id', 'created_at', 'customer_id', 'customer_name', 'category', 'priority', 'status',
                            'resolved_at', 'subject', 'body', 'sanitiser_version']
SNIPPET_MAX = 160
# Support's sender list (sanitise_tickets.py --senders), only once the Head of Support approves it.
SENDER_COLUMNS = ['sender_name', 'sender_email', 'customer_id', 'tickets', 'first_ticket', 'last_ticket']
MIN_SANITISER_MAJOR = 2   # version 2 marks citations in every spelling and escalation phrases, not single words


class LoadError(Exception):
    """Raised when an input is missing, has the wrong columns or is not sanitiser output."""


def read_csv(path, expected=None, types=None):
    if not os.path.exists(path):
        raise LoadError(f'Missing input: {path}')
    with open(path, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        header = reader.fieldnames or []
    if expected is not None and header != expected:
        missing = [c for c in expected if c not in header]
        extra = [c for c in header if c not in expected]
        raise LoadError(f'{os.path.basename(path)}: columns do not match the expected export. '
                        f'Missing {missing or "none"}, unexpected {extra or "none"}.')
    if types:
        check_types(os.path.basename(path), rows, types)
    return rows


def snippet_length(body):
    """Length of a sanitised body before the [cites: ...] / [esc: ...] markers."""
    cut = len(body)
    for marker in (' [cites: ', ' [esc: '):
        i = body.find(marker)
        if i != -1:
            cut = min(cut, i)
    return cut


def read_sanitised_tickets(path):
    """Refuses anything that is not sanitise_tickets.py output, including the raw Zendesk export."""
    if not path:
        raise LoadError('No ticket file given. Radar reads the sanitised export from Support only '
                        '(radar/sanitise_tickets.py). It never reads support/tickets.csv.')
    if not os.path.exists(path):
        raise LoadError(f'Missing ticket file: {path}. Support supplies it each morning.')
    with open(path, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        if header != SANITISED_TICKET_COLUMNS:
            raise LoadError(f'{path} is not sanitiser output (columns {header[:6]}...). '
                            'Full ticket text never leaves Support: ask Support for the sanitised export.')
        rows = list(reader)
    versions = {r['sanitiser_version'] for r in rows}
    for v in versions:
        try:
            major = int(v.split('/')[0].split('.')[0])
        except ValueError:
            major = 0
        if major < MIN_SANITISER_MAJOR:
            raise LoadError(f'{path} was made by sanitiser version "{v}". Radar needs version '
                            f'{MIN_SANITISER_MAJOR} or later: ask Support to re-run radar/sanitise_tickets.py.')
    long_rows = [r['ticket_id'] for r in rows if snippet_length(r['body']) > SNIPPET_MAX]
    if long_rows:
        raise LoadError(f'{path}: {len(long_rows)} ticket bodies are longer than {SNIPPET_MAX} characters '
                        f'(first: {long_rows[0]}). This is not sanitiser output.')
    return rows


def read_sender_list(path):
    """Optional. None when Support has not supplied it; refused if it carries anything but the agreed columns."""
    if not path or not os.path.exists(path):
        return None
    rows = read_csv(path)
    with open(path, newline='', encoding='utf-8') as f:
        header = next(csv.reader(f), [])
    if header != SENDER_COLUMNS:
        raise LoadError(f'{path} is not the agreed sender list (columns {header[:7]}). It may hold only '
                        f'{", ".join(SENDER_COLUMNS)}: no ticket text.')
    check_types(os.path.basename(path), rows, dict(tickets='number', first_ticket='date', last_ticket='date'))
    return rows


def as_of_from_ar(ar_rows):
    """The AR export's date: due date + days past due on any overdue row (they all agree)."""
    import collections
    dates = collections.Counter()
    for a in ar_rows:
        try:
            dpd = int(a['days_past_due'])
            if dpd > 0:   # rows not yet due carry 0 and a future due date
                dates[dt.date.fromisoformat(a['due_date']) + dt.timedelta(days=dpd)] += 1
        except (ValueError, KeyError):
            continue
    if not dates:
        raise LoadError('Cannot work out the as-of date from ar_aging.csv')
    if len(dates) > 1:
        raise LoadError(f'ar_aging.csv rows disagree on the export date: {sorted(dates)}')
    return next(iter(dates))


class Data:
    """All exports for one run, as lists of dicts."""

    def __init__(self, data_dir, tickets_path):
        self.data_dir = data_dir
        p = lambda rel: os.path.join(data_dir, rel)
        self.customers = read_csv(p('customers/customers.csv'), SCHEMA['customers/customers.csv'], TYPES.get('customers/customers.csv'))
        self.contacts = read_csv(p('customers/contacts.csv'), SCHEMA['customers/contacts.csv'], TYPES.get('customers/contacts.csv'))
        self.contracts = read_csv(p('customers/contracts.csv'), SCHEMA['customers/contracts.csv'], TYPES.get('customers/contracts.csv'))
        self.invoices = read_csv(p('finance/invoices.csv'), SCHEMA['finance/invoices.csv'], TYPES.get('finance/invoices.csv'))
        self.payments = read_csv(p('finance/payments.csv'), SCHEMA['finance/payments.csv'], TYPES.get('finance/payments.csv'))
        self.ar = read_csv(p('finance/ar_aging.csv'), SCHEMA['finance/ar_aging.csv'], TYPES.get('finance/ar_aging.csv'))
        self.leads = read_csv(p('sales/leads.csv'), SCHEMA['sales/leads.csv'], TYPES.get('sales/leads.csv'))
        self.opportunities = read_csv(p('sales/opportunities.csv'), SCHEMA['sales/opportunities.csv'], TYPES.get('sales/opportunities.csv'))
        self.nps = read_csv(p('support/nps_responses.csv'), SCHEMA['support/nps_responses.csv'], TYPES.get('support/nps_responses.csv'))
        self.usage = read_csv(p('product/usage_monthly.csv'), SCHEMA['product/usage_monthly.csv'], TYPES.get('product/usage_monthly.csv'))
        self.tickets = read_sanitised_tickets(tickets_path)
        # Which escalation-phrase list marked the tickets (the part after "/" in sanitiser_version).
        self.ticket_phrase_ids = {t['sanitiser_version'].partition('/')[2] for t in self.tickets}
        self.ticket_versions = {t['sanitiser_version'].partition('/')[0] for t in self.tickets}
        self.as_of = as_of_from_ar(self.ar)
        self.customer_by_id = {c['customer_id']: c for c in self.customers}
        self.invoice_by_id = {i['invoice_id']: i for i in self.invoices}

    def freshness(self):
        """How far behind the AR date each daily export's newest record is. The AR date comes from the AR export
        alone, so a stale tickets or payments file would otherwise go unnoticed: a new dispute would be missed and a
        customer who has paid would be chased. Returns [{source, newest, days_behind}]."""
        def newest(rows, col):
            vals = [r[col][:10] for r in rows if (r.get(col) or '').strip()]
            return dt.date.fromisoformat(max(vals)) if vals else None
        out = []
        for source, rows, col in (('payments', self.payments, 'received_date'), ('tickets', self.tickets, 'created_at'),
                                  ('leads', self.leads, 'created_at')):
            d = newest(rows, col)
            out.append(dict(source=source, newest=d.isoformat() if d else '',
                            days_behind=(self.as_of - d).days if d else None))
        months = [u['month'] for u in self.usage if u.get('month')]
        if months:
            y, m = map(int, max(months).split('-'))
            last_day = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
            out.append(dict(source='product usage', newest=max(months),
                            days_behind=max(0, (self.as_of - last_day).days)))
        return out


# A daily export whose newest record is this many days older than the AR date gets a warning; past STOP_DAYS the run
# stops (weekends and bank holidays make a few days normal for payments).
STALE_WARN_DAYS = {'payments': 3, 'tickets': 3, 'leads': 3, 'product usage': 31}
STALE_STOP_DAYS = {'payments': 7, 'tickets': 7, 'leads': 14, 'product usage': 62}
