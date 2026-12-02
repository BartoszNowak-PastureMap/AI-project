// Runs radar/sheets/collections.gs in Node with fake Google services, for radar/tests/test_sheet.py.
// Drive is backed by a real folder, so the Sheet's exports can be read by the real morning run.
// Usage: node sheet_harness.js '<plan JSON>'  ->  prints the resulting state as JSON.
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const plan = JSON.parse(process.argv[2]);
const GS = path.join(__dirname, '..', 'sheets', 'collections.gs');
const log = { alerts: [], toasts: [], triggers: [], errors: [] };

// ---------------------------------------------------------------- Sheets
// A cell holds {v, f} where f is a formula. Like Sheets: a string set with a leading apostrophe is stored as text
// without it; an unprefixed string starting with "=" becomes a formula.
function cellFrom(x) {
  if (typeof x === 'string' && x.startsWith("'")) return { v: x.slice(1) };
  if (typeof x === 'string' && x.startsWith('=')) return { v: '', f: x };
  return { v: x === undefined ? '' : x };
}
function display(c) {
  if (!c) return '';
  if (c.f) return '#FORMULA';
  if (c.v === true) return 'TRUE';
  if (c.v === false) return 'FALSE';
  return c.v === null || c.v === undefined ? '' : String(c.v);
}

// Like Sheets: a new protection starts with the Sheet's editors (so it protects nothing) until editors are removed.
// The owner and the account running the script cannot be removed.
const SHEET_EDITORS = ['owner@example.com', 'priya@example.com', 'someone-else@example.com'];
const user = e => ({ getEmail: () => e });
class Protection {
  constructor(sheet, type) {
    this.sheet = sheet; this.type = type; this.description = ''; this.warningOnly = null; this.open = [];
    this.editors = SHEET_EDITORS.slice(); this.domainEdit = true;
  }
  getEditors() { return this.editors.map(user); }
  addEditor(u) { const e = typeof u === 'string' ? u : u.getEmail(); if (this.editors.indexOf(e) < 0) this.editors.push(e); return this; }
  removeEditors(list) {
    const gone = list.map(u => (typeof u === 'string' ? u : u.getEmail()));
    this.editors = this.editors.filter(e => gone.indexOf(e) < 0 || e === 'owner@example.com' || e === effectiveUser());
    return this;
  }
  canDomainEdit() { return this.domainEdit; }
  setDomainEdit(b) { this.domainEdit = b; return this; }
  setDescription(d) { this.description = d; return this; }
  setWarningOnly(w) { this.warningOnly = w; return this; }
  setUnprotectedRanges(r) { this.open = r; return this; }
  remove() { this.sheet.protections = this.sheet.protections.filter(p => p !== this); }
}

class Range {
  constructor(sheet, r, c, nr, nc) { Object.assign(this, { sheet, r, c, nr: nr || 1, nc: nc || 1 }); }
  getSheet() { return this.sheet; }
  getRow() { return this.r; }
  getColumn() { return this.c; }
  getNumRows() { return this.nr; }
  getNumColumns() { return this.nc; }
  grid(fn) {
    const out = [];
    for (let i = 0; i < this.nr; i++) {
      const row = [];
      for (let j = 0; j < this.nc; j++) row.push(fn(this.sheet.get(this.r + i, this.c + j)));
      out.push(row);
    }
    return out;
  }
  getValues() { return this.grid(c => (c ? (c.f ? '' : c.v) : '')); }
  getDisplayValues() { return this.grid(display); }
  getValue() { return this.getValues()[0][0]; }
  getDisplayValue() { return this.getDisplayValues()[0][0]; }
  setValues(g) {
    if (g.length !== this.nr || g.some(r => r.length !== this.nc)) throw new Error(`setValues: ${g.length}x${g[0] && g[0].length} into ${this.nr}x${this.nc}`);
    g.forEach((row, i) => row.forEach((x, j) => this.sheet.set(this.r + i, this.c + j, cellFrom(x))));
    return this;
  }
  setValue(x) { return this.setValues([[x]]); }
  setNumberFormat() { return this; }
  setBackground() { return this; }
  setDataValidation(v) { this.sheet.validations.push({ r: this.r, c: this.c, nr: this.nr, values: v.values }); return this; }
  insertCheckboxes() { for (let i = 0; i < this.nr; i++) this.sheet.set(this.r + i, this.c, { v: false }); return this; }
  protect() { const p = new Protection(this.sheet, 'RANGE'); p.range = [this.r, this.c, this.nr, this.nc]; this.sheet.protections.push(p); return p; }
}

class Sheet {
  constructor(name) { this.name = name; this.cells = new Map(); this.protections = []; this.validations = []; this.frozen = [0, 0]; this.hidden = []; }
  key(r, c) { return r + ':' + c; }
  get(r, c) { return this.cells.get(this.key(r, c)); }
  set(r, c, v) { if (v.v === '' && !v.f) this.cells.delete(this.key(r, c)); else this.cells.set(this.key(r, c), v); }
  getName() { return this.name; }
  getRange(r, c, nr, nc) { return new Range(this, r, c, nr, nc); }
  getLastRow() { let m = 0; for (const k of this.cells.keys()) m = Math.max(m, +k.split(':')[0]); return m; }
  getLastColumn() { let m = 0; for (const k of this.cells.keys()) m = Math.max(m, +k.split(':')[1]); return m; }
  clear() { this.cells.clear(); this.validations = []; return this; }   // like Sheets, protections survive clear()
  setFrozenRows(n) { this.frozen[0] = n; }
  setFrozenColumns(n) { this.frozen[1] = n; }
  hideColumns(c) { this.hidden.push(c); }
  protect() { const p = new Protection(this, 'SHEET'); this.protections.push(p); return p; }
  getProtections(type) { return this.protections.filter(p => p.type === type); }
  displayGrid() {
    const out = [];
    for (let r = 1; r <= this.getLastRow(); r++) out.push(this.getRange(r, 1, 1, Math.max(1, this.getLastColumn())).getDisplayValues()[0]);
    return out;
  }
  formulas() { const out = []; for (const [k, c] of this.cells) if (c.f) out.push([k, c.f]); return out; }
}

const ss = {
  sheets: [],
  getId() { return 'sheet-id'; },
  getSheetByName(n) { return this.sheets.find(s => s.name === n) || null; },
  insertSheet(n) { const s = new Sheet(n); this.sheets.push(s); return s; },
  toast(msg) { log.toasts.push(msg); },
};

const ui = {
  ButtonSet: { OK: 'OK', OK_CANCEL: 'OK_CANCEL', YES_NO: 'YES_NO' },
  Button: { OK: 'OK', YES: 'YES', NO: 'NO', CANCEL: 'CANCEL' },
  alert(title, msg, buttons) { log.alerts.push(title + ': ' + (msg || '')); return buttons === 'YES_NO' ? (plan.alertAnswer || 'YES') : 'OK'; },
  prompt() { return { getSelectedButton: () => 'OK', getResponseText: () => plan.home }; },
  createMenu() { const m = { addItem: () => m, addSeparator: () => m, addToUi: () => m }; return m; },
};

const SpreadsheetApp = {
  getActive: () => ss,
  getUi: () => ui,
  ProtectionType: { RANGE: 'RANGE', SHEET: 'SHEET' },
  newDataValidation() {
    const b = { values: null, requireValueInList(v) { b.values = v; return b; }, setAllowInvalid() { return b; }, build() { return { values: b.values }; } };
    return b;
  },
};

// ---------------------------------------------------------------- Drive, backed by plan.home
function iter(list) { let i = 0; return { hasNext: () => i < list.length, next: () => list[i++] }; }
class File {
  constructor(p) { this.p = p; }
  getBlob() { return { getDataAsString: () => fs.readFileSync(this.p, 'utf8') }; }
  setContent(t) { fs.writeFileSync(this.p, t); return this; }
}
class Folder {
  constructor(p) { this.p = p; }
  getFoldersByName(n) { const p = path.join(this.p, n); return iter(fs.existsSync(p) && fs.statSync(p).isDirectory() ? [new Folder(p)] : []); }
  getFilesByName(n) { const p = path.join(this.p, n); return iter(fs.existsSync(p) && fs.statSync(p).isFile() ? [new File(p)] : []); }
  createFile(n, t) { fs.writeFileSync(path.join(this.p, n), t); return new File(path.join(this.p, n)); }
}
const DriveApp = {
  Access: { ANYONE: 'ANYONE', ANYONE_WITH_LINK: 'ANYONE_WITH_LINK', DOMAIN: 'DOMAIN', DOMAIN_WITH_LINK: 'DOMAIN_WITH_LINK',
            PRIVATE: 'PRIVATE' },
  getFolderById: id => new Folder(id),
  getFileById: () => ({ getSharingAccess: () => plan.sharing || 'PRIVATE' }),
};

// ---------------------------------------------------------------- the rest
function parseCsv(text) {
  const rows = []; let row = [], f = '', q = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (q) {
      if (ch === '"' && text[i + 1] === '"') { f += '"'; i++; } else if (ch === '"') q = false; else f += ch;
    } else if (ch === '"') q = true;
    else if (ch === ',') { row.push(f); f = ''; }
    else if (ch === '\n' || ch === '\r') { if (ch === '\r' && text[i + 1] === '\n') i++; row.push(f); rows.push(row); row = []; f = ''; }
    else f += ch;
  }
  if (f !== '' || row.length) { row.push(f); rows.push(row); }
  return rows;
}
function effectiveUser() { return plan.effectiveUser || 'installer@example.com'; }
const props = new Map(Object.entries(Object.assign({ RADAR_FOLDER_ID: plan.home }, plan.properties || {})));
const triggers = [];
const context = {
  SpreadsheetApp, DriveApp, MimeType: { CSV: 'text/csv' },
  Utilities: { parseCsv, formatDate: (d, tz, fmt) => (fmt.indexOf('HH') >= 0 ? plan.today + ' 06:30' : plan.today) },
  Session: { getScriptTimeZone: () => 'UTC', getActiveUser: () => ({ getEmail: () => plan.activeUser || '' }),
             getEffectiveUser: () => user(effectiveUser()) },
  PropertiesService: { getScriptProperties: () => ({ getProperty: k => (props.has(k) ? props.get(k) : null), setProperty: (k, v) => props.set(k, v) }) },
  LockService: { getDocumentLock: () => ({ waitLock() {}, releaseLock() {} }) },
  ScriptApp: {
    getProjectTriggers: () => triggers.map(h => ({ getHandlerFunction: () => h })),
    newTrigger(h) {
      const t = { timeBased: () => t, atHour: () => t, nearMinute: () => t, everyDays: () => t, forSpreadsheet: () => t, onEdit: () => t,
                  create: () => { triggers.push(h); log.triggers.push(h); } };
      return t;
    },
  },
  console,
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(GS, 'utf8'), context, { filename: 'collections.gs' });

// ---------------------------------------------------------------- run the plan
function columnOf(sheet, name, headerRow) {
  const head = sheet.getRange(headerRow || 1, 1, 1, sheet.getLastColumn()).getDisplayValues()[0];
  const i = head.indexOf(name);
  if (i < 0) throw new Error(`no column "${name}" in ${sheet.name}: ${head.join(' | ')}`);
  return i + 1;
}
function rowOf(sheet, invoice) {
  const ids = sheet.getRange(1, 1, sheet.getLastRow(), 1).getDisplayValues().map(r => r[0]);
  const i = ids.indexOf(invoice);
  if (i < 0) throw new Error(`no row for ${invoice} in ${sheet.name}`);
  return i + 1;
}

const results = [];
for (const step of plan.steps) {
  try {
    if (step.call) {
      results.push({ call: step.call, value: context[step.call].apply(null, step.args || []) });
    } else if (step.eval) {
      results.push({ eval: step.eval, value: vm.runInContext(step.eval, context) });
    } else if (step.edit || step.put) {
      const e = step.edit || step.put;
      const sheet = ss.getSheetByName(e.tab);
      const row = e.row || rowOf(sheet, e.invoice);
      const col = e.col || columnOf(sheet, e.column, e.headerRow);
      sheet.getRange(row, col).setValue(e.value);
      if (step.edit) context.onSheetEdit({ range: sheet.getRange(row, col), user: { getEmail: () => e.user || '' } });
      results.push({ edit: [e.tab, row, col] });
    }
  } catch (err) {
    log.errors.push((step.call || step.eval || 'edit') + ': ' + err.message);
    results.push({ error: err.message });
  }
}

const tabs = {}, formulas = {}, protections = {}, validations = {};
for (const s of ss.sheets) {
  tabs[s.name] = s.displayGrid();
  formulas[s.name] = s.formulas();
  protections[s.name] = s.protections.map(p => ({ type: p.type, description: p.description, warningOnly: p.warningOnly, range: p.range || null, open: p.open.length,
                                                  editors: p.editors.slice().sort(), domainEdit: p.domainEdit }));
  validations[s.name] = s.validations;
}
process.stdout.write(JSON.stringify({ results, tabs, formulas, protections, validations, properties: Object.fromEntries(props), ...log }));
