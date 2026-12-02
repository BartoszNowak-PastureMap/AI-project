# Account Radar runbook

For the morning runner and the Radar team. The AR Specialist only needs the README tab in her Sheet.

## Every morning (about 15 minutes)

1. **Pull the exports** from QuickBooks, HubSpot, Stripe, Zendesk and the product admin panel into today's export folder, in the data-room layout.
2. **Collect the sanitised ticket file** from Support's named person. Put it in `Account Radar/in/tickets_sanitised.csv`. Never use the raw Zendesk export: the run refuses it.
3. **Run today's update.** Either click "Run today's update" in the web app started with `--runner`, or run:
   ```bash
   python3 radar/run_daily.py --data <today's export folder> --runner "<your name>"
   ```
   The run reads yesterday's Sheet export from `from_sheet/` and everyone's web-app decisions from `from_app/`, then publishes to `out/`.
4. **Import in the Sheet.** Open the Collections Sheet and click Account Radar > Import today's run. Then check the Daily summary tab for:
   - overrides that were not applied
   - card write-offs in the next 70 days
   - config changes
   - warnings

5. **Send the daily update.** Open `/reports` in the web app (or `out/daily_update.txt`). Read the draft, edit it, and send it to the COO yourself. It leads with what the tool got wrong; keep that order. Radar sends nothing.

**At the end of the shadow week,** open `/reports/week`, check the "Still missing" box is empty or explained, and print it or save it as a PDF for the COO. `python3 radar/shadow_week_report.py` prints the same page as text.

**If an input is late or the run stops,** nothing is published, and the Sheet keeps refusing to import an old run. Message the COO the same day with what is missing.

| Message | What to do |
|---|---|
| `RUN STOPPED: Exports are as of …, not today` | The exports are stale. Pull them again, or tell the COO. |
| `RUN STOPPED: The <payments/tickets/leads/product usage> export looks stale` | That export is days behind the AR export. Pull it again. If it cannot be fixed today, `--allow-stale` publishes with a warning; tell the COO. |
| Warning: "The Sheet's export … is missing from from_sheet/" | The 06:30 export did not run. Click Export to Radar now in the Sheet, then run again. |
| Warning: "made by sanitiser version …" | Support is on an old sanitiser. Ask them to use `radar/sanitise_tickets.py` version 2.1. |
| Warning: "Confirmed name … is not used" | Sales Ops confirmed a name that would also match another customer. Nothing to do today; the Radar team reviews it. |
| `RUN STOPPED: … not sanitiser output` | You were given the raw ticket export. Ask Support for the sanitised file. |
| `RUN STOPPED: <file>: <column>: ... not YYYY-MM-DD` (or `not a number`) | An export has a damaged value on the line named. Pull that export again. Opening and saving it in a spreadsheet often changes date formats. |
| `RUN STOPPED: the top-50 list is missing` | The Top-50 tab has not been exported yet. Click Export to Radar now in the Sheet, then run again. |
| Sheet: "Import refused … not today" | Run step 3 first. The Sheet only imports today's run. |
| Sheet: "shared with anyone who has the link" or "with everyone in the company" | Change the Sheet's sharing to named people only, then import again. |
| Daily summary lists "Overrides not applied" | Ask the AR Specialist to fix those rows in the Overrides tab, for example by adding a missing reason. |

## The Sheet, once (Radar team)

1. **Create the Sheet.**
   - Create a Google Sheet called "Account Radar: Collections" in the Finance shared drive.
   - Share it with named people in Finance and the Radar team only. Never "anyone with the link", and never "publish to web".
2. **Add the script.**
   - Go to Extensions > Apps Script.
   - Replace `Code.gs` with the contents of `radar/sheets/collections.gs`.
   - Turn on "Show appsscript.json" in Project Settings, and paste `radar/sheets/appsscript.json`.
   - Set `timeZone` to the company's time zone. "Today" and the 06:30 export use it.
3. **Run setUp.** Reload the Sheet and click Account Radar > Set up tabs and triggers.
   - Paste the Drive folder ID of the shared "Account Radar" folder (the part of its URL after `/folders/`).
   - Authorise the script.
   - It creates the tabs and installs two triggers:
     - the edit trigger that logs her marks
     - the daily 06:30 export to `from_sheet/`
   - The triggers run with the rights of whoever ran setUp. Run it from a Radar team account that stays in the company.
4. **Seed the Config and Top-50 tabs.** (If the Config tab was seeded before 2 December 2026, add two rows by hand: `monthly_invoice_count` and `shadow_week_start`, both blank.) Run one import. The Config and Top-50 tabs are filled from `out/config_in_use.csv` and `out/top50_in_use.csv`, but only while they are empty.
   - The VP Finance confirms the top-50 list by filling `confirmed_by` and `confirmed_on`.
   - When the VP Finance sends the QuickBooks invoice count, put it in the Config tab's `monthly_invoice_count`. Put the shadow week's Monday in `shadow_week_start`.
5. **Check the protections.** In Data > Protect sheets and ranges:
   - The Worklist's engine columns, the Overrides tab (all but the reason column) and the Done log list only the account that ran setUp (and the Sheet's owner) as editors. The script removes everyone else, because a new protection otherwise lets every editor through.
   - The Config and Top-50 tabs show a warning before an edit. They are not locked: she edits Config, and the VP Finance confirms the Top-50 list.
   - The AR Specialist edits only her own columns.

**Done ticks.** When she ticks Done on a Worklist row, the edit trigger appends a line to the Done log (invoice, the step it was done for, who, date). The next run reads it: the box stays ticked while the row is on the same step, "Done before" says when, and a Standard row says when the next reminder is due. When the row moves to its next step, the box clears.

**Who stamps a mark.** The edit trigger records the Google account of the person who edited the cell. If Google does not reveal it (for example, an account outside the company's Workspace), the mark is not logged, and the Logged column says why.

**Development only.** The script property `RADAR_DEV_ALLOW_OLD_RUN = yes` lets the Sheet import the data room's 31 October run. The Daily summary then shows a DEVELOPMENT line. Never set it in the production Sheet.

## When the COO decides on a stage (Radar team)

1. **Approve the templates.** The VP Finance approves the templates the stage uses. For each one, edit its file in `radar/config/templates/`: set `status: approved`, `approved_by` and `approved_on`.
2. **Record the decision.** In the Sheet's Config tab, set `collections_stage` and the decision's `stage1_decided_by` and `stage1_decided_on`. Auto-send is a separate decision: it needs `stage2_decided_by`, `stage2_decided_on` and `account_managers_told_on`, and four weeks under 5% overrides.
3. **Check the stage.** The next run either moves to the new stage or says why not, in the Daily summary and `/reports#stages`. Log any complaint about a collections message in `collections_complaints`; one complaint holds auto-send.
4. **Approve in the Sheet (stage 1).** The AR Specialist clicks Account Radar > Approve Standard lane after the import. It records her approval and sends nothing.

## Updating to the review fixes (December 2026, once)

1. **Support:** use `radar/sanitise_tickets.py` version 2.1 from today. The run warns while the ticket file is from an older version.
2. **Config tab:** if its `escalation_phrases` row still holds the old list, clear the value (the run then uses the new default) or paste the new list from `radar/config/defaults.csv`. Until then the run uses the new default and says so in the Daily summary. Add three rows: `risk_escalation` (3), `nps_max_age_days` (183) and `escalation_lookback_days` (180), or leave them out to use the defaults.
3. **Sheet script:** replace `Code.gs` with the new `radar/sheets/collections.gs`, then click Set up tabs and triggers once. It adds the Done log tab and its export, and tightens the protections. The Worklist protection is rebuilt at every import; the Overrides one is not, so delete it in Data > Protect sheets and ranges before running setUp, and setUp recreates it locked.

**Ticket sender list.** Only after the Head of Support approves it, Support adds `--senders ticket_senders.csv` to the sanitiser command and puts the file in `in/` with the ticket file.

## What moves where

| From | To | When | Written by |
|---|---|---|---|
| Today's exports and `in/tickets_sanitised.csv` | `out/` (worklist, views, `run.json`, `worklist_<date>.csv`, config and top-50 seeds) | Step 3 | The morning run (one writer) |
| `out/worklist_<date>.csv` | Sheet: Worklist and Daily summary | Step 4 | Import today's run |
| Sheet: her marks | Sheet: Overrides tab | As she edits | Edit trigger |
| Sheet: her Done ticks | Sheet: Done log tab | As she edits | Edit trigger |
| Sheet: Overrides, Done log, Check log, Time log, Config, Top-50, Monday baseline | `from_sheet/*.csv` | 06:30 daily, or Export to Radar now | The Sheet |
| `from_sheet/`, `from_app/` | The next morning's run | Step 3 | |

Marks made after the 06:30 export reach the run a day later, unless someone clicks Export to Radar now before step 3. On busy days, export just before running.
