"""Account Radar web app (Flask, local only).

Reads the latest run from <home>/out/ (the synced Drive folder). It never reads raw exports or full ticket text.
It writes only to <home>/from_app/, one file per person:
  lead_overrides_<name>.csv      (SDR lead overrides, reason required)
  fix_confirmations_<name>.csv   (Sales Ops data-fix confirm/reject, reason required to reject)
and, for the morning runner only (--runner), it can start today's run. It has no route to any company system
and no collections override form: collections decisions belong to the AR Specialist in the Google Sheet.
"""
import collections
import csv
import datetime as dt
import io
import json
import os
import secrets
import subprocess
import sys

from flask import Flask, Response, abort, flash, redirect, render_template, request, session, url_for

from radar.lib.datafix import ALIAS_FIX_TYPES
from radar.lib.load import SNIPPET_MAX, snippet_length
from radar.lib.outputs import MIN_REASON, merge_fix_confirmations, merge_lead_overrides, read_csv_if, read_many
from radar.web import profile as prof

HERE = os.path.dirname(os.path.abspath(__file__))
RADAR = os.path.dirname(HERE)

# Collections lanes are keyed by a stable key; the display name comes from the run (she can rename lanes).
LANE_ORDER = ['paid', 'hold', 'top50', 'card', 'flag', 'check', 'vp', 'standard', 'wait']
LEAD_LANES = ['Real prospect', 'Existing customer', 'Junk']
FIX_LABELS = {'stale_contact': 'Stale billing contact', 'payer_name': 'New payer name', 'name_lead': 'Name differs: leads',
              'name_ar': 'Name differs: AR aging', 'name_ticket': 'Name differs: tickets',
              'consistency': 'Failed consistency check', 'unknown_sender': 'Unknown ticket senders'}
PENDING_FIX = 'unknown_sender:pending'   # placeholder row until the Head of Support approves the sender list


class Store:
    """The latest run in out/, re-read whenever a file changes."""

    def __init__(self, out_dir):
        self.out = out_dir
        self._cache = {}

    def _get(self, name, loader):
        path = os.path.join(self.out, name)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            return None
        hit = self._cache.get(name)
        if hit and hit[0] == mtime:
            return hit[1]
        val = loader(path)
        self._cache[name] = (mtime, val)
        return val

    def csv(self, name):
        return self._get(name, read_csv_if) or []

    def text(self, name):
        def load(path):
            with open(path, encoding='utf-8') as f:
                return f.read()
        return self._get(name, load) or ''

    def run(self):
        def load(path):
            with open(path, encoding='utf-8') as f:
                return json.load(f)
        return self._get('run.json', load)

    def tickets(self):
        """Sanitised snippets only, with the same input check as the worklist."""
        rows = self.csv('customer_tickets.csv')
        bad = [r['ticket_id'] for r in rows if snippet_length(r.get('snippet', '')) > SNIPPET_MAX]
        if bad:
            raise ValueError(f'customer_tickets.csv holds ticket text longer than {SNIPPET_MAX} characters '
                             f'({bad[0]}). It is not sanitised; nothing is shown.')
        return rows


def money(x):
    try:
        return f'${float(x):,.0f}'
    except (TypeError, ValueError):
        return ''


def pct(x):
    try:
        return f'{float(x) * 100:.0f}%'
    except (TypeError, ValueError):
        return '–'


def seat_chart(trend, w=560, h=170, pad_l=42, pad_b=22, pad_t=10):
    """'2026-05:0.5;2026-06:0.6' -> coordinates for an inline SVG line chart of seat use (no JavaScript).

    The y axis runs from 0 to at least 120% so the 100% and 50% lines always show."""
    pts = []
    for part in (trend or '').split(';'):
        if ':' in part:
            m, v = part.split(':', 1)
            if v != '':
                pts.append((m, float(v)))
    if not pts:
        return None
    top = max(1.2, max(v for _, v in pts))
    iw, ih = w - pad_l - 8, h - pad_b - pad_t
    step = iw / max(1, len(pts) - 1)

    def y(v):
        return round(pad_t + ih - (v / top) * ih, 1)

    coords = [(round(pad_l + i * step, 1), y(v)) for i, (_, v) in enumerate(pts)]
    line = ' '.join(f'{x},{yy}' for x, yy in coords)
    base = pad_t + ih
    area = f'{coords[0][0]},{base} {line} {coords[-1][0]},{base}'
    months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
    xlabels = [(x, months[int(m[5:7]) - 1] + ("’" + m[2:4] if m[5:7] == '01' or i == 0 else ''))
               for i, ((m, _), (x, _)) in enumerate(zip(pts, coords))]
    grid = [(y(g), f'{int(g * 100)}%') for g in (0, 0.5, 1.0) if g <= top]
    return dict(w=w, h=h, line=line, area=area, pts=[(x, yy, m, v) for (x, yy), (m, v) in zip(coords, pts)],
                grid=grid, half_y=y(0.5), x0=pad_l, x1=w - 8, xlabels=xlabels, label_y=h - 4, labels=pts)


def ring(value, r=38):
    """Stroke-dash values for a progress ring (value 0..1, clipped)."""
    import math
    c = 2 * math.pi * r
    v = max(0.0, min(1.0, float(value or 0)))
    return dict(r=r, c=round(c, 1), dash=round(c * v, 1))


def create_app(home, runner=False, data_dir=None, dev=False, profile_path=None, today=None):
    app = Flask(__name__)
    out_dir = os.path.join(home, 'out')
    from_app = os.path.join(home, 'from_app')
    store = Store(out_dir)
    profile_path = profile_path or prof.default_path()
    app.secret_key = prof.secret(profile_path)
    app.config.update(RADAR_HOME=home, RUNNER=runner, DATA_DIR=data_dir, DEV=dev)
    # In development, re-read templates when they change, so a running app never mixes cached old pages with the
    # new stylesheet (static files are always read from disk). Python changes still need a restart.
    app.config['TEMPLATES_AUTO_RELOAD'] = bool(dev)
    app.jinja_env.auto_reload = bool(dev)
    app.jinja_env.filters.update(money=money, pct=pct)
    today_fn = today or dt.date.today

    # ---------------------------------------------------------------- helpers
    def me():
        p = prof.load(profile_path)
        return p if p.get('name') else None

    def csrf_token():
        if '_csrf' not in session:
            session['_csrf'] = secrets.token_hex(16)
        return session['_csrf']

    def check_csrf():
        if not request.form.get('_csrf') or request.form.get('_csrf') != session.get('_csrf'):
            abort(400, 'Form expired. Reload the page and try again.')

    def freshness():
        run = store.run()
        if not run:
            return dict(state='none', text='No run found in the out/ folder yet.', short='No data yet')
        stale = run['as_of'] != today_fn().isoformat()
        text = f'Data as of {dt.date.fromisoformat(run["as_of"]):%d %b %Y}, run {run["run_at"].replace("T", " ")}'
        if run.get('runner') and run['runner'] != 'unknown':
            text += f' by {run["runner"]}'
        if stale:
            text += (f'. This is not today\'s data. Contact the morning runner'
                     f'{" (" + run["runner"] + ")" if run.get("runner") not in (None, "", "unknown") else ""}.')
        if run.get('dev'):
            text += ' Development run on the data room.'
        as_of = dt.date.fromisoformat(run['as_of'])
        short = f'Data as of {as_of:%d %b %Y}' + ('' if not stale else ' · not today')
        return dict(state='stale' if stale else 'fresh', text=text, short=short)

    def append_row(prefix, row):
        """One file per writer: <from_app>/<prefix>_<name>.csv, append-only."""
        os.makedirs(from_app, exist_ok=True)
        path = os.path.join(from_app, f'{prefix}_{prof.slug(row["who"])}.csv')
        new = not os.path.exists(path)
        with open(path, 'a', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=list(row.keys()))
            if new:
                w.writeheader()
            w.writerow(row)
        return path

    def lane_totals(rows):
        """{lane_key: dict(name, n, amount)} in lane order."""
        names = {l['key']: l['name'] for l in (store.run() or {}).get('lanes', [])}
        out = collections.OrderedDict((k, dict(name=names.get(k, k), n=0, amount=0.0)) for k in LANE_ORDER)
        for r in rows:
            t = out.setdefault(r['lane_key'], dict(name=r['lane'], n=0, amount=0.0))
            t['name'] = r['lane']
            t['n'] += 1
            t['amount'] += float(r['amount'])
        return out

    def facts_by_id():
        return {f['customer_id']: f for f in store.csv('customer_facts.csv')}

    def stamp():
        p = me()
        return p['name'], p['role'], dt.datetime.now().isoformat(timespec='minutes')

    def nav_items(run):
        """(endpoint, label, icon, count) for the sidebar; counts are what waits for someone today."""
        if not run:
            counts = {}
        else:
            counts = dict(
                collections_view=len(store.csv('worklist.csv')),
                renewals_view=sum(1 for r in store.csv('renewals.csv') if r['health'] == 'red'),
                leads_view=sum(1 for r in store.csv('leads.csv') if r['lane'] == 'Real prospect'),
                fixes_view=sum(1 for r in store.csv('fixes.csv') if r['status'] == 'open' and r['fix_id'] != PENDING_FIX))
        items = [('home', 'Home', 'home'), ('collections_view', 'Collections', 'collections'),
                 ('renewals_view', 'Renewals', 'renewals'), ('leads_view', 'Leads', 'leads'),
                 ('fixes_view', 'Data fixes', 'fixes'), ('reports_view', 'Reports', 'reports')]
        return [(ep, label, ic, counts.get(ep, '')) for ep, label, ic in items]

    @app.context_processor
    def inject():
        run = store.run() or {}
        return dict(me=me(), fresh=freshness(), run=run, runner_mode=runner, csrf_token=csrf_token,
                    nav=nav_items(run),
                    top50_warning=run.get('top50') and not run['top50'].get('confirmed'), fix_labels=FIX_LABELS)

    @app.before_request
    def require_profile_and_run():
        if request.endpoint in ('profile', 'static'):
            return None
        if not me():
            return redirect(url_for('profile', next=request.full_path))
        if request.endpoint not in ('home', 'run_today') and not store.run():
            return render_template('error.html', message=(
                f'No run found in {out_dir}. The morning runner publishes one each day; for development, run '
                '"python radar/run_daily.py --dev" and reload.')), 503
        return None

    # ---------------------------------------------------------------- profile
    @app.route('/profile', methods=['GET', 'POST'])
    def profile():
        if request.method == 'POST':
            check_csrf()
            name, role = request.form.get('name', '').strip(), request.form.get('role', '')
            if not name or role not in prof.ROLES:
                flash('Please give your name and choose a role.', 'error')
            else:
                prof.save(profile_path, name, role)
                nxt = request.args.get('next') or url_for('home')
                return redirect(nxt if nxt.startswith('/') and not nxt.startswith('//') else url_for('home'))
        return render_template('profile.html', roles=prof.ROLES, current=prof.load(profile_path))

    # ---------------------------------------------------------------- home and search
    @app.route('/')
    def home():
        p = me()
        name, role = p['name'], p['role']
        facts = facts_by_id()
        wl = store.csv('worklist.csv')
        ren = store.csv('renewals.csv')
        leads = store.csv('leads.csv')
        fixes = store.csv('fixes.csv')
        mine = dict(
            renewals=[r for r in ren if r['account_manager'] == name and int(r['risk_points']) > 0],
            overdue=[r for r in wl if r.get('account_manager') == name],
            leads=[r for r in leads if name in r['routed_to']
                   or (role == 'SDR' and r['lane'] == 'Real prospect')],
        )
        lanes = lane_totals(wl)
        open_fixes = collections.Counter(f['fix_type'] for f in fixes if f['status'] == 'open'
                                         and f['fix_id'] != PENDING_FIX)
        return render_template('home.html', mine=mine, lanes=lanes, open_fixes=open_fixes, facts=facts,
                               n_customers=sum(1 for f in facts.values() if f['status'] == 'active'),
                               at_risk=sum(1 for r in ren if r['health'] == 'red'),
                               prospects=sum(1 for r in leads if r['lane'] == 'Real prospect'))

    @app.route('/search')
    def search():
        q = request.args.get('q', '').strip()
        facts = facts_by_id()
        if not q:
            return redirect(url_for('home'))
        if q.upper() in facts:
            return redirect(url_for('customer', cid=q.upper()))
        ql = q.lower()
        exact, partial = [], []
        for r in store.csv('search_index.csv'):
            if r['key'] == ql:
                exact.append(r['customer_id'])
            elif ql in r['key']:
                partial.append(r['customer_id'])
        # Exact matches first, then every other customer whose name or alias contains the search, active first.
        # Straight to a customer only when nothing else matches: "Hume" must not hide the other Humes.
        rest = sorted(dict.fromkeys(i for i in partial if i not in exact),
                      key=lambda i: (facts.get(i, {}).get('status') != 'active', facts.get(i, {}).get('name', '')))
        ids = list(dict.fromkeys(exact)) + rest
        if len(ids) == 1:
            return redirect(url_for('customer', cid=ids[0]))
        return render_template('search.html', q=q, results=[facts[i] for i in ids if i in facts][:50])

    # ---------------------------------------------------------------- customer 360
    @app.route('/customer/<cid>')
    def customer(cid):
        f = facts_by_id().get(cid)
        if not f:
            abort(404, f'No customer {cid} in the latest run.')
        try:
            tickets = [t for t in store.tickets() if t['customer_id'] == cid]
        except ValueError as e:
            tickets, flash_msg = [], str(e)
            flash(flash_msg, 'error')
        invoices = [i for i in store.csv('customer_invoices.csv') if i['customer_id'] == cid]
        wl = {r['invoice_id']: r for r in store.csv('worklist.csv') if r['customer_id'] == cid}
        leads = [l for l in store.csv('leads.csv') if l['customer_id'] == cid]
        fixes = [x for x in store.csv('fixes.csv') if x['customer_id'] == cid]
        renewal = next((r for r in store.csv('renewals.csv') if r['customer_id'] == cid), None)
        return render_template('customer.html', f=f, spark=seat_chart(f['seat_trend']),
                               ring=ring(f['seat_use'] if f['seat_use'] != '' else 0), tickets=tickets,
                               invoices=invoices, wl=wl, leads=leads, fixes=fixes, renewal=renewal,
                               reasons=[r for r in f['health_reasons'].split('; ') if r])

    # ---------------------------------------------------------------- collections (read-only)
    @app.route('/collections')
    def collections_view():
        rows = store.csv('worklist.csv')
        am = request.args.get('am', '')
        lane = request.args.get('lane', '')
        ams = sorted({r['account_manager'] for r in rows if r.get('account_manager')})
        shown = [r for r in rows if (not am or r['account_manager'] == am) and (not lane or r['lane_key'] == lane)]
        totals = {k: v for k, v in lane_totals(rows).items() if v['n']}
        run = store.run() or {}
        return render_template('collections.html', rows=shown, totals=totals, ams=ams, am=am, lane=lane,
                               total_n=len(rows), total_amt=sum(float(r['amount']) for r in rows),
                               overrides=store.csv('collections_overrides.csv'),
                               rejected=run.get('collections_overrides_rejected', []),
                               receipts=store.csv('receipts.csv'),
                               drafts={d['invoice_id']: d for d in store.csv('batch_drafts.csv')},
                               approvals={a['invoice_id']: a for a in (run.get('batch_approvals') or {}).get('rows', [])})

    # ---------------------------------------------------------------- renewals
    @app.route('/renewals')
    def renewals_view():
        rows = store.csv('renewals.csv')
        am = request.args.get('am', '')
        exp = request.args.get('expansion') == '1'
        ams = sorted({r['account_manager'] for r in rows})
        if exp:
            # Expansion is not limited to the renewal window: every active account using all its seats.
            base = [f for f in store.csv('customer_facts.csv') if f['expansion']]
            base.sort(key=lambda r: -float(r['arr'] or 0))
        else:
            base = rows
        shown = [r for r in base if not am or r['account_manager'] == am]
        low = [r for r in rows if r['seat_use'] != '' and float(r['seat_use']) < 0.5]
        return render_template('renewals.html', rows=shown, ams=ams, am=am, exp=exp, low=low,
                               low_arr=sum(float(r['arr']) for r in low), n_window=len(rows),
                               n_expansion=sum(1 for f in store.csv('customer_facts.csv') if f['expansion']))

    # ---------------------------------------------------------------- leads
    def pending_lead_overrides():
        merged, _ = merge_lead_overrides(read_many(from_app, 'lead_overrides'))
        return merged

    @app.route('/leads')
    def leads_view():
        rows = store.csv('leads.csv')
        lane = request.args.get('lane', '')
        pending = pending_lead_overrides()
        counts = collections.Counter(r['lane'] for r in rows)
        shown = [r for r in rows if not lane or r['lane'] == lane]
        run = store.run() or {}
        return render_template('leads.html', rows=shown, lane=lane, lanes=LEAD_LANES, counts=counts,
                               pending=pending, bt=run.get('lead_backtest', {}),
                               fit=run.get('lead_fit', {}))

    @app.route('/leads/<lead_id>/override', methods=['POST'])
    def lead_override(lead_id):
        check_csrf()
        known = {r['lead_id'] for r in store.csv('leads.csv')}
        if lead_id not in known:
            abort(404)
        lane, reason = request.form.get('lane', ''), request.form.get('reason', '').strip()
        if lane not in LEAD_LANES or len(reason) < MIN_REASON:
            flash(f'Override for {lead_id} not saved: choose a lane and give a reason (a few words).', 'error')
            return redirect(url_for('leads_view', lane=request.args.get('lane', '')) + f'#{lead_id}', 303)
        who, role, when = stamp()
        append_row('lead_overrides', dict(lead_id=lead_id, lane=lane, reason=reason, who=who, role=role, date=when))
        flash(f'Override saved for {lead_id}: {lane}. It applies from the next morning run.', 'ok')
        return redirect(url_for('leads_view', lane=request.args.get('lane', '')) + f'#{lead_id}', 303)

    # ---------------------------------------------------------------- data fixes
    def pending_fix_state():
        return merge_fix_confirmations(read_many(from_app, 'fix_confirmations'))

    @app.route('/fixes')
    def fixes_view():
        rows = store.csv('fixes.csv')
        ftype = request.args.get('type', '')
        status = request.args.get('status', '')
        pending = pending_fix_state()
        for r in rows:
            s = pending.get(r['fix_id'])
            r['live_status'] = s['status'] if s else r['status']
        shown = [r for r in rows if (not ftype or r['fix_type'] == ftype) and (not status or r['live_status'] == status)]
        counts = collections.Counter(r['fix_type'] for r in rows)
        return render_template('fixes.html', rows=shown, ftype=ftype, status=status, counts=counts,
                               alias_types=ALIAS_FIX_TYPES)

    @app.route('/fixes.csv')
    def fixes_csv():
        rows = store.csv('fixes.csv')
        buf = io.StringIO()
        if rows:
            w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        run = store.run() or {}
        return Response(buf.getvalue(), mimetype='text/csv', headers={
            'Content-Disposition': f'attachment; filename=radar_data_fixes_{run.get("as_of", "latest")}.csv'})

    @app.route('/fixes/decide', methods=['POST'])
    def fix_decide():
        check_csrf()
        fix_id = request.form.get('fix_id', '')
        fix = next((r for r in store.csv('fixes.csv') if r['fix_id'] == fix_id), None)
        if not fix or fix['fix_id'] == PENDING_FIX:
            abort(404)
        action, reason = request.form.get('action', ''), request.form.get('reason', '').strip()
        if action not in ('confirm', 'reject') or (action == 'reject' and len(reason) < MIN_REASON):
            flash('Not saved: a rejection needs a reason (a few words).', 'error')
            return redirect(request.referrer or url_for('fixes_view'), 303)
        who, role, when = stamp()
        alias = fix['evidence'] if fix['fix_type'] in ALIAS_FIX_TYPES and action == 'confirm' else ''
        names = [a.strip() for a in alias.split(';') if a.strip()] or ['']
        for name in names:
            append_row('fix_confirmations', dict(fix_id=fix_id, action=action, reason=reason,
                                                 alias_name=name, customer_id=fix['customer_id'] if name else '',
                                                 who=who, role=role, date=when))
        flash(f'{"Confirmed" if action == "confirm" else "Rejected"}: {fix["customer_name"] or fix_id}. '
              + ('Confirmed names are used for search and leads from the next run; receipt matching needs a second '
                 'person to confirm.' if alias else ''), 'ok')
        return redirect(request.referrer or url_for('fixes_view'), 303)

    # ---------------------------------------------------------------- reports
    @app.route('/reports')
    def reports_view():
        return render_template('reports.html', overrides=store.csv('collections_overrides.csv'),
                               check_log=store.csv('check_log.csv'), update_text=store.text('daily_update.txt'))

    @app.route('/reports/week')
    def week_view():
        return render_template('week.html')

    # ---------------------------------------------------------------- the morning runner
    @app.route('/run', methods=['POST'])
    def run_today():
        if not runner:
            abort(404)
        check_csrf()
        cmd = [sys.executable, os.path.join(RADAR, 'run_daily.py'), '--home', app.config['RADAR_HOME'], '--runner', me()['name']]
        if dev:
            cmd.append('--dev')
        if data_dir:
            cmd += ['--data', data_dir]
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=os.path.dirname(RADAR))
        if r.returncode == 0:
            flash('Today\'s update ran. ' + r.stdout.strip().splitlines()[0], 'ok')
        else:
            flash('The run stopped and nothing was published: ' + (r.stderr or r.stdout).strip()[-400:]
                  + ' Message the COO today.', 'error')
        return redirect(url_for('home'), 303)

    @app.errorhandler(404)
    def not_found(e):
        return render_template('error.html', message=getattr(e, 'description', 'Not found')), 404

    @app.errorhandler(400)
    def bad_request(e):
        return render_template('error.html', message=getattr(e, 'description', 'Bad request')), 400

    return app
