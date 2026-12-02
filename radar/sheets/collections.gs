/**
 * Account Radar: the AR Specialist's Collections Sheet (IMPLEMENTATION_PLAN.md, WP2).
 *
 * The Sheet is fed from the same morning run as the web app. She works here and never needs Python or the app.
 *   - "Import today's run" loads out/worklist_<today>.csv from the shared Account Radar folder in Drive.
 *   - Her agree/disagree marks are appended to the Overrides tab (the audit log) as she makes them.
 *   - Her Done ticks are appended to the Done log tab, so the next run knows what was already sent.
 *   - At 06:30 (and from the menu) Overrides, Done log, Check log, Time log, Config, Top-50 and the Monday baseline
 *     are exported as CSV to from_sheet/, where the next morning run reads them.
 *
 * Read-only towards every company system: this script touches only this spreadsheet and the Account Radar folder.
 * Tested in Node by radar/tests/test_sheet.py with fake Sheets and Drive services. Functions ending in an underscore
 * call Google services; the others are pure and are unit-tested directly.
 */

var TAB = {
  readme: 'README', worklist: 'Worklist', overrides: 'Overrides', check: 'Check log', time: 'Time log',
  config: 'Config', top50: 'Top-50', monday: 'Monday', summary: 'Daily summary', batch: 'Batch approvals',
  done: 'Done log'
};

// Engine columns on the Worklist tab, in order: [field in worklist_<date>.csv, header she sees]. Protected.
var ENGINE_COLS = [
  ['invoice_id', 'Invoice'], ['customer', 'Customer'], ['amount', 'Amount'], ['days_past_due', 'Days late'],
  ['lane', 'Lane'], ['rule', 'Rule'], ['why', 'Why it is in this lane'], ['action', 'Next action'],
  ['card_countdown', 'Card write-off in (days)'], ['card_action', 'Card step'], ['contact', 'Contact'],
  ['contact_note', 'Contact note'], ['account_manager', 'Account manager'], ['am_note', 'Tell the AM'],
  ['other_overdue', 'Also overdue'], ['override_note', 'Your earlier mark'], ['facts_changed', 'Facts changed'],
  ['rule_lane', 'Rule said'], ['lane_key', 'lane key'], ['notes', 'Also check'], ['done_note', 'Done before'],
  ['step', 'step key']
];
// Engine columns the Sheet uses but she does not need to read.
var HIDDEN_FIELDS = ['lane_key', 'step'];
var NUMBER_FIELDS = { amount: true, days_past_due: true, card_countdown: true };
// Her columns, to the right of the engine columns. Open for her to edit.
var HER_COLS = ['Agree / disagree', 'Correct lane', 'Reason', 'Done', 'Logged'];

var OVERRIDE_FIELDS = ['invoice_id', 'verdict', 'lane', 'reason', 'who', 'date', 'original_lane', 'original_rule'];
// One row per Done tick or untick: the next run reads the latest per invoice, so a sent reminder is not sent twice.
var DONE_FIELDS = ['invoice_id', 'done', 'step', 'action', 'rule', 'lane', 'who', 'date'];
var MIN_REASON = 3;   // a reason must say something: "x" or "." is refused
var CHECK_FIELDS = ['invoice_id', 'rule', 'minutes', 'outcome', 'note'];
var TIME_FIELDS = ['date', 'type', 'minutes', 'invoice_id', 'top50', 'disputed', 'card'];
var CONFIG_FIELDS = ['key', 'value', 'description'];
var TOP50_FIELDS = ['customer_id', 'name', 'rank', 'arr', 'confirmed_by', 'confirmed_on'];
var BASELINE_FIELDS = ['step', 'hours', 'saved_by', 'saved_on'];
// Stage 1 (one-click batch), only after the COO's decision: one row per Standard invoice she approved.
var BATCH_FIELDS = ['invoice_id', 'lane', 'rule', 'amount', 'approved_by', 'approved_at', 'run_as_of'];
var BATCH_LANE = 'standard';

// Same vocabulary as radar/check_report.py (a test keeps them equal).
var CHECK_OUTCOMES = ['no issue - chased', 'already paid', 'credit or reissue done', 'credit or reissue needed',
                      'still disputed', 'handed to AM', 'other'];
var TIME_TYPES = ['reminder email', 'phone call', 'payment plan', 'Check case', 'dispute or hold', 'card failure',
                  'top-50 note', 'receipt matching', 'escalation to VP Finance', 'worklist review', 'other'];
var VERDICTS = ['agree', 'disagree'];
// FIN-1 steps (docs/processes.md) plus card follow-up and other: her guess of how the 16 hours split.
var BASELINE_STEPS = ['Export the AR aging report', 'Check each account for a dispute or escalation',
                      'Write reminder emails', 'Phone the largest overdue accounts', 'Agree and log payment plans',
                      'Escalate stuck accounts to the VP Finance', 'Follow up failed card payments', 'Other'];
var BASELINE_TOTAL = 16;
var MONDAY = { baselineHeader: 2, baselineFirst: 3, testHeader: 15, testFirst: 16, testRows: 5 };
var MONDAY_TEST_COLS = ['Invoice', 'Lane', 'Rule', 'Why it is in this lane', 'Agree / disagree', 'Correct lane', 'Reason', 'Logged'];

var EXPORTS = [
  [TAB.overrides, 'overrides.csv', OVERRIDE_FIELDS], [TAB.check, 'check_log.csv', CHECK_FIELDS],
  [TAB.time, 'time_log.csv', TIME_FIELDS], [TAB.config, 'config.csv', CONFIG_FIELDS],
  [TAB.top50, 'top50.csv', TOP50_FIELDS], [TAB.batch, 'batch_approvals.csv', BATCH_FIELDS],
  [TAB.done, 'done_log.csv', DONE_FIELDS]
];

// ------------------------------------------------------------------ pure helpers (no Google services)

/** One CSV field, quoted when needed (RFC 4180). */
function csvField(v) {
  var s = v === null || v === undefined ? '' : String(v);
  return /[",\r\n]/.test(s) || /^\s|\s$/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}

/** Rows of objects to CSV text with the given header. */
function toCsv(fields, rows) {
  var lines = [fields.map(csvField).join(',')];
  rows.forEach(function (r) { lines.push(fields.map(function (f) { return csvField(r[f]); }).join(',')); });
  return lines.join('\r\n') + '\r\n';
}

/** A 2-D array from parseCsv to objects keyed by the header row. */
function recordsFromGrid(grid) {
  if (!grid || !grid.length) return [];
  var head = grid[0].map(function (h) { return String(h).trim(); });
  return grid.slice(1).filter(function (r) { return r.some(function (c) { return String(c).trim() !== ''; }); })
    .map(function (r) { var o = {}; head.forEach(function (h, i) { o[h] = r[i] === undefined ? '' : r[i]; }); return o; });
}

/**
 * Text from an export, made safe to put in a cell: Sheets treats a value starting with = + - @ as a formula,
 * and ticket snippets reach the evidence column. A leading apostrophe keeps it as text and is not displayed.
 */
function safeCell(v) {
  var s = v === null || v === undefined ? '' : String(v);
  return /^[=+@\t\r]/.test(s) || /^-(?![\d.])/.test(s) ? "'" + s : s;
}

/** Engine field value for a Worklist cell. Numbers stay numbers so they sort and sum. */
function engineCell(field, v) {
  if (NUMBER_FIELDS[field] && v !== '' && v !== null && v !== undefined && !isNaN(Number(v))) return Number(v);
  return safeCell(v);
}

/**
 * What to do when she edits a verdict, lane or reason.
 * Returns {action: 'log'|'wait'|'clear', message, row?}. Only 'log' appends to Overrides.
 */
function decideMark(mark, laneNames) {
  var verdict = String(mark.verdict || '').trim().toLowerCase();
  var lane = String(mark.lane || '').trim();
  var reason = String(mark.reason || '').trim();
  if (!verdict) {
    return { action: 'clear', message: lane || reason ? 'Choose agree or disagree first.' : '' };
  }
  if (VERDICTS.indexOf(verdict) < 0) return { action: 'wait', message: 'Agree / disagree must be "agree" or "disagree".' };
  if (lane && laneNames.indexOf(lane) < 0) return { action: 'wait', message: 'Correct lane "' + lane + '" is not a lane.' };
  if (verdict === 'agree' && lane) return { action: 'wait', message: 'Agree keeps the rule\'s lane: clear Correct lane, or choose disagree.' };
  if (verdict === 'disagree' && !reason) return { action: 'wait', message: 'Needs a reason. Not logged yet.' };
  if (verdict === 'disagree' && reason.length < MIN_REASON) {
    return { action: 'wait', message: 'Needs a reason of a few words. Not logged yet.' };
  }
  if (!mark.who) return { action: 'wait', message: 'Your Google account could not be read. Not logged; ask the Radar team.' };
  return {
    action: 'log', message: 'Logged ' + mark.date + ' by ' + mark.who,
    row: { invoice_id: mark.invoice_id, verdict: verdict, lane: verdict === 'disagree' ? lane : '', reason: reason,
           who: mark.who, date: mark.date, original_lane: mark.original_lane || '', original_rule: mark.original_rule || '' }
  };
}

/** The Done log line for a tick or untick of the Done box. */
function doneRow(w, ticked, who, date) {
  return { invoice_id: w.invoice_id, done: ticked ? 'TRUE' : 'FALSE', step: w.step || '', action: w.action || '',
           rule: w.rule || '', lane: w.lane || '', who: who, date: date };
}

/** Sharing that is wider than named people: refused, because the Sheet holds customer names and amounts. */
function sharingProblem(access, Access) {
  if (access === Access.ANYONE || access === Access.ANYONE_WITH_LINK) {
    return 'This Sheet is shared with anyone who has the link. Share it with named people in Finance and the Radar team only, then try again.';
  }
  if (access === Access.DOMAIN || access === Access.DOMAIN_WITH_LINK) {
    return 'This Sheet is shared with everyone in the company. Share it with named people in Finance and the Radar team only, then try again.';
  }
  return '';
}

/** Flags for a Time log line, from the Worklist row of its invoice. */
function timeFlags(w) {
  if (!w) return { top50: '', disputed: '', card: '' };
  return { top50: w.lane_key === 'top50' ? 'yes' : '',
           disputed: (w.lane_key === 'hold' || w.rule === 'K2') ? 'yes' : '',
           card: (w.lane_key === 'card' || String(w.card_countdown || '') !== '') ? 'yes' : '' };
}

/** The import refuses a run that is not from today, unless development mode is switched on. */
function importProblem(run, today, devAllowOld) {
  if (!run || !run.as_of) return 'No run.json in the out/ folder. The morning run has not published yet.';
  if (run.as_of !== today && !devAllowOld) {
    return 'The latest run is as of ' + run.as_of + ', not today (' + today + '). Nothing was imported. ' +
           'Ask the morning runner; if the exports are late, they message the COO.';
  }
  return '';
}

/** Lane totals for the Daily summary, in the run's lane order. */
function laneTotals(rows, lanes) {
  var t = {};
  lanes.forEach(function (l) { t[l.key] = { name: l.name, n: 0, amount: 0 }; });
  rows.forEach(function (r) {
    var k = r.lane_key; if (!t[k]) t[k] = { name: r.lane, n: 0, amount: 0 };
    t[k].n += 1; t[k].amount += Number(r.amount) || 0;
  });
  return lanes.map(function (l) { return t[l.key]; }).filter(function (x) { return x.n; });
}

/** Standard rows of today's run not yet approved for this run. rows: worklist records; done: approval records. */
function batchCandidates(rows, done, runAsOf) {
  var seen = {};
  done.forEach(function (d) { if (d.run_as_of === runAsOf) seen[d.invoice_id] = true; });
  return rows.filter(function (r) { return r.lane_key === BATCH_LANE && !seen[r.invoice_id]; });
}

function columnLetter(n) {
  var s = '';
  while (n > 0) { var m = (n - 1) % 26; s = String.fromCharCode(65 + m) + s; n = Math.floor((n - 1) / 26); }
  return s;
}

function engineIndex(field) {
  for (var i = 0; i < ENGINE_COLS.length; i++) if (ENGINE_COLS[i][0] === field) return i;
  return -1;
}

// ------------------------------------------------------------------ menu and triggers

function onOpen() {
  SpreadsheetApp.getUi().createMenu('Account Radar')
    .addItem('Import today\'s run', 'importTodaysRun')
    .addItem('Export to Radar now', 'exportToRadar')
    .addSeparator()
    .addItem('Approve Standard lane (stage 1 only)', 'approveStandardLane')
    .addSeparator()
    .addItem('Save Monday baseline', 'saveBaseline')
    .addItem('Set up tabs and triggers', 'setUp')
    .addToUi();
}

/**
 * Installable edit trigger (created by setUp, so it runs with the installer's rights). A simple onEdit would run as
 * her, and could not append to the protected Overrides tab. e.user is still the person who made the edit.
 */
function onSheetEdit(e) {
  if (!e || !e.range) return;
  var sheet = e.range.getSheet(), name = sheet.getName();
  var first = e.range.getRow(), last = first + e.range.getNumRows() - 1;
  var col0 = e.range.getColumn(), col1 = col0 + e.range.getNumColumns() - 1;
  var who = userEmail_(e);
  for (var row = Math.max(first, 2); row <= last; row++) {
    if (name === TAB.worklist) {
      var her0 = ENGINE_COLS.length + 1;
      if (col1 >= her0 && col0 <= her0 + 2) markWorklistRow_(sheet, row, who);
      if (col1 >= her0 + 3 && col0 <= her0 + 3) markDone_(sheet, row, who);
    } else if (name === TAB.monday) {
      if (row >= MONDAY.testFirst && row < MONDAY.testFirst + MONDAY.testRows && col1 >= 5 && col0 <= 7) markMondayRow_(sheet, row, who);
    } else if (name === TAB.time) {
      fillTimeRow_(sheet, row);
    } else if (name === TAB.check) {
      fillCheckRow_(sheet, row, col0);
    }
  }
}

function setUp() {
  var ss = SpreadsheetApp.getActive(), props = PropertiesService.getScriptProperties();
  if (!props.getProperty('RADAR_FOLDER_ID')) {
    var ui = SpreadsheetApp.getUi();
    var r = ui.prompt('Account Radar folder', 'Paste the Drive folder ID of the shared "Account Radar" folder ' +
                      '(the part of its URL after /folders/).', ui.ButtonSet.OK_CANCEL);
    if (r.getSelectedButton() !== ui.Button.OK || !r.getResponseText().trim()) return;
    props.setProperty('RADAR_FOLDER_ID', r.getResponseText().trim());
  }
  refuseIfPublic_();
  writeReadme_(ensureTab_(ss, TAB.readme));
  ensureHeader_(ensureTab_(ss, TAB.worklist), ENGINE_COLS.map(function (c) { return c[1]; }).concat(HER_COLS));
  var ov = ensureTab_(ss, TAB.overrides); ensureHeader_(ov, OVERRIDE_FIELDS);
  if (!ov.getProtections(SpreadsheetApp.ProtectionType.SHEET).length) {
    protectExcept_(ov, [4], 'Overrides: append-only audit log. Only the reason can be corrected.');
  }
  var dl = ensureTab_(ss, TAB.done); ensureHeader_(dl, DONE_FIELDS);
  if (!dl.getProtections(SpreadsheetApp.ProtectionType.SHEET).length) {
    lockDown_(dl.protect().setDescription('Done log: written when you tick Done on the Worklist.').setWarningOnly(false));
  }
  var ck = ensureTab_(ss, TAB.check); ensureHeader_(ck, CHECK_FIELDS); validateList_(ck.getRange(2, 4, 1000, 1), CHECK_OUTCOMES);
  var tl = ensureTab_(ss, TAB.time); ensureHeader_(tl, TIME_FIELDS); validateList_(tl.getRange(2, 2, 2000, 1), TIME_TYPES);
  var cf = ensureTab_(ss, TAB.config); ensureHeader_(cf, CONFIG_FIELDS);
  if (!cf.getProtections(SpreadsheetApp.ProtectionType.SHEET).length) {
    // She edits settings here, so a warning rather than a lock: every change is listed in the Daily summary.
    cf.protect().setDescription('Config: the morning run uses these values. Changes are listed in the Daily summary.').setWarningOnly(true);
  }
  var t50 = ensureTab_(ss, TAB.top50); ensureHeader_(t50, TOP50_FIELDS);
  if (!t50.getProtections(SpreadsheetApp.ProtectionType.SHEET).length) {
    t50.protect().setDescription('Top-50: the VP Finance\'s list. Change it only with her confirmation (confirmed_by, confirmed_on).').setWarningOnly(true);
  }
  setUpMonday_(ensureTab_(ss, TAB.monday));
  ensureTab_(ss, TAB.summary);
  var ba = ensureTab_(ss, TAB.batch); ensureHeader_(ba, BATCH_FIELDS);
  if (!ba.getProtections(SpreadsheetApp.ProtectionType.SHEET).length) {
    // Written by the menu item, which runs as her, so this is a warning rather than a lock.
    ba.protect().setDescription('Batch approvals: written by Account Radar > Approve Standard lane.').setWarningOnly(true);
  }
  var handlers = ScriptApp.getProjectTriggers().map(function (t) { return t.getHandlerFunction(); });
  if (handlers.indexOf('exportToRadar') < 0) ScriptApp.newTrigger('exportToRadar').timeBased().atHour(6).nearMinute(30).everyDays(1).create();
  if (handlers.indexOf('onSheetEdit') < 0) ScriptApp.newTrigger('onSheetEdit').forSpreadsheet(ss).onEdit().create();
  ss.toast('Tabs and the 06:30 export are set up. Next: Import today\'s run.', 'Account Radar', 8);
}

// ------------------------------------------------------------------ import

function importTodaysRun() {
  var ss = SpreadsheetApp.getActive(), ui = SpreadsheetApp.getUi();
  refuseIfPublic_();
  var out = subFolder_('out');
  var run = JSON.parse(readText_(out, 'run.json') || 'null');
  var dev = PropertiesService.getScriptProperties().getProperty('RADAR_DEV_ALLOW_OLD_RUN') === 'yes';
  var problem = importProblem(run, todayIso_(), dev);
  if (problem) { ui.alert('Import refused', problem, ui.ButtonSet.OK); return false; }
  var text = readText_(out, 'worklist_' + run.as_of + '.csv');
  if (text === null) { ui.alert('Import refused', 'worklist_' + run.as_of + '.csv is missing from out/.', ui.ButtonSet.OK); return false; }
  var rows = recordsFromGrid(Utilities.parseCsv(text));

  var ws = ensureTab_(ss, TAB.worklist);
  var pending = unloggedMarks_(ws);
  if (pending.length) {
    var ok = ui.alert('Unlogged marks', pending.length + ' row(s) have a mark that is not logged yet (' + pending.slice(0, 5).join(', ') +
                      '). Importing replaces the Worklist. Continue?', ui.ButtonSet.YES_NO);
    if (ok !== ui.Button.YES) return false;
  }
  var laneNames = run.lanes.map(function (l) { return l.name; });
  PropertiesService.getScriptProperties().setProperty('RADAR_LANE_NAMES', JSON.stringify(laneNames));
  PropertiesService.getScriptProperties().setProperty('RADAR_STAGE', String((run.stage && run.stage.effective) || 0));
  PropertiesService.getScriptProperties().setProperty('RADAR_RUN_AS_OF', run.as_of);
  writeWorklist_(ws, rows, laneNames);
  seedIfEmpty_(ss, TAB.config, CONFIG_FIELDS, out, 'config_in_use.csv');
  seedIfEmpty_(ss, TAB.top50, TOP50_FIELDS, out, 'top50_in_use.csv');
  writeSummary_(ensureTab_(ss, TAB.summary), run, rows, dev && run.as_of !== todayIso_());
  PropertiesService.getScriptProperties().setProperty('RADAR_LAST_IMPORT', run.as_of + ' ' + nowStamp_());
  ss.toast(rows.length + ' invoices imported, data as of ' + run.as_of + '.', 'Account Radar', 8);
  return true;
}

function writeWorklist_(ws, rows, laneNames) {
  var header = ENGINE_COLS.map(function (c) { return c[1]; }).concat(HER_COLS);
  ws.clear();
  ws.getRange(1, 1, 1, header.length).setValues([header]);
  var nEng = ENGINE_COLS.length;
  if (rows.length) {
    // Done stays ticked while the run says this step was done (from the Done log), so a sent reminder is not
    // sent again after the next import; it clears by itself when the row moves to its next step.
    var grid = rows.map(function (r) {
      var eng = ENGINE_COLS.map(function (c) { return engineCell(c[0], r[c[0]]); });
      var marked = r.override_verdict ? 'Logged ' + r.override_date + ' by ' + r.override_by : '';
      return eng.concat([safeCell(r.override_verdict), safeCell(r.override_lane), safeCell(r.override_reason), !!r.done_on, marked]);
    });
    ENGINE_COLS.forEach(function (c, i) {
      if (!NUMBER_FIELDS[c[0]]) ws.getRange(2, i + 1, rows.length, 1).setNumberFormat('@');
    });
    ws.getRange(2, nEng + 2, rows.length, 2).setNumberFormat('@');
    ws.getRange(2, nEng + 4, rows.length, 1).insertCheckboxes();   // before the values: it sets every box to unticked
    ws.getRange(2, 1, grid.length, header.length).setValues(grid);
    validateList_(ws.getRange(2, nEng + 1, rows.length, 1), VERDICTS);
    validateList_(ws.getRange(2, nEng + 2, rows.length, 1), laneNames);
  }
  ws.setFrozenRows(1);
  ws.setFrozenColumns(2);
  HIDDEN_FIELDS.forEach(function (f) { ws.hideColumns(engineIndex(f) + 1); });
  ws.getProtections(SpreadsheetApp.ProtectionType.RANGE).forEach(function (p) { p.remove(); });
  ws.getRange(1, 1, rows.length + 1, nEng).setBackground('#f3f4f6');
  lockDown_(ws.getRange(1, 1, rows.length + 1, nEng).protect()
    .setDescription('Worklist: engine columns. Change a lane with Agree / disagree, not here.').setWarningOnly(false));
}

function writeSummary_(sh, run, rows, devOld) {
  var lines = [['Daily summary', ''], ['Data as of', run.as_of], ['Run at', run.run_at], ['Morning runner', run.runner],
               ['Imported', nowStamp_()]];
  if (devOld) lines.push(['DEVELOPMENT', 'Old data allowed by RADAR_DEV_ALLOW_OLD_RUN. Never set this in production.']);
  var st = run.stage || { effective: 0, name: 'Shadow: Radar sends nothing' };
  lines.push(['Stage', st.effective + ': ' + st.name]);
  lines.push(['', ''], ['Lane', 'Invoices · amount']);
  var total = 0, n = 0;
  laneTotals(rows, run.lanes).forEach(function (t) { lines.push([t.name, t.n + ' · $' + Math.round(t.amount).toLocaleString('en-US')]); total += t.amount; n += t.n; });
  lines.push(['Total', n + ' · $' + Math.round(total).toLocaleString('en-US')], ['', '']);
  var rej = run.collections_overrides_rejected || [];
  lines.push(['Overrides not applied', rej.length ? rej.length + ': fix them in the Overrides tab' : 'none']);
  rej.forEach(function (o) { lines.push([o.invoice_id, (o.who || '?') + ', ' + (o.date || '?') + ': ' + o.problem]); });
  if (run.collections_overrides_archived) {
    lines.push(['Earlier marks kept, not applied', run.collections_overrides_archived + ': the invoice is no longer overdue (paid, credited or not due)']);
  }
  var wo = run.card_writeoffs || [];
  lines.push(['', ''], ['Card write-offs in 70 days', wo.length ? wo.length + ': each needs a decision before the automatic write-off' : 'none']);
  wo.forEach(function (w) {
    lines.push([w.invoice_id, w.customer + ', $' + Math.round(Number(w.amount)).toLocaleString('en-US') + ', ' + w.days_left +
                ' days left' + (w.over_limit ? ' (over $2,000: above the VP Finance\'s limit)' : '')]);
  });
  lines.push(['', ''], ['Config changes since the last run', (run.config_changes || []).length ? '' : 'none']);
  (run.config_changes || []).forEach(function (c) { lines.push(['', c]); });
  lines.push(['', ''], ['Warnings from the run', (run.warnings || []).length ? '' : 'none']);
  (run.warnings || []).forEach(function (w) { lines.push(['', w]); });
  sh.clear();
  sh.getRange(1, 1, lines.length, 2).setNumberFormat('@');
  sh.getRange(1, 1, lines.length, 2).setValues(lines.map(function (l) { return [safeCell(l[0]), safeCell(l[1])]; }));
}

function seedIfEmpty_(ss, tabName, fields, folder, fileName) {
  var sh = ensureTab_(ss, tabName);
  ensureHeader_(sh, fields);
  if (sh.getLastRow() > 1) return;
  var text = readText_(folder, fileName);
  if (text === null) return;
  var rows = recordsFromGrid(Utilities.parseCsv(text));
  if (!rows.length) return;
  sh.getRange(2, 1, rows.length, fields.length).setNumberFormat('@');
  sh.getRange(2, 1, rows.length, fields.length).setValues(rows.map(function (r) { return fields.map(function (f) { return safeCell(r[f]); }); }));
}

// ------------------------------------------------------------------ her marks

function markWorklistRow_(sheet, row, who) {
  var nEng = ENGINE_COLS.length;
  var v = sheet.getRange(row, 1, 1, nEng + HER_COLS.length).getDisplayValues()[0];
  var w = {}; ENGINE_COLS.forEach(function (c, i) { w[c[0]] = v[i]; });
  if (!w.invoice_id) return;
  var d = decideMark({ invoice_id: w.invoice_id, verdict: v[nEng], lane: v[nEng + 1], reason: v[nEng + 2], who: who,
                       date: todayIso_(), original_lane: w.rule_lane, original_rule: w.rule }, laneNames_());
  if (d.action === 'log') appendOverride_(d.row);
  sheet.getRange(row, nEng + 5).setValue(d.message);
  if (d.action === 'wait') SpreadsheetApp.getActive().toast(w.invoice_id + ': ' + d.message, 'Account Radar', 6);
}

/** She ticked or unticked Done: one line in the Done log with the step it was done for. */
function markDone_(sheet, row, who) {
  var nEng = ENGINE_COLS.length;
  var v = sheet.getRange(row, 1, 1, nEng + HER_COLS.length).getDisplayValues()[0];
  var w = {}; ENGINE_COLS.forEach(function (c, i) { w[c[0]] = v[i]; });
  if (!w.invoice_id) return;
  if (!who) {
    SpreadsheetApp.getActive().toast(w.invoice_id + ': your Google account could not be read. Done not logged; ask the Radar team.', 'Account Radar', 6);
    return;
  }
  var ticked = String(v[nEng + 3]).toUpperCase() === 'TRUE';
  appendRow_(TAB.done, DONE_FIELDS, doneRow(w, ticked, who, todayIso_()));
}

function markMondayRow_(sheet, row, who) {
  var v = sheet.getRange(row, 1, 1, MONDAY_TEST_COLS.length).getDisplayValues()[0];
  var iid = String(v[0]).trim();
  if (!iid) return;
  var w = worklistRow_(iid);
  if (!w) { sheet.getRange(row, 8).setValue('Not on today\'s worklist.'); return; }
  var d = decideMark({ invoice_id: iid, verdict: v[4], lane: v[5], reason: v[6], who: who, date: todayIso_(),
                       original_lane: w.rule_lane, original_rule: w.rule }, laneNames_());
  if (d.action === 'log') appendOverride_(d.row);
  sheet.getRange(row, 8).setValue(d.message);
}

function appendOverride_(row) {
  appendRow_(TAB.overrides, OVERRIDE_FIELDS, row);
}

function appendRow_(tab, fields, row) {
  var lock = LockService.getDocumentLock();
  lock.waitLock(10000);
  try {
    var sh = ensureTab_(SpreadsheetApp.getActive(), tab);
    ensureHeader_(sh, fields);
    var r = sh.getLastRow() + 1;
    sh.getRange(r, 1, 1, fields.length).setNumberFormat('@');
    sh.getRange(r, 1, 1, fields.length).setValues([fields.map(function (f) { return safeCell(row[f]); })]);
  } finally {
    lock.releaseLock();
  }
}

function fillTimeRow_(sheet, row) {
  var v = sheet.getRange(row, 1, 1, TIME_FIELDS.length).getDisplayValues()[0];
  if (!v[0] && (v[1] || v[2])) sheet.getRange(row, 1).setNumberFormat('@').setValue(todayIso_());
  var f = timeFlags(String(v[3]).trim() ? worklistRow_(String(v[3]).trim()) : null);
  sheet.getRange(row, 5, 1, 3).setValues([[f.top50, f.disputed, f.card]]);
}

function fillCheckRow_(sheet, row, col0) {
  if (col0 !== 1) return;
  var iid = String(sheet.getRange(row, 1).getDisplayValue()).trim();
  var w = iid ? worklistRow_(iid) : null;
  if (w && !sheet.getRange(row, 2).getDisplayValue()) sheet.getRange(row, 2).setValue(w.rule);
}

// ------------------------------------------------------------------ Monday tab

function setUpMonday_(sh) {
  if (sh.getLastRow() > 0) return;
  sh.getRange(1, 1).setValue('Monday: your baseline guess, before you look at the lanes. How do your 16 hours a week split?');
  sh.getRange(MONDAY.baselineHeader, 1, 1, 2).setValues([['Step', 'Hours a week (your guess)']]);
  sh.getRange(MONDAY.baselineFirst, 1, BASELINE_STEPS.length, 1).setValues(BASELINE_STEPS.map(function (s) { return [s]; }));
  var totalRow = MONDAY.baselineFirst + BASELINE_STEPS.length;
  sh.getRange(totalRow, 1, 1, 2).setValues([['Total (must be ' + BASELINE_TOTAL + ')',
    '=SUM(B' + MONDAY.baselineFirst + ':B' + (totalRow - 1) + ')']]);
  sh.getRange(totalRow + 1, 1).setValue('Saved');
  sh.getRange(MONDAY.testHeader - 1, 1).setValue('Five-invoice test: type five invoice IDs. Lane, rule and evidence appear; mark agree or disagree.');
  sh.getRange(MONDAY.testHeader, 1, 1, MONDAY_TEST_COLS.length).setValues([MONDAY_TEST_COLS]);
  var col = function (f) { return 'Worklist!' + columnLetter(engineIndex(f) + 1) + ':' + columnLetter(engineIndex(f) + 1); };
  for (var i = 0; i < MONDAY.testRows; i++) {
    var r = MONDAY.testFirst + i, look = function (f) {
      return '=IF($A' + r + '="","",IFERROR(INDEX(' + col(f) + ',MATCH($A' + r + ',Worklist!A:A,0)),"not on today\'s worklist"))';
    };
    sh.getRange(r, 2, 1, 3).setValues([[look('lane'), look('rule'), look('why')]]);
  }
  validateList_(sh.getRange(MONDAY.testFirst, 5, MONDAY.testRows, 1), VERDICTS);
}

function saveBaseline() {
  var sh = SpreadsheetApp.getActive().getSheetByName(TAB.monday), ui = SpreadsheetApp.getUi();
  var n = BASELINE_STEPS.length, totalRow = MONDAY.baselineFirst + n;
  var hours = sh.getRange(MONDAY.baselineFirst, 2, n, 1).getValues().map(function (r) { return Number(r[0]) || 0; });
  var total = hours.reduce(function (a, b) { return a + b; }, 0);
  if (Math.abs(total - BASELINE_TOTAL) > 0.01) {
    ui.alert('Not saved', 'The hours add up to ' + total + ', not ' + BASELINE_TOTAL + '.', ui.ButtonSet.OK);
    return false;
  }
  if (sh.getRange(totalRow + 1, 2).getDisplayValue()) { ui.alert('Already saved', 'The baseline is locked once saved.', ui.ButtonSet.OK); return false; }
  sh.getRange(totalRow + 1, 2).setNumberFormat('@').setValue(userEmail_(null) + ' ' + todayIso_());
  lockDown_(sh.getRange(MONDAY.baselineHeader, 1, n + 3, 2).protect().setDescription('Monday baseline: locked once saved.').setWarningOnly(false));
  return true;
}

function baselineRows_() {
  var sh = SpreadsheetApp.getActive().getSheetByName(TAB.monday);
  if (!sh) return [];
  var n = BASELINE_STEPS.length, saved = String(sh.getRange(MONDAY.baselineFirst + n + 1, 2).getDisplayValue());
  if (!saved) return [];
  var by = saved.split(' ')[0], on = saved.split(' ')[1] || '';
  return sh.getRange(MONDAY.baselineFirst, 1, n, 2).getDisplayValues()
    .map(function (r) { return { step: r[0], hours: r[1], saved_by: by, saved_on: on }; });
}

// ------------------------------------------------------------------ export (06:30 trigger and menu)

// ------------------------------------------------------------------ stage 1: one-click batch

/**
 * Stamps her name and the time on every Standard row of today's run, in the Batch approvals tab. Works only when the
 * imported run is at stage 1 or above, which needs the COO's recorded decision and approved templates. It sends
 * nothing: she still sends each reminder (the Gmail-draft connection is built last).
 */
function approveStandardLane() {
  var ss = SpreadsheetApp.getActive(), ui = SpreadsheetApp.getUi(), props = PropertiesService.getScriptProperties();
  var stage = Number(props.getProperty('RADAR_STAGE') || 0), asOf = props.getProperty('RADAR_RUN_AS_OF') || '';
  if (stage < 1) {
    ui.alert('Batch approval is off', 'Today\'s run is at stage ' + stage + '. Batch approval starts only after the COO ' +
             'decides on it and the reminder templates are approved; the Daily summary lists what is missing.', ui.ButtonSet.OK);
    return 0;
  }
  var who = Session.getActiveUser().getEmail();
  if (!who) { ui.alert('Batch approval refused', 'Google did not reveal your account, so the approval cannot be stamped.', ui.ButtonSet.OK); return 0; }
  var ws = ss.getSheetByName(TAB.worklist);
  if (!ws || ws.getLastRow() < 2) { ui.alert('Nothing to approve', 'Import today\'s run first.', ui.ButtonSet.OK); return 0; }
  var rows = ws.getRange(2, 1, ws.getLastRow() - 1, ENGINE_COLS.length).getDisplayValues().map(function (g) {
    var o = {}; ENGINE_COLS.forEach(function (c, j) { o[c[0]] = g[j]; }); return o;
  });
  var ba = ensureTab_(ss, TAB.batch); ensureHeader_(ba, BATCH_FIELDS);
  var todo = batchCandidates(rows, tabRecords_(ba, BATCH_FIELDS), asOf);
  if (!todo.length) { ui.alert('Nothing to approve', 'Every Standard row of the ' + asOf + ' run is already approved.', ui.ButtonSet.OK); return 0; }
  var total = todo.reduce(function (t, r) { return t + Number(r.amount || 0); }, 0);
  var ok = ui.alert('Approve the Standard lane', 'Approve ' + todo.length + ' Standard reminder(s), $' + Math.round(total).toLocaleString('en-US') +
                    ', from the ' + asOf + ' run? Your name and the time are recorded on each.', ui.ButtonSet.YES_NO);
  if (ok !== ui.Button.YES) return 0;
  var lock = LockService.getDocumentLock();
  lock.waitLock(10000);
  try {
    var at = nowStamp_(), r0 = ba.getLastRow() + 1;
    ba.getRange(r0, 1, todo.length, BATCH_FIELDS.length).setNumberFormat('@');
    ba.getRange(r0, 1, todo.length, BATCH_FIELDS.length).setValues(todo.map(function (r) {
      return [r.invoice_id, r.lane, r.rule, r.amount, who, at, asOf].map(safeCell);
    }));
  } finally { lock.releaseLock(); }
  ss.toast(todo.length + ' Standard row(s) approved by ' + who + '.', 'Account Radar', 8);
  return todo.length;
}

function exportToRadar() {
  var ss = SpreadsheetApp.getActive(), dest = subFolder_('from_sheet'), done = [];
  EXPORTS.forEach(function (x) {
    var sh = ss.getSheetByName(x[0]);
    if (!sh) return;
    writeText_(dest, x[1], toCsv(x[2], tabRecords_(sh, x[2])));
    done.push(x[1]);
  });
  var base = baselineRows_();
  if (base.length) { writeText_(dest, 'monday_baseline.csv', toCsv(BASELINE_FIELDS, base)); done.push('monday_baseline.csv'); }
  PropertiesService.getScriptProperties().setProperty('RADAR_LAST_EXPORT', nowStamp_());
  return done;
}

/** A tab's rows as objects, read as displayed text, keeping only the export columns and non-empty rows. */
function tabRecords_(sh, fields) {
  var last = sh.getLastRow(), width = sh.getLastColumn();
  if (last < 2) return [];
  var grid = sh.getRange(1, 1, last, width).getDisplayValues();
  return recordsFromGrid(grid).filter(function (r) { return fields.some(function (f) { return String(r[f] || '').trim(); }); });
}

// ------------------------------------------------------------------ Google glue

function todayIso_() {
  return Utilities.formatDate(new Date(), Session.getScriptTimeZone(), 'yyyy-MM-dd');
}

function nowStamp_() {
  return Utilities.formatDate(new Date(), Session.getScriptTimeZone(), 'yyyy-MM-dd HH:mm');
}

function userEmail_(e) {
  var u = e && e.user && e.user.getEmail ? e.user.getEmail() : '';
  return u || Session.getActiveUser().getEmail() || '';
}

function radarFolder_() {
  var id = PropertiesService.getScriptProperties().getProperty('RADAR_FOLDER_ID');
  if (!id) throw new Error('Run "Set up tabs and triggers" first: the Account Radar folder is not set.');
  return DriveApp.getFolderById(id);
}

function subFolder_(name) {
  var it = radarFolder_().getFoldersByName(name);
  if (!it.hasNext()) throw new Error('The Account Radar folder has no ' + name + '/ subfolder.');
  return it.next();
}

function readText_(folder, name) {
  var it = folder.getFilesByName(name);
  return it.hasNext() ? it.next().getBlob().getDataAsString('UTF-8') : null;
}

function writeText_(folder, name, text) {
  var it = folder.getFilesByName(name);
  if (it.hasNext()) it.next().setContent(text);
  else folder.createFile(name, text, MimeType.CSV);
}

/** The Sheet holds customer names and amounts: named people in Finance and the Radar team only. */
function refuseIfPublic_() {
  var problem = sharingProblem(DriveApp.getFileById(SpreadsheetApp.getActive().getId()).getSharingAccess(), DriveApp.Access);
  if (problem) throw new Error(problem);
}

/**
 * A new protection lets every editor of the Sheet edit, until editors are removed. Keep only the account that runs
 * the script (the installer, whose edit trigger writes the logs), as Google's own example does.
 */
function lockDown_(p) {
  var me = Session.getEffectiveUser();
  p.addEditor(me);
  p.removeEditors(p.getEditors().filter(function (u) { return u.getEmail() !== me.getEmail(); }));
  if (p.canDomainEdit()) p.setDomainEdit(false);
  return p;
}

function ensureTab_(ss, name) {
  return ss.getSheetByName(name) || ss.insertSheet(name);
}

function ensureHeader_(sh, header) {
  if (sh.getLastRow() === 0) {
    sh.getRange(1, 1, 1, header.length).setValues([header]);
    sh.setFrozenRows(1);
  }
}

function validateList_(range, values) {
  range.setDataValidation(SpreadsheetApp.newDataValidation().requireValueInList(values, true).setAllowInvalid(false).build());
}

/** Protect a whole tab except the given 1-based columns. */
function protectExcept_(sh, openCols, description) {
  var p = lockDown_(sh.protect().setDescription(description).setWarningOnly(false));
  p.setUnprotectedRanges(openCols.map(function (c) { return sh.getRange(2, c, 5000, 1); }));
}

function laneNames_() {
  return JSON.parse(PropertiesService.getScriptProperties().getProperty('RADAR_LANE_NAMES') || '[]');
}

function worklistRow_(invoiceId) {
  var ws = SpreadsheetApp.getActive().getSheetByName(TAB.worklist);
  if (!ws || ws.getLastRow() < 2) return null;
  var grid = ws.getRange(2, 1, ws.getLastRow() - 1, ENGINE_COLS.length).getDisplayValues();
  for (var i = 0; i < grid.length; i++) {
    if (grid[i][0] === invoiceId) { var o = {}; ENGINE_COLS.forEach(function (c, j) { o[c[0]] = grid[i][j]; }); return o; }
  }
  return null;
}

function unloggedMarks_(ws) {
  if (ws.getLastRow() < 2) return [];
  var nEng = ENGINE_COLS.length;
  return ws.getRange(2, 1, ws.getLastRow() - 1, nEng + HER_COLS.length).getDisplayValues()
    .filter(function (r) { return r[nEng] && r[nEng + 4].indexOf('Logged') !== 0; })
    .map(function (r) { return r[0]; });
}

function writeReadme_(sh) {
  var lines = [
    ['Account Radar: Collections Sheet'],
    ['Every morning the Radar run publishes a worklist. Click Account Radar > Import today\'s run to load it.'],
    ['Worklist tab: the grey columns come from the rules and are protected. Your columns are on the right:'],
    ['  Agree / disagree: mark only the rows you touch. A disagreement needs a reason, and Correct lane if the lane is wrong.'],
    ['  Each mark is logged in the Overrides tab with your Google account and the date. Tomorrow\'s run applies it beside what the rule said.'],
    ['  Done: tick it when you have done the Next action. It is logged in the Done log; tomorrow the box stays ticked while the step is the same, and "Done before" says when.'],
    ['  Also check: facts the other rules found on this invoice (a top-50 rank, an open ticket, an escalation on a closed ticket, a receipt of the same amount). Read it before you contact anyone.'],
    ['Check log: one line per Check case: invoice, minutes, outcome. The rule fills itself in.'],
    ['Time log: one line per touch: type and minutes, plus the invoice if there is one. Date and flags fill themselves in.'],
    ['Config: lane names, reminder and card days, the escalation phrases. Values are checked by the run; refused values are listed in Daily summary.'],
    ['Top-50: the VP Finance\'s list. She fills confirmed_by and confirmed_on.'],
    ['Monday: your baseline guess (locked once saved) and the five-invoice test.'],
    ['Batch approvals: only from stage 1, after the COO decides. Account Radar > Approve Standard lane stamps your name and the time on every Standard row. It sends nothing.'],
    ['At 06:30 these tabs are exported to the Account Radar folder for the next morning run. Export to Radar now does the same at any time.'],
    ['Sharing: named people in Finance and the Radar team only. Never "publish to web", "anyone with the link" or the whole company.'],
    ['Morning runbook (about 15 minutes): see radar/RUNBOOK.md. If an input is late, the runner messages the COO.']
  ];
  sh.clear();
  sh.getRange(1, 1, lines.length, 1).setValues(lines);
}
