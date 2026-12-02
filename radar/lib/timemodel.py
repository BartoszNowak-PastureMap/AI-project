"""The collections hours model (WP3, PITCH.md "No made-up numbers").

radar/config/time_assumptions.csv holds one row per kind of touch: how many a week and how many minutes each, for
four scenarios:
  today   FIN-1 as it is run now
  tool    stage 0, the worklist: she still sends every message by hand
  batch   stage 1: the Standard lane approved in one action
  auto    stage 2: Standard reminders and the day-8 and day-30 card notes send by themselves
A blank batch or auto cell inherits the scenario before it.

Counts are small expressions over figures from this run's worklist (see variables()). Every minute is marked
"assumed" until the AR Specialist's time log measures it. Volume-driven counts are multiplied by vf, the volume
factor: the real monthly invoice count from the VP Finance divided by what the ledger shows. Until she sends it
vf is 1 and the volume is marked assumed.

The pitch's own minutes per step are not in the repo, so these assumptions were written fresh from the process
document and the data room. The model's result is reported as it comes out, and never tuned to land on 16 or 9.
"""
import ast
import collections
import csv
import operator
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ASSUMPTIONS = os.path.join(HERE, '..', 'config', 'time_assumptions.csv')
SCENARIOS = ('today', 'tool', 'batch', 'auto')
SCENARIO_LABELS = {'today': 'Today', 'tool': 'With the worklist (stage 0)', 'batch': 'With batch approval (stage 1)',
                   'auto': 'With auto-send (stage 2)'}
CALL_STAGE_DAYS = 21
WORKING_DAYS = 5

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def evaluate(expr, names):
    """Numbers, names, + - * / and brackets only. Anything else raises ValueError."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return float(n.value)
        if isinstance(n, ast.Name):
            if n.id not in names:
                raise ValueError(f'unknown name "{n.id}"')
            return float(names[n.id])
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -ev(n.operand)
        raise ValueError(f'"{expr}" may only use numbers, names, + - * / and brackets')
    try:
        tree = ast.parse(str(expr).strip() or '0', mode='eval')
    except SyntaxError:
        raise ValueError(f'"{expr}" is not a valid expression')
    return ev(tree)


def read_assumptions(path=ASSUMPTIONS):
    with open(path, newline='', encoding='utf-8') as f:
        return [r for r in csv.DictReader(f) if (r.get('step') or '').strip()]


def variables(worklist_rows, lane_keys):
    """Weekly drivers from the run's worklist. Lane counts use the lane the rule gave (before overrides)."""
    v = dict(days=WORKING_DAYS, overdue=len(worklist_rows))
    lane = collections.Counter(r['rule_lane_key'] for r in worklist_rows)
    late = [r for r in worklist_rows if int(r['days_past_due'] or 0) > CALL_STAGE_DAYS]
    late_lane = collections.Counter(r['rule_lane_key'] for r in late)
    for k in lane_keys:
        v[f'lane_{k}'] = lane[k]
        v[f'over_{CALL_STAGE_DAYS}_{k}'] = late_lane[k]
    v[f'over_{CALL_STAGE_DAYS}'] = len(late)
    v[f'over_{CALL_STAGE_DAYS}_noncard'] = len(late) - late_lane['card']
    return v


def measured_minutes(time_log):
    """Mean minutes per touch, by time-log type."""
    sums, counts = collections.Counter(), collections.Counter()
    for r in time_log:
        try:
            m = float(r.get('minutes') or '')
        except ValueError:
            continue
        t = (r.get('type') or '').strip()
        if t and m >= 0:
            sums[t] += m
            counts[t] += 1
    return {t: dict(mean=sums[t] / counts[t], n=counts[t]) for t in counts}


def build(worklist_rows, lane_keys, ledger_per_month, invoice_count=None, time_log=(), assumptions=None,
          baseline_hours=16):
    """The model for this run. invoice_count is the VP Finance's monthly count (None until she sends it)."""
    rows_in = assumptions if assumptions is not None else read_assumptions()
    names = variables(worklist_rows, lane_keys)
    volume_measured = bool(invoice_count)
    per_month = float(invoice_count) if volume_measured else float(ledger_per_month)
    names['vf'] = per_month / ledger_per_month if ledger_per_month else 1.0
    measured = measured_minutes(time_log)

    out_rows, problems = [], []
    for r in rows_in:
        row = dict(step=r['step'].strip(), type=r['type'].strip(), note=(r.get('note') or '').strip(), cells={})
        m = measured.get(row['type'])
        prev = None
        for s in SCENARIOS:
            c_expr = (r.get(f'count_{s}') or '').strip()
            m_raw = (r.get(f'min_{s}') or '').strip()
            if prev and not c_expr and not m_raw:
                row['cells'][s] = dict(prev, inherited=True)
                continue
            try:
                count = evaluate(c_expr, names) if c_expr else (prev['count'] if prev else 0.0)
                minutes = float(m_raw) if m_raw else (prev['assumed_minutes'] if prev else 0.0)
            except ValueError as e:
                problems.append(f'{row["step"]} / {row["type"]} ({s}): {e}')
                count, minutes = 0.0, 0.0
            cell = dict(count=max(count, 0.0), assumed_minutes=minutes, minutes=minutes, basis='assumed', inherited=False)
            prev = cell
            row['cells'][s] = cell
        # The time log measures today's minutes per touch. With-tool minutes keep the assumed ratio to today's.
        today_assumed = row['cells']['today']['assumed_minutes']
        if m and today_assumed:
            ratio = m['mean'] / today_assumed
            for s in SCENARIOS:
                c = row['cells'][s] = dict(row['cells'][s])
                c['minutes'] = c['assumed_minutes'] * ratio
                c['basis'] = 'measured' if s == 'today' else 'scaled from measured'
            row['measured'] = dict(m)
        for s in SCENARIOS:
            c = row['cells'][s]
            c['weekly_minutes'] = c['count'] * c['minutes']
        out_rows.append(row)

    totals = {s: sum(r['cells'][s]['weekly_minutes'] for r in out_rows) / 60 for s in SCENARIOS}
    measured_share = {s: (sum(r['cells'][s]['weekly_minutes'] for r in out_rows if r['cells'][s]['basis'] != 'assumed')
                          / 60 / totals[s] if totals[s] else 0.0) for s in SCENARIOS}
    by_step = collections.OrderedDict()
    for r in out_rows:
        d = by_step.setdefault(r['step'], {s: 0.0 for s in SCENARIOS})
        for s in SCENARIOS:
            d[s] += r['cells'][s]['weekly_minutes'] / 60
    ratio = {s: totals[s] / totals['today'] if totals['today'] else None for s in SCENARIOS}
    return dict(
        rows=out_rows, problems=problems, totals=totals, by_step=[dict(step=k, **v) for k, v in by_step.items()],
        measured_share=measured_share, ratio=ratio,
        on_baseline={s: baseline_hours * ratio[s] if ratio[s] is not None else None for s in SCENARIOS},
        baseline_hours=baseline_hours, volume=dict(per_month=per_month, ledger_per_month=ledger_per_month,
                                                   measured=volume_measured, vf=names['vf']),
        variables={k: v for k, v in names.items()}, measured_types=sorted(measured),
        labels=SCENARIO_LABELS, scenarios=list(SCENARIOS))


def sensitivity(worklist_rows, lane_keys, ledger_per_month, per_month_values, time_log=(), assumptions=None):
    """Totals at other monthly invoice volumes (the ledger's 122 against the process document's 450)."""
    return [dict(per_month=v, totals=build(worklist_rows, lane_keys, ledger_per_month, v, time_log, assumptions)['totals'])
            for v in per_month_values]


def as_text(model):
    lines = ['HOURS MODEL (collections, FIN-1): hours a week',
             f'Volume: {model["volume"]["per_month"]:.0f} invoices a month '
             + ('(VP Finance count, measured)' if model['volume']['measured']
                else f'(ledger; ASSUMED until the VP Finance sends the QuickBooks count)'), '']
    w = max(len(s['step']) for s in model['by_step'])
    lines.append(f'{"Step":{w}}  ' + '  '.join(f'{s:>6}' for s in SCENARIOS))
    for s in model['by_step']:
        lines.append(f'{s["step"]:{w}}  ' + '  '.join(f'{s[k]:6.1f}' for k in SCENARIOS))
    lines.append(f'{"Total":{w}}  ' + '  '.join(f'{model["totals"][k]:6.1f}' for k in SCENARIOS))
    lines.append(f'{"Share of today":{w}}  ' + '  '.join(f'{model["ratio"][k]:6.0%}' for k in SCENARIOS))
    lines.append(f'{"On the " + str(model["baseline_hours"]) + "-hour baseline":{w}}  '
                 + '  '.join(f'{model["on_baseline"][k]:6.1f}' for k in SCENARIOS))
    lines.append('')
    ms = model['measured_share']['today']
    lines.append(f'Measured share of today\'s modelled hours: {ms:.0%}. The rest rests on assumed minutes.'
                 if ms else 'Every minute is ASSUMED. The AR Specialist\'s time log replaces them as it fills.')
    for p in model['problems']:
        lines.append(f'PROBLEM: {p}')
    return '\n'.join(lines)
