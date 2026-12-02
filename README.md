# AI-project: Account Radar

Account Radar joins Ledgerline's existing exports (QuickBooks, HubSpot, Stripe, Zendesk, product usage) into one view of each customer. It turns that view into daily work lists. See [PITCH.md](PITCH.md) for the why and [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) for the build plan.

It is **read-only**: it writes nothing to HubSpot, Stripe, QuickBooks or Zendesk, and sends nothing.

## What is in the repo

| Path | What it is |
|---|---|
| `radar/run_daily.py` | The morning run. Reads the exports and writes every view to an `out/` folder. Standard library only. |
| `radar/worklist.py` | The collections worklist on its own, for the command line. The rules are in `radar/lib/collections_rules.py`. |
| `radar/sanitise_tickets.py` | Support's tool. It turns the Zendesk export into 160-character redacted snippets, plus markers for cited invoices and escalation phrases. Run it with `--config <Config tab export>` to use the AR Specialist's phrase list, or with `--selftest`. `--senders <file>` also writes the ticket sender list (no ticket text), only once the Head of Support approves it. |
| `radar/config/` | `defaults.csv` (lane names, reminder and card days, thresholds, escalation phrases, the monthly invoice count; the Sheet's Config tab overrides them), `time_assumptions.csv` (the hours model's assumed minutes) and message templates. |
| `radar/override_report.py`, `time_model.py`, `daily_update.py`, `shadow_week_report.py` | The shadow-week reports, each recomputed from the shared folder: overrides by rule and lane this week, the hours model, the COO's daily update draft, and the end-of-week page. `radar/check_report.py` reports the Check log on its own. |
| `radar/lib/` | The engine: loading, identity resolution, renewals, leads, data fixes, Customer 360, matcher, reports. |
| `radar/web/` | The Account Radar web app (Flask). It runs on your own computer only. |
| `radar/sheets/` | The AR Specialist's Collections Google Sheet: Apps Script `collections.gs` and its manifest. Installed by hand; see `radar/RUNBOOK.md`. |
| `radar/RUNBOOK.md` | The 15-minute morning routine, and how to set up the Sheet once. |
| `radar/launchers/` | Double-click launchers for Mac (`.command`) and Windows (`.bat`). |
| `radar/tests/` | Unit, golden and acceptance tests. |
| `ledgerline-data-room/` | The development data (as of 31 Oct 2026). Read-only. |

## Run it locally: step by step

These steps run the app on the data room, the development data as of 31 October 2026.

### 1. Check you have Python 3.10 or newer

```bash
python3 --version
```

On Windows use `python --version`. If Python is missing, install it from python.org.

### 2. Get the code and open the project folder

```bash
git clone <this repository's URL> AI-project
cd AI-project
```

Skip the clone if you already have the folder. All later commands are run from this folder.

### 3. Create a virtual environment and install Flask

Flask is the only dependency, and only the web app uses it.

Mac or Linux:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (PowerShell):
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 4. Produce a run from the data room

```bash
python radar/run_daily.py --dev
```

This does three things:
- It plays Support's part: it runs `radar/sanitise_tickets.py` on the data-room tickets and writes `radar/out/drive/in/tickets_sanitised.csv`. Radar never reads the full ticket text itself.
- It computes all five views and writes them to `radar/out/drive/out/`. This folder is gitignored, because it holds customer data.
- It prints a summary, including how many of the pitch's figures it reproduced.

Two warnings are expected on the data room:
- **"Exports are as of 2026-10-31, not today."** The data room is a fixed snapshot. `--dev` allows the old date. Without it, the run stops.
- **"Top-50 list not yet confirmed by VP Finance."** This is true until she confirms it.

### 5. Start the web app

```bash
python -m radar.web --dev
```

Your browser opens at **http://127.0.0.1:8050/**. The app listens on your own computer only, never on the network. Press `Ctrl+C` in the terminal to stop it.

Options:
- `--port 8060` uses another port.
- `--no-browser` stops it opening a browser tab.
- `--runner` adds the "Run today's update" button, which re-runs step 4 from the browser. It is for the person who does the morning run.

### 6. Tell it who you are

On first launch the app asks for your name and role. They are stored on your computer only, in `~/.account_radar/profile.json`, and stamp every override or confirmation you make.

Use an account manager's name exactly as it appears in HubSpot, for example `Nadia Upton`. The home page then shows that person's renewals at risk, overdue invoices and leads.

### 7. Look around

| Page | URL | What to try |
|---|---|---|
| Home | `/` | Search for `HUME`: the payer-name alias puts Hume Consulting first, followed by the other customers with "Hume" in their names. A search that matches one customer only, such as `C1210`, opens it directly. |
| Customer 360 | `/customer/C1264` | Westbrook: health badge with reasons, seat-use sparkline, the Hold invoice and the ticket that cites it. |
| Collections | `/collections` | 54 overdue invoices in their lanes, with rule, evidence, write-off countdowns and who to tell first. "Also check" shows facts other rules found on the row (a top-50 rank, an open ticket, an escalation on a closed ticket, a receipt of the same amount). Below the table: the card write-offs due in the next 70 days and the receipts waiting to be applied. Filter by account manager. Read-only: collections overrides and Done ticks are entered in the Google Sheet and show here after the next run. |
| Renewals | `/renewals` | 123 renewals in the next 120 days, ranked by risk. Use the "Expansion" filter to see the 19 accounts using every seat. |
| Leads | `/leads` | The last 30 days of leads in three lanes. Override a lane with a reason; it applies from the next run. |
| Data fixes | `/fixes` | Stale billing contacts, name mismatches and consistency checks. Confirm or reject each one, or download the list as CSV. A name that would point at more than one customer carries a warning and is never used as an alias; a fix that one person confirmed and another rejected shows as "disputed". |
| Reports | `/reports` | The pitch's figures against this run, the daily update draft (with plain text to copy), this week's overrides by rule, Check closure, the hours model and model back-tests. |
| End of week | `/reports/week` | The COO's one page: measured hours against the 16, override rate by lane, how the Check cases closed, and the two decisions. Print it from the browser. |

Shortcuts: press `/` or `Ctrl+K` (`Cmd+K` on a Mac) to search from any page. The moon icon in the top bar switches between light and dark themes, and "Density" makes tables more compact. Both settings are remembered on your computer. On Collections and Leads, "Evidence" or "Details" opens the full text of a row in a side panel.

### 8. Run the tests

```bash
python -m unittest discover radar/tests
```

This takes a few seconds. Without Flask installed, the web tests are skipped. Without Node.js, the Sheet tests are skipped: they run the Apps Script against fake Google services. The engine tests always run.

## Where things are written

Everything goes under one "Account Radar" folder (`--home`). For development this is `radar/out/drive/`. In production it is the shared Google Drive folder.

| Folder | Written by | Contents |
|---|---|---|
| `in/` | Support | `tickets_sanitised.csv`, the sanitised ticket export; `ticket_senders.csv` once approved |
| `out/` | The morning run (one writer) | One CSV per view, `run.json`, a dated worklist snapshot (the week's override report reads them), `daily_update.txt` and `shadow_week_report.txt` |
| `from_sheet/` | The Collections Google Sheet | `overrides.csv`, `done_log.csv`, `check_log.csv`, `time_log.csv`, `config.csv`, `top50.csv`, `monday_baseline.csv`, `batch_approvals.csv` (stage 1 only) |
| `from_app/` | Each person's web app | `lead_overrides_<name>.csv` and `fix_confirmations_<name>.csv`, one file per person |

The next morning's run reads `from_sheet/` and `from_app/`. On a `--dev` run only, a file missing from `from_sheet/` is replaced by the repo's development copy in `radar/` (`top50.csv`, `overrides.csv`, `check_log.csv`). In production a missing export is never replaced by test data: a missing Top-50 list stops the run, and a missing Overrides, Config or Done log export is a warning in the Daily summary.

## Stages: batch approval and auto-send

Radar starts at stage 0 and sends nothing. Batch approval (stage 1) and auto-send (stage 2) are separate COO decisions.
- After a decision, the Radar team records it in the Sheet's Config tab: `collections_stage`, plus the decision's `stage1_decided_by` and `stage1_decided_on` (or the stage 2 equivalents).
- The run holds the stage back while any condition fails, and `/reports#stages` lists the conditions.
- The send connection itself is not built. It is an external integration, done last.

On the data room, `python radar/run_daily.py --dev --dev-senders` also plays Support's part for the ticket sender list.

## Production use (after the shadow-week setup)

1. **Shared folder.** Drive for desktop syncs the "Account Radar" folder to each user's computer. Write its local path once into `~/.account_radar/home`, or set `RADAR_HOME`.
2. **Morning runner.** Collect the sanitised ticket file from Support's named person into `in/`. Then click "Run today's update" in the app started with `--runner`, or run:
   ```bash
   python radar/run_daily.py --data <folder with today's exports> --runner "<your name>"
   ```
   If the exports are not from today, the run stops and publishes nothing. Message the COO the same day.
   The run also checks each export's newest record against the AR date. Payments or tickets more than 3 days behind (leads 3, usage 31) are a warning; more than 7 days behind (leads 14, usage 62) stop the run, because a stale file hides new disputes and payments. `--allow-stale` publishes anyway, with the warning.
3. **Everyone else.** Double-click `radar/launchers/Account Radar.command` (Mac) or `Account Radar.bat` (Windows). The first start installs Flask into `.venv`.
4. **Top-50.** If the list is missing, `python radar/run_daily.py --data <exports> --propose-top50` drafts a proposal for the VP Finance. The proposal is never used automatically.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `ModuleNotFoundError: No module named 'flask'` | The virtual environment is not active. Re-run the activate command in step 3. |
| Pages look unstyled, or a page shows "Internal Server Error", after the code was updated | The app is still running the old code. Stop it with `Ctrl+C` and start it again. |
| The page says "No run found in the out/ folder yet." | Run step 4 first, or check that `--home` points at the right folder. |
| Red banner: "not today's data" | Expected on the data room. In production, contact the morning runner. |
| `RUN STOPPED: ... not sanitiser output` | The ticket file is the raw Zendesk export. Radar only accepts Support's sanitised file. |
| `RUN STOPPED: The tickets export looks stale` | One export is days behind the others. Pull it again. `--allow-stale` publishes anyway, with a warning. |
| Warning: "made by sanitiser version 2.0" | Support is on the old sanitiser. Version 2.1 keeps ordinary words ("account owner"), stops customers typing a marker, and uses the new phrase list. Ask Support to update `radar/sanitise_tickets.py`. |
| `RUN STOPPED: payments.csv: received_date: 1 row(s) not YYYY-MM-DD ...` | An export has a value that does not parse: a date in another format, or text in a number column. The message names the file, the column and the first line. Export it again, without editing it in a spreadsheet. |
| `Address already in use` | Another copy is running. Close it, or use `--port 8060`. |
