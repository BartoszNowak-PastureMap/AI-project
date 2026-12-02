"""Customer 360 (WP6): one row of facts per customer, plus the detail tables the /customer page links to."""
from . import renewals as rn


def build_facts(data, cfg, likely_paid=()):
    """likely_paid: invoices a receipt probably pays (rule P1). They are left out of the overdue risk point: the
    money is in the bank, waiting to be applied."""
    usage = rn.usage_by_customer(data)
    nps = rn.latest_nps(data)
    overdue = rn.overdue_by_customer(data)
    open_t = rn.open_tickets_by_customer(data)
    esc = rn.escalations_by_customer(data, cfg)
    likely_paid = set(likely_paid)
    months = cfg.num('trend_months')
    facts = {}
    for c in data.customers:
        cid = c['customer_id']
        hist = usage.get(cid, [])
        latest = hist[-1] if hist else None
        s = rn.seat_use(latest) if latest else None
        trend = [(u['month'], rn.seat_use(u)) for u in hist[-months:]]
        od = overdue.get(cid, [])
        od_risk = [a for a in od if a['invoice_id'] not in likely_paid]
        nps_row = nps.get(cid)
        nps_ok = rn.nps_counts(cfg, nps_row, data.as_of)
        tickets = open_t.get(cid, [])
        pts, why = (rn.risk(cfg, s, len(tickets), od_risk, nps_row if nps_ok else None, esc.get(cid, ()))
                    if c['status'] == 'active' else (0, []))
        if c['status'] == 'active' and len(od_risk) < len(od):
            why.append(f'{len(od) - len(od_risk)} overdue invoice(s) probably paid by a receipt waiting to be '
                       'applied: not counted')
        if c['status'] == 'active' and nps_row and not nps_ok:
            why.append(f'NPS {nps_row["score"]} from {nps_row["responded_on"]} is older than '
                       f'{cfg.num("nps_max_age_days")} days: not counted')
        facts[cid] = dict(
            customer_id=cid, name=c['name'], website=c['website'], industry=c['industry'], country=c['country'],
            employees=c['employees'], plan=c['plan'], status=c['status'], arr=c['current_arr'],
            seats=c['current_seats'], renewal_date=c['renewal_date'], account_manager=c['account_manager'],
            payment_method=c['payment_method'], churn_date=c['churn_date'], churn_reason=c['churn_reason'],
            usage_month=latest['month'] if latest else '',
            seats_licensed=latest['seats_licensed'] if latest else '',
            active_users=latest['active_users'] if latest else '',
            seat_use='' if s is None else round(s, 3),
            seat_trend=';'.join(f'{m}:{"" if v is None else round(v, 3)}' for m, v in trend),
            expansion='yes' if (latest and c['status'] == 'active' and s is not None
                                and int(latest['active_users']) >= int(latest['seats_licensed'])) else '',
            open_tickets=len(tickets),
            escalation_tickets=len(esc.get(cid, ())),
            overdue_invoices=len(od),
            overdue_amount=round(sum(float(a['amount']) for a in od), 2),
            failed_cards=sum(1 for a in od if a['status'] == 'payment_failed'),
            latest_nps=nps_row['score'] if nps_row else '',
            latest_nps_date=nps_row['responded_on'] if nps_row else '',
            risk_points=pts,
            health=rn.badge(cfg, pts) if c['status'] == 'active' else '',
            health_reasons='; '.join(why) if why else ('No risk signals' if c['status'] == 'active' else ''),
        )
    return facts


def customer_invoices(data):
    """Unpaid and failed invoices (from the AR export) per customer."""
    return [dict(customer_id=a['customer_id'], invoice_id=a['invoice_id'], issue_date=a['issue_date'],
                 due_date=a['due_date'], amount=a['amount'], days_past_due=a['days_past_due'], status=a['status'])
            for a in data.ar]


def customer_tickets(data):
    """Sanitised tickets only: ID, redacted subject, 160-character snippet and markers, status."""
    return [dict(customer_id=t['customer_id'], ticket_id=t['ticket_id'], created_at=t['created_at'],
                 status=t['status'], category=t['category'], priority=t['priority'], subject=t['subject'],
                 snippet=t['body'])
            for t in sorted(data.tickets, key=lambda t: t['created_at'], reverse=True)]
