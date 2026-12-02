"""Seat use, risk points, health badge and the renewal radar (WP5). Weights come from config and are shown on each row."""
import collections
import datetime as dt
import re

ESC_MARKER = re.compile(r' \[esc: ([^\]]*)\]\s*$')


def usage_by_customer(data):
    by = collections.defaultdict(list)
    for u in data.usage:
        by[u['customer_id']].append(u)
    for rows in by.values():
        rows.sort(key=lambda u: u['month'])
    return by


def seat_use(u):
    seats = int(u['seats_licensed'] or 0)
    return int(u['active_users'] or 0) / seats if seats else None


def month_minus(month, n):
    y, m = map(int, month.split('-'))
    m -= n
    while m <= 0:
        m += 12
        y -= 1
    return f'{y:04d}-{m:02d}'


def latest_nps(data):
    out = {}
    for r in sorted(data.nps, key=lambda r: r['responded_on']):
        out[r['customer_id']] = r
    return out


def nps_counts(cfg, nps_row, as_of):
    """An NPS answer counts in health only while it is recent (nps_max_age_days)."""
    if not nps_row or as_of is None:
        return bool(nps_row)
    age = (as_of - dt.date.fromisoformat(nps_row['responded_on'][:10])).days
    return age <= cfg.num('nps_max_age_days')


def escalations_by_customer(data, cfg):
    """Tickets with an escalation marker (cancelling, not renewing, legal action, a chargeback), open or solved,
    created within escalation_lookback_days. Newest first."""
    since = data.as_of - dt.timedelta(days=cfg.num('escalation_lookback_days'))
    out = collections.defaultdict(list)
    for t in sorted(data.tickets, key=lambda t: t['created_at'], reverse=True):
        if ESC_MARKER.search(t['body'] or '') and t['created_at'][:10] >= since.isoformat():
            out[t['customer_id']].append(t)
    return out


def overdue_by_customer(data):
    out = collections.defaultdict(list)
    for a in data.ar:
        if a['status'] != 'open':
            out[a['customer_id']].append(a)
    return out


def open_tickets_by_customer(data):
    out = collections.defaultdict(list)
    for t in data.tickets:
        if t['status'] in ('open', 'pending'):
            out[t['customer_id']].append(t)
    return out


def risk(cfg, seat, n_open_tickets, overdue_rows, nps_row, escalations=()):
    """Returns (points, [reasons]). nps_row is passed only when it is recent enough to count."""
    pts, why = 0, []
    if seat is None:
        why.append('No product usage data, so seat use is unknown: +0')
    elif seat < float(cfg['seat_use_low']):
        p = cfg.num('risk_low_seat_use')
        pts += p
        why.append(f'Seat use {seat:.0%} (under {float(cfg["seat_use_low"]):.0%}): +{p}')
    if n_open_tickets:
        p = cfg.num('risk_open_ticket')
        pts += p
        why.append(f'{n_open_tickets} open ticket(s): +{p}')
    if overdue_rows:
        worst = max(int(a['days_past_due']) for a in overdue_rows)
        p = cfg.num('risk_overdue_over_45') if worst > cfg.num('reminder_vp_day') else cfg.num('risk_overdue_invoice')
        pts += p
        why.append(f'{len(overdue_rows)} overdue invoice(s), oldest {worst} days: +{p}')
    if nps_row and int(nps_row['score']) <= 6:
        p = cfg.num('risk_detractor')
        pts += p
        why.append(f'Latest NPS {nps_row["score"]} ({nps_row["responded_on"]}): +{p}')
    if escalations:
        t = escalations[0]
        p = cfg.num('risk_escalation')
        pts += p
        why.append(f'Ticket {t["ticket_id"]} ({t["created_at"][:10]}, {t["status"]}) has an escalation phrase '
                   f'({ESC_MARKER.search(t["body"]).group(1)}): +{p}')
    return pts, why


def badge(cfg, pts):
    if pts >= cfg.num('health_red_at'):
        return 'red'
    if pts >= cfg.num('health_amber_at'):
        return 'amber'
    return 'green'


def renewal_radar(data, cfg, facts):
    """Active customers renewing within the window, ranked by risk points then ARR."""
    end = data.as_of + dt.timedelta(days=cfg.num('renewal_window_days'))
    rows = []
    for f in facts.values():
        if f['status'] != 'active' or not f['renewal_date']:
            continue
        rd = dt.date.fromisoformat(f['renewal_date'])
        if data.as_of < rd <= end:
            rows.append(dict(f, days_to_renewal=(rd - data.as_of).days))
    rows.sort(key=lambda r: (-r['risk_points'], -float(r['arr'] or 0)))
    return rows, end


def churn_backtest(data, cfg):
    """Health checked against history: seat use three months before each recent churn.
    'Recent' = churned customers whose usage three months before churn is in the 18-month usage history."""
    usage = usage_by_customer(data)
    out = []
    for c in data.customers:
        if c['status'] != 'churned' or not c['churn_date']:
            continue
        target = month_minus(c['churn_date'][:7], 3)
        row = next((u for u in usage.get(c['customer_id'], []) if u['month'] == target), None)
        if not row:
            continue
        s = seat_use(row)
        pts, _ = risk(cfg, s, 0, [], None)
        out.append(dict(customer_id=c['customer_id'], name=c['name'], churn_date=c['churn_date'],
                        churn_reason=c['churn_reason'], month=target, seat_use=s, badge_seat_only=badge(cfg, pts)))
    return out


def seat_line_today(data, cfg):
    """The other side of the back-test: how many active accounts sit under the seat-use line today. A signal that
    marks most churners is only useful if it does not also mark most of the customers who stay."""
    usage = usage_by_customer(data)
    active = [c for c in data.customers if c['status'] == 'active']
    under = 0
    for c in active:
        hist = usage.get(c['customer_id'])
        s = seat_use(hist[-1]) if hist else None
        under += s is not None and s < float(cfg['seat_use_low'])
    return dict(active=len(active), active_under_half=under)
