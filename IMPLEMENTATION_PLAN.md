# Account Radar: implementation plan

This plan turns `PITCH.md` into build work. Every requirement in the pitch maps to a work package and a test (section 8). The data room is the development fixture. In the shadow week the same code reads the daily exports instead.

**The main deliverable is the Account Radar web app.** It is a Flask app that each person runs on their own machine (section 3a). It shows all five views, and it is how everyone works with Radar: account managers, the SDR, Sales Ops, Finance leadership and the COO. The one exception is the AR Specialist. She keeps a Google Sheet that is fed from the same run, because the agreed shadow-week protocol makes the Sheet her interface.

## 1. Where we start

**Already built, and checked on 2 December 2026:**
- `radar/worklist.py` reproduces the pitch's lane table exactly: 54 overdue invoices, $633,245, and the same count and dollars in every lane.
- `radar/sanitise_tickets.py --selftest` passes.
- `radar/check_report.py` exists. `radar/check_log.csv` and `radar/overrides.csv` exist but are empty.
- `radar/top50.csv` holds 50 named accounts.

**Gaps in the built worklist, measured against the agreed requirements.** These must be closed before the shadow week starts.

| # | Gap | Requirement it breaks |
|---|---|---|
| G1 | If `TICKETS_CSV` is not set, the worklist reads full ticket text from `support/tickets.csv`. | 7: full ticket text never leaves Support |
| G2 | An override is accepted with an empty reason, and it replaces the rule that fired, so overrides cannot be counted by rule. | 4: reason required; weekly report by rule |
| G3 | No weekly override report. | 4 |
| G4 | The escalation word "cancel" also matches how-to questions such as "how do I cancel an invoice I sent my client?". That would freeze an invoice. The pattern also misses "cancelled" and "regulatory". | 1: a how-to question never freezes an invoice |
| G5 | A failed-card invoice from a top-50 customer lands in the Top-50 lane and loses its write-off countdown. | 2: the tool shows a countdown |
| G6 | If `top50.csv` is missing, the script quietly rebuilds it from ARR. The list belongs to the VP Finance. | 3: named list, owned and confirmed by the VP Finance |
| G7 | Lane names and thresholds are hard-coded, so the AR Specialist cannot change them without Python. | 5: she can change rules and lane names |
| G8 | The as-of date (31 Oct 2026) and the window for solved-dispute tickets (on or after 1 Sep 2026) are hard-coded. | Daily runs on fresh exports |
| G9 | No account manager column, although policy says to tell the account manager before Finance contacts their customer. | Collections policy; stage 2 precondition |
| G10 | No Google Sheet, time log, time model or end-of-week report. | 5, 6, 7 |
| G11 | Output files (`worklist.csv`, `worklist.html`) are written next to the code and are not gitignored, so customer data can be committed by mistake. | Data handling |

**Status, 2 December 2026:** WP1 is built and tested. It closes G1–G9 and G11 in the worklist itself. G3 (the weekly override report) and G10 (the Sheet, time log and reports) depend on WP2 and WP3. WP2, WP3 and WP10 are now built too (see their status notes), which closes G3 and G10 apart from what needs the real Google services. The findings are under "WP1 findings" below.

**Missing from the repo:** the analysis code behind the other "Done means" figures. That covers renewals, expansion, stale contacts, the 352 aliases, the junk-lead rules and the matcher back-test. Those figures have to be **re-derived** (section 7).

## 2. Ground rules

These come from the pitch and apply to every work package.

1. **Read-only, sends nothing.** Nothing is written to HubSpot, Stripe, QuickBooks or Zendesk. No code path sends email until the COO decides on stage 2. A test enforces both.
2. **No new vendor, host or cost.**
   - **Local only:** the web app runs on each person's own machine, so no host is needed.
   - **Libraries:** the engine and tests use only the Python standard library. Flask (open source, no cost) is the only added library, and only the web app uses it.
   - **Shared files:** they move through Drive in the existing Workspace.
   - **Cost:** if anything would carry a monthly cost, the estimate goes to the COO before we commit.
3. **Ticket text.** Every part of Radar reads the sanitised export only. That covers the worklist, Customer 360 and the renewal radar, not just Finance's view.
4. **Cautious default.** An invoice reaches Standard only by passing every check. Anything ambiguous goes to Check.
5. **No made-up numbers.**
   - Every figure shown comes from a script in this repo.
   - Assumed minutes are labelled "assumed" wherever they appear.
   - If a re-derived figure disagrees with the pitch, we report the difference. We do not tune rules until they hit the pitch's number.
6. **It is the AR Specialist's tool.** Her interface is the Google Sheet, and she never touches Python. She may also open the web app if she wants to, but nothing in her week depends on it.
7. **Everyone else uses the web app.** No view is built only in a Sheet.
8. **Blockers.** If something blocks us, we message the COO the same day and do not work around it.

## 3. Architecture

```
 Daily exports (QuickBooks, HubSpot, Stripe)      Support runs sanitise_tickets.py
                     \                                  /
                      v                                v
              Drive folder "Account Radar/in/"   (Finance + Radar team only)
                                   |
                       radar/run_daily.py   (run each morning by a named person)
                                   |
   load -> resolve identities -> collections | renewals | leads | data fixes | customer 360
                                   |
              Drive folder "Account Radar/out/"   CSV per view
                     /                                   \
   Account Radar web app (Flask, local)            Collections Google Sheet
   MAIN INTERFACE: AMs, SDR, Sales Ops,            AR Specialist only
   VP Finance, Head of CS, COO                     (Apps Script imports out/)
            |                                              |
   from_app/: lead_overrides.csv,                  from_sheet/: overrides.csv, check_log.csv,
   fix_confirmations.csv                           time_log.csv, config.csv, top50.csv
            \                                              /
                         read by the next morning's run
```

- **Loader.** One module reads every export. It checks the column headers against the data-room schema and stops with a clear error on any mismatch. It also checks the export date: if exports are not from today, the run stops, nothing is published, and the runner messages the COO.
- **Swap path.** API pulls can replace the CSVs later by replacing the loader only. The views do not change.
- **Two interfaces read the same run output:**
  - **The Account Radar web app** is the main deliverable and the way everyone except the AR Specialist uses Radar. See section 3a.
  - **The Collections Google Sheet (Finance only)** is a feed for the AR Specialist. Its tabs are README, Worklist, Overrides, Check log, Time log, Config, Top-50, Monday and Daily summary (WP2).
- **One place to record each decision.** Each kind of decision has exactly one place where it is entered, so nothing is ever recorded twice:

  | Decision | Entered in | Shown in |
  |---|---|---|
  | Collections overrides, Check log, time log, collections config, top-50 confirmation | The Sheet | Web app, read-only |
  | Lead overrides (SDR) | Web app, `/leads` | Web app |
  | Data fixes confirmed, including new aliases (Sales Ops) | Web app, `/fixes` | Web app |

### 3a. The Account Radar web app (main deliverable)

**Framework: Flask with Jinja templates, plus plain HTML and CSS.**
- **Libraries:**
  - **Flask** is the one new dependency. It is BSD-licensed, so there is no vendor and no cost, and it is pinned in `requirements.txt`.
  - **Jinja** comes with Flask and renders the pages.
  - **No JavaScript build and no CDN.** Table sorting and filtering use a small inline script, so the pages work offline.
- **Look and feel:** a modern design system (WP10), built with the same plain HTML, CSS and inline script. The first users see the new design.
- **The engine stays separate from the app.** The engine uses the standard library only. Only `radar/web/` imports Flask, so the morning run, the reports and the Sheet feed still work if the app is down.
- **Why Flask over Streamlit:**
  - Flask gives each view a stable URL, so a Customer 360 page can be linked from any row, or pasted into Slack for a colleague who has the app.
  - The pages are plain HTML tables that print and save well.
  - Streamlit reruns the whole script on every click and is harder to keep read-only.

**How people run it.**
- **One-time setup, about 10 minutes per person, done by the Radar team:**
  - Python 3 and `pip install -r requirements.txt`.
  - Drive for desktop syncs the `Account Radar/out/` folder.
  - A double-click launcher (`Account Radar.command` on Mac, `Account Radar.bat` on Windows) starts the app and opens the browser.
- **Local only:** it listens on `127.0.0.1:8050`, never on the network.
- **No host:** each person runs their own copy, and no server is shared.
- **What it reads:**
  - It reads the latest run from the synced `out/` folder, the same files the Sheet imports.
  - It never reads raw exports, the data room or full ticket text.
- **Who sees what:** whoever can see the Drive folder can see the data, so Drive sharing is the access control. Access is unchanged from today.
- **Identity:** on first launch the app asks for the person's name and role and stores them locally. These stamp every override and confirmation. This is enough while there is no shared server.
- **Freshness:** a banner on every page shows the as-of date. If the run in `out/` is not from today, the banner turns red and says who to contact.
- **The morning runner:** the runner (WP2 runbook) starts the app with `--runner`, which adds a "Run today's update" button. Nobody else can trigger a run, so the shared `out/` folder has one writer.

**Pages, and who each is for:**

| URL | View | Main users | Contents |
|---|---|---|---|
| `/` | Home | Everyone | Customer search, plus the person's own work today: their renewals at risk, their customers' overdue invoices, leads waiting for them, data fixes open. Warnings: unconfirmed top-50, stale data. |
| `/customer/<id>` | Customer 360 | Everyone (OPS-3) | All WP6 fields, the seat-use trend as an inline SVG sparkline, the health badge with its reasons, and links to the customer's invoices, tickets and leads |
| `/collections` | Collections worklist | VP Finance, account managers, COO | Every lane with its rule, evidence, countdown and action, plus the AR Specialist's Sheet overrides, read-only. Account managers can filter to their own customers, and see "Finance will contact" before it happens. |
| `/renewals` | Renewal radar | Account managers, Head of CS | Next 120 days ranked by risk, with the reason points; expansion filter; filter by account manager |
| `/leads` | Lead triage | SDR, account managers | Three lanes (Junk, Existing customer, Real prospect), each with a reason. The SDR can override any flag. Junk is set aside, never deleted. |
| `/fixes` | Data fix list | Sales Ops Analyst | All fix types with a suggested fix, a confirm or reject action, and a CSV download |
| `/reports` | Shadow week and rules | COO, VP Finance, Radar team | Override rate by rule and lane, Check closure, time model with assumed and measured figures, the daily update draft, and the end-of-week page (WP3), each rendered from the same scripts |

**Data rules for the web app:**
- **Never writes to company systems or sends anything:** HubSpot, Stripe, QuickBooks, Zendesk and email are out of reach. There is no code path to them.
- **It writes three small files to the synced Drive `from_app/` folder,** each stamped with name, role and date:
  - `lead_overrides.csv`: a reason is required.
  - `fix_confirmations.csv`: confirmed aliases feed identity resolution the next morning.
  - The runner's "Run today's update" button.
- **One file per writer.** Each person's app writes its own file (for example `lead_overrides_<name>.csv`), and the morning run merges them, so two people never edit the same file through Drive sync.
- **Ticket text:** sanitised snippets only, with the same input check as the worklist.
- **Collections stay with the Sheet.** The app has no collections override form. That decision belongs to the AR Specialist in the Sheet, as agreed.

### Repo layout

These paths stay where they are, because the pitch and the people involved refer to them: `radar/worklist.py`, `radar/sanitise_tickets.py`, `radar/check_report.py`, `radar/top50.csv`, `radar/check_log.csv`, `radar/overrides.csv`.

```
radar/
  run_daily.py            one command for the morning runner
  worklist.py             collections entry point (unchanged outputs)
  sanitise_tickets.py     Support's tool, stays a single self-contained file
  check_report.py         existing
  override_report.py      new: weekly overrides by rule and lane
  shadow_week_report.py   new: the COO's one page
  daily_update.py         new: draft of the daily COO update
  time_model.py           new: hours model, assumptions visible
  lib/  load.py config.py identity.py matcher.py collections_rules.py
        renewals.py leads.py datafix.py customer360.py outputs.py
  config/  defaults.csv  lanes.csv  time_assumptions.csv  templates/*.md
  web/     __main__.py app.py profile.py templates/*.html static/radar.css   (Flask, local only)
  launchers/  Account Radar.command  Account Radar.bat
  sheets/  collections.gs   (Apps Script, kept in git)
requirements.txt          flask (pinned); the only dependency, used by radar/web only
  tests/   unit, golden and acceptance tests
  out/     gitignored
```

- **Real data.** In production, the live versions of `top50.csv`, `overrides.csv` and `check_log.csv` live in Drive, exported from the Sheet. The repo copies are development fixtures.

## 4. Work packages

Packages are listed in build order.
- **WP1 to WP3, before Monday:** the shadow week depends on them.
- **WP4 to WP8, the one-day build:** they produce the data for the web app's pages. The app itself (section 3a) is built in the same day.
- **WP9:** only on the COO's decisions.
- **WP10, day 3:** the visual redesign, finished before the first users open the app.
- **External services come last.** Everything is first built and tested against local stand-ins: the data-room exports, a local folder in place of the shared Drive folder, and fake Google services for the Sheet. Connecting the real services is done at the very end, in one step. That covers installing the Apps Script in a real Google Sheet, the shared Drive folder and Drive for desktop, the Workspace checks, and any send connection (WP9). Until then, those items stay "open" in each package's status, and no package waits on them.

Every view in WP5 to WP8 is finished only when its web-app page shows it.

### WP1. Collections hardening (before Monday)

**Step 1, first: freeze today's output as a golden file** (`tests/golden/worklist_2026-10-31.csv`). Every refactor must reproduce it, except for differences this plan lists on purpose (WP1.4 and WP1.5).

**WP1.1 Sanitised tickets only (G1).**
- The worklist refuses any tickets file that is not sanitiser output: the columns must be exactly the sanitiser's set, and every body must be 160 characters or fewer before the markers. There is no default path to `support/tickets.csv`.
- Rules read the `[cites: …]` and `[esc: …]` markers rather than searching the text, so the sanitiser is the single place where citations and escalation words are found.

**WP1.2 Sanitiser improvements (Support's file, still self-contained).**
- **Citations.** Also recognise "INV 25730", "INV25730" and "invoice #25730", written out as `INV-25730`. Re-run on the 1,041 tickets.
  - If the 13 cited invoices become more than 13, report the new ones to the COO before using them.
- **Escalation phrases (G4).** Match phrases about the customer's relationship with Ledgerline, not single words:
  - legal action, lawyer, attorney, solicitor
  - regulator and regulatory
  - chargeback and dispute the charge
  - cancel or cancelling our subscription, account, contract or plan, and cancellation
- **Escalation review by hand.** Every ticket that matches the escalation phrases is read by a person, and the list is kept in `tests/fixtures/escalation_review.csv` as a regression test.
  - The 3 Holds today are all citation holds, so the Hold count should stay 3.
- **Version marker.** The sanitiser stamps a `sanitiser_version` column, which the worklist checks.

**WP1.3 Overrides (G2).**
- **Schema:** `invoice_id, verdict (agree|disagree), lane, reason, who, date, original_lane, original_rule`.
- **Validation.** A disagree row with no reason, no name or no date is rejected. It shows in red on the Daily summary and is not applied.
- **Rules still run first.** The rules always run, and the override is then applied on top. The row shows both: "Override (Priya, 3 Nov): CHECK. Rule said STANDARD (S1)".
- **Persistence.** Overrides are keyed by invoice and survive every run. If the rule that would fire today differs from `original_rule`, the row says "facts changed since your override".
- **Old files.** A row in the old `overrides.csv` format counts as a disagree.

**WP1.4 Failed cards (G5, requirement 2).**
- The countdown (150 minus days past due) appears on **every** failed-card row, whatever its lane.
- A top-50 card failure stays in Top-50 (a person writes), with the card action and countdown shown beside it.
- The 51–75 buffer and the named top-50 are treated alike for card failures. Today they differ, so this is a deliberate change from the golden file.
- **Steps by day:** 0–7 stay out; 8 first note; 30 second note; 60 a call for Growth accounts and a second note otherwise; 120 the review queue, help note first and then a person decides the write-off; 150 automatic write-off.
- **No switch.** The tool has no way to stop the automatic write-off.
- **Above $2,000.** The row says "approval path to be confirmed by VP Finance" until the VP Finance confirms it.
- **Check the day count.** Confirm from `invoices.csv` whether `days_past_due` counts from the card charge or from the due date. Policy says card customers are charged on the invoice date and invoices are due at 30 days.
  - If it counts from the due date, the 150-day countdown is off by 30 days. That goes to the VP Finance together with the Stripe dunning question.

**WP1.5 Top-50 (G6, requirement 3).**
- If the top-50 list is missing, the run stops. A separate command, `run_daily.py --propose-top50`, writes a *proposal* for the VP Finance and is never used automatically.
- The Top-50 tab carries `confirmed_by` and `confirmed_on`. Until both are filled, the worklist shows a banner: "Top-50 list not yet confirmed by VP Finance."
- **No 45-day template, ever.** The 45-day "FINAL NOTICE" template is never rendered, in any lane. A Top-50 invoice past 45 days still goes to the VP Finance for that stage.

**WP1.6 Config (G7, G8).**
- `config.csv` comes from the Config tab, which she can edit. It holds:
  - lane display names
  - reminder days (7, 21, 45)
  - card days (8, 30, 60, 120, 150)
  - the top-50 buffer rank (75)
  - the override threshold (15%)
  - the escalation phrases
- If a value is missing or invalid, the default in `radar/config/defaults.csv` applies and the Daily summary says so. Each config change she makes appears in the next daily update.
- **Structural rules stay in code.** Rule order and the evidence required for each lane change only through the Radar team, with her agreement.
- **Dates.** The as-of date defaults to the AR export date. The solved-dispute window becomes "ticket created on or after the invoice's issue date" instead of a fixed date.
  - The test expects 10 solved disputes. If the count moves, report it.

**WP1.7 Worklist columns (G9).**
- Add the account manager, with "tell {AM} before contacting" on every lane that leads to a contact.
- Add "other overdue invoices for this customer", so that Rosales's two invoices are worked as one.
- Keep the stale billing contact note.

**WP1.8 Cautious default, closed off.**
- A receipt whose payer cannot be resolved, but whose amount equals an overdue invoice, sends that invoice to **Check** (new rule K3) instead of Standard.
- Run it on the data room. If it moves any invoice out of Standard, list the invoices in the hand-over note as a deliberate change from the pitch table.

**WP1.9 Housekeeping (G11).**
- Outputs go to `radar/out/` (gitignored) or to the Drive `out/` folder.
- Daily snapshots `worklist_YYYY-MM-DD.csv` are kept in Drive, because the override report needs them.

### WP1 findings (built 2 December 2026)

These go to the COO and the VP Finance in the hand-over note.

- **One invoice changes lane: INV-25539, Banerjee Petrov Engineers ($2,652), from VP review to Check.** Ticket T880432 (19 August, solved) disputes this invoice: a module the customer cancelled is still charged. The old fixed window (tickets from 1 September) missed it, and the issue-date window catches it (WP1.6). As a result:
  - there are 11 solved disputes instead of 10, and 14 written disputes ($309k) instead of 13;
  - the lanes are Check 12 and VP review 0.

  Reported, not tuned.
- **Citations.** The new spellings ("INV 25730", "INV25730", "invoice #25730") find no new citations. The data room still cites 14 overdue invoices, the same as before (WP1.2).
- **Escalation phrases.** The phrases mark 7 tickets, against 30 for the old single words. Most of the old matches were "legal entity" and "cancel a pending invite". The hand review is in `radar/tests/fixtures/escalation_review.csv` and awaits a person's sign-off:
  - 4 are real escalations: a chargeback, a cancelled account, a possible report to a regulator, and the customer's solicitor being involved.
  - 3 are not:
    - T880311 is a law firm's "supervising attorney" in a how-to question.
    - T880432 and T880648 are module cancellations, which the citation rule catches anyway.
  - One real escalation is missed by both old and new rules: T880142, "intends to send something formal". See section 10.

  All the matches are on solved tickets, so the Hold count stays 3.
- **Card day count.** In the ledger, card invoices are due on their issue date, which is the charge date. `days_past_due` therefore counts from the charge, and the 150-day countdown is not 30 days off. 18 card invoices in history had 30-day terms; none is open today. The VP Finance should still confirm that the Stripe write-off counts from the charge.
- **Card failures in the 51–75 buffer** now go to Top-50 like the named list. No open card failure is in the buffer today, so no row moves.
- **K3 (an unresolved payer with the same amount)** moves no invoice on the data room: every unapplied receipt's payer resolves.
- **Card actions** now name the step for the plan: a call for Growth accounts, another note otherwise. All 16 card rows have new action text; the lanes are unchanged.
- **Golden file.** `radar/tests/golden/worklist_2026-10-31.csv` is frozen. The test lists the deliberate differences above, and fails on any other.

### Review fixes for the shadow week (2 December 2026)

A review against PITCH.md and this plan found gaps in the shadow week's logic. These fixes are made; stage 1 and 2 (WP9) are untouched. They go to the COO with the WP1 findings.

- **Escalation phrases, sanitiser 2.1.** The phrases now need the customer's own voice ("we will not renew", "our solicitor has asked me to keep a record") or Ledgerline as the object. On the data room they mark 10 tickets, all real escalations, and none of the 23 how-to sentences from law firms and accountants. T880142 ("something formal about") is now caught. The old list's 3 false matches are gone. `escalation_review.csv` is updated and still awaits a person's sign-off.
- **Escalations on solved tickets.** A chargeback, complaint or notice may still stand after Support closes the ticket. Rule F2 (in Flag, before F1) catches an escalation on a ticket closed within `escalation_lookback_days` (180): "ask the Head of Support whether it is settled". When an earlier lane wins, the row says so under "Also check". The Hold rule is unchanged: it holds the customer only for open tickets. On the data room no invoice moves to F2; two card rows (INV-25769, INV-25973) carry the note.
- **Also check.** Every row shows the facts later rules would have used: top-50 rank, open tickets, an escalation, a receipt of the same amount, a failed card over $2,000.
- **Past 45 days.** Hold, Check and Flag actions say that the next reminder goes to the VP Finance (5 rows on the data room).
- **Receipts.** A memo that names an invoice decides between same-amount candidates (INV-25867 is now Likely paid by its memo, not by age). Every unapplied receipt is listed on `/collections` with what it matched.
- **Sanitiser redaction.** "Account" followed by words is no longer a bank detail ("account manager" was redacted). Text that looks like a marker is defused, so a customer cannot type `[esc: ...]` or `[cites: ...]`.
- **Her marks.** A reason needs at least 3 characters. Marks on invoices that are no longer overdue are archived, not reported as errors. Marks keep their lane after a lane is renamed. A mark that was refused says so on its own row.
- **Done.** Her Done ticks go to a Done log tab and back to the run, so a sent reminder is not sent twice after the next import.
- **Health.** An escalation within the lookback, open or solved, adds `risk_escalation` (3) points. NPS older than `nps_max_age_days` (183) is not counted. Invoices a receipt probably pays are not counted as overdue. The 45-day line follows `reminder_vp_day`. "At risk" in Radar means a red badge (33 renewals, $810k); the pitch's 30 accounts ($766k) are the renewals under 50% seat use, and the acceptance figure is renamed to say so.
- **Leads.** J5 compares with the previous submission (20 more repeats caught, none with an opportunity, precision still 100%). Companies of 1 to 9 staff go to the SDR to check fit (the ICP starts at 10). An overridden lead is routed and scored for its new lane.
- **Names and aliases.** A confirmed name that would also point at another customer (another customer's name, the first word of other names, another customer's payer name, or confirmed for two customers) is refused and listed. Receipts use only payer-name fixes confirmed by two people. Lead names differing only in case, "&" or a suffix are no longer fixes: on the data room that is all 45 of them, so the lead-name fix list is empty. Search lists every match unless only one customer matches.
- **Inputs.** In production the repo's test copies of the Sheet exports are never used. An export days behind the AR date is a warning, and a week behind stops the run (`--allow-stale` overrides). Tickets from a sanitiser before 2.1 are a warning.
- **Shadow week report.** A mark is reported in exactly one daily update. A rule over the line on fewer than 5 reviewed rows is shown as "rewrite? few rows".
- **Sheet.** Protections keep only the script's account. Sharing with the whole company is refused like "anyone with the link". Config and Top-50 warn before an edit. The Daily summary lists card write-offs and archived marks.

### WP2. The AR Specialist's Google Sheet (before Monday)

Built by the Account Radar team. It is fed from the same run as the web app. The AR Specialist works in the Sheet and never needs Python or the app.

**Worklist tab.**
- The engine's columns are protected: lane, rule, evidence, action, contact and countdown.
- Her columns are open: agree or disagree, correct lane, reason, done.
- When she sets "disagree", the Apps Script `onEdit` trigger requires a reason. It stamps her Workspace account and the date, and appends the row to Overrides.
- Agree marks are logged too, because the override rate needs them as the denominator.
- She marks only the rows she touches (the lighter version).

**The other Collections tabs.**

| Tab | Contents |
|---|---|
| Overrides | The audit log. Append-only from the script; she can correct a reason. |
| Check log | `invoice_id, rule, minutes, outcome, note`. Outcome is a dropdown with `check_report.py`'s vocabulary. |
| Time log | One line per touch: date, type (dropdown), minutes and optional invoice ID. The top-50, disputed and card flags fill themselves from the invoice ID, so she only types the minutes and the type. |
| Config | See WP1.6. |
| Top-50 | The VP Finance's list with confirmation cells. |
| Monday | Baseline guess (steps × hours, must total 16, locked once saved) and the five-invoice test (she types 5 invoice IDs; lane, rule and evidence appear; she marks agree or disagree). |
| Daily summary | Lane totals, rejected overrides, config changes, and data freshness. |

**Sync.**
- A time trigger (06:30) exports Overrides, Check log, Time log, Config and Top-50 to `from_sheet/`.
- An "Import today's run" menu item loads `out/worklist_<date>.csv`. It refuses a file that is not from today.

**Sharing.** Finance and the Radar team only. No "publish to web".

**Runbook** (README tab plus `radar/RUNBOOK.md`). The morning runner:
1. Pulls the exports.
2. Collects the sanitised ticket file from Support's named person.
3. Clicks "Run today's update" in the web app (or runs `python3 radar/run_daily.py`).
4. Clicks Import in the Sheet.

This takes about 15 minutes. If an input is late, the runner messages the COO.

**Status, 2 December 2026:** built and tested outside Google. The pieces:
- `radar/sheets/collections.gs` and `appsscript.json`.
- `radar/RUNBOOK.md`.
- `radar/tests/test_sheet.py`, which runs the script in Node with fake Sheets and Drive services. Drive is backed by a real folder, so the test round-trips end to end: import, her marks, the 06:30 export, the real morning run, and the override shown beside the rule. That covers the day-1 check "the Sheet round-trips an override end to end".

Decisions and changes from the text above:
- **Edit trigger.** The edit trigger is installable, not a simple `onEdit`. A simple trigger runs as her and could not append to the protected Overrides tab. It records her Google account from the edit event. If Google does not reveal it, the mark is not logged and the row says why.
- **Formula injection.** Imported text that starts with `=`, `+`, `-` or `@` is stored as text. Ticket snippets reach the evidence column, and Sheets would otherwise run them as formulas (for example `IMPORTXML` sending data out). A test covers it.
- **Public sharing.** The Sheet refuses to import when it is shared with anyone who has the link.
- **Seeding.** The morning run also publishes `out/config_in_use.csv` and `out/top50_in_use.csv`. They seed the Config and Top-50 tabs, but only while those tabs are empty.
- **Monday baseline.** The baseline is exported as `from_sheet/monday_baseline.csv`. WP3's end-of-week page reads it.
- **Unlogged marks.** A mark that is not yet logged, such as a disagree without a reason, makes Import ask before replacing the Worklist.
- **Development flag.** Script property `RADAR_DEV_ALLOW_OLD_RUN` lets the Sheet import the data room's old run. Development only, and shown in the Daily summary.
- **Still open:**
  - Install it in a real Sheet (RUNBOOK, "The Sheet, once").
  - Check `e.user` on the company's Workspace domain.
  - Do a dry run of the runbook against the 20-minute target.

### WP3. Shadow-week reporting (needed by Wednesday of the shadow week)

**`override_report.py`.** For each rule and each lane it reports:
- rows shown during the week
- rows she reviewed
- disagreements
- the disagree rate as disagreements ÷ reviewed, with the review coverage alongside

Any rule above 15% is marked "rewrite". The definition, rate over *reviewed* rows, is stated on the report, because the lighter protocol means she does not review every row.

**`time_model.py`.**
- Inputs are `config/time_assumptions.csv` (steps and minutes, each marked `assumed` or `measured`) and the monthly invoice volume (`assumed` until the VP Finance supplies the QuickBooks count).
- The output is hours per week today and with the tool, by step, with the assumed share shown.
- Built from the pitch's stated logic, it should land near 16 → 9 hours. If it does not, we report that and do not adjust it to fit.
- Once the time log exists, the measured minutes per touch type replace the assumptions.

**`daily_update.py`.** Drafts the COO's short update in this order:
1. What the tool got wrong (yesterday's disagreements with her reasons, and rejected overrides).
2. What went right.
3. Blockers.

A person reads it and sends it.

**`shadow_week_report.py`.** The COO's one page:
1. **Measured hours against the 16.** Her logged minutes for the week, compared with her Monday baseline guess.
2. **Override rate by lane**, from `override_report.py`.
3. **How the Check cases closed**, from `check_report.py`: how many closed in a minute, how many dragged, and what the quick ones turned out to be.

It ends with a projection of hours with batch approval and with auto-send, using measured minutes, as input to the COO's two separate decisions.

All four reports run as scripts and are also shown at `/reports` in the web app, which is where the COO reads them.

**Status, 2 December 2026:** built and tested on the data room and on a simulated three-run shadow week. The pieces:
- **Library and inputs.** `radar/lib/shadow.py` holds the week's override report, the marks since the last run, measured hours and the end-of-week page. `radar/lib/timemodel.py` and `radar/config/time_assumptions.csv` hold the hours model.
- **Scripts.** `override_report.py`, `time_model.py`, `daily_update.py` and `shadow_week_report.py` each recompute from the shared folder (`--home`).
- **Morning run.** It publishes the same figures in `run.json`, plus `out/daily_update.txt` and `out/shadow_week_report.txt`.
- **Web app.** `/reports` shows the week's overrides, the hours model and the daily update, with plain text to copy. `/reports/week` is the COO's one page, and it prints.
- **Tests.** `radar/tests/test_shadow.py`.

Decisions:
- **The week's override report** counts each invoice once per rule and lane over the week's dated snapshots (`out/worklist_<date>.csv`). Her latest mark per invoice in the week counts against the rule and lane the Sheet recorded when she marked it. Marks without a name or a needed reason are counted as skipped, not dropped silently. "Rewrite" means strictly above the threshold.
- **The daily update** leads with her disagreements since the previous run's snapshot, quoting her reasons. Then come rules over the line this week, overrides that were not applied, and facts that changed.
- **The hours model** is one row per time-log type, with four scenarios: today, the worklist (stage 0), batch approval (stage 1) and auto-send (stage 2).
  - Counts are small expressions over this run's lanes, for example `(lane_hold+lane_flag)*vf`. The evaluator allows only numbers, names and arithmetic.
  - Each time-log type with entries replaces its assumed minutes per touch. With-tool minutes keep their assumed ratio to today's.
  - The volume factor uses the Config tab's new `monthly_invoice_count` once the VP Finance supplies it.
  - New Config setting `shadow_week_start` numbers the weeks for the auto-send gate.
- **The pitch's own minutes per step are not in the repo.** The assumptions were written fresh from the process document and the data room, before the model was run, and were not tuned afterwards. What the model gives on the data room (ledger volume, 122 a month):
  - Today: 12.1 hours a week. That is **not 16**. At the process document's 450 invoices a month it gives 35.8. Neither volume reproduces the 16 hours, which is the gap the time log and the invoice count have to settle.
  - With the worklist: 51% of today, about 8.1 of the 16 hours. That is close to the pitch's "about half".
  - With auto-send: a further 0.4 hours, against the pitch's "about an hour".
- **The end-of-week page** follows the pitch's order: measured hours against the 16, beside her Monday guess and the model; then override rate by lane; then Check closure.
  - The two decisions follow, each with its own gate. Auto-send is never shown as met before week 4.
  - With a time log, each scenario is also projected from her measured week: her hours per step times the model's saving for that step. This uses her measured minutes without trusting the model's touch counts.
- **Still open:** the shadow week itself, which needs the real Sheet (see "External services come last").

### WP4. Shared loading and identity resolution (build hours 1–2)

- **`load.py`.** Reads all exports into typed records (customers, contacts, contracts, invoices, payments, AR aging, sanitised tickets, usage, NPS, leads, opportunities), with header and date checks.
- **`identity.py`.**
  - **Master record.** The customer list is the master.
  - **Standard name form**, used for leads, tickets and data-fix comparisons: lower case, punctuation removed, "&" and "+" read as "and", and suffixes dropped (Group, LLP, LLC, Inc, Ltd, & Co, Partners).
  - **Aliases.** Learned from applied payments as payer name → customer. A name that maps to more than one customer is not used. Expect about 352 variants. Aliases confirmed in the Data fix list are added to them.
  - **Domains.** Leads and ticket senders are matched by email domain against `customers.website`. Free-mail domains such as gmail and outlook never match a customer.
  - **Consistency checks.** Plan, seats and ARR are compared across `customers`, the current contract term and the latest usage month. Every failure becomes a Data fix row.
- **Receipt matching stays strict.** It uses learned aliases and exact names only, never suffix stripping. The looser rule mis-assigned 4 receipts, and a wrong receipt match puts money on the wrong customer.
- **`matcher.py` back-test.** Hide the invoice ID on all 2,559 historical bank receipts and match them again. Expected: 86.8% right invoice, 0 wrong invoice, 11.3% to Check, 2.0% unresolved payer.

**Status, 2 December 2026:** built in the initial application. It has now been checked against this section, and the gaps are closed. Tests are in `radar/tests/test_customers.py`.
- **Date and number checks (new).**
  - Every date and number column in `load.TYPES` is checked on load. Dates are YYYY-MM-DD, lead times YYYY-MM-DD HH:MM, usage months YYYY-MM, and numbers must parse.
  - A value that does not parse stops the run. The message names the file, the column, how many rows fail and the first line, so a damaged export never feeds a view.
  - Blank is allowed only where the export leaves it blank (for example `paid_date`).
- **Records.** They stay as strings after the check. The views convert what they use.
- **Identity.**
  - Unit tests now cover the standard name form, aliases learned from applied payments, ambiguous aliases left unused, domain matching (including two customers on one domain), free mail and confirmed aliases (one confirmation, then two for receipts).
  - A test also proves receipt matching never uses suffix stripping. It fails if the loose form leaks into `resolve_payer`.
- **Free mail.** The free-mail list was widened (googlemail, ymail, me, mail, zoho and others). No figure changed. The 377 leads from `mail.*` addresses could not match a customer before either.
- **Consistency checks.** They find no failures on the data room. A synthetic test proves each mismatch (plan, seats, ARR, usage seats, no current term) becomes a Data fix row.
- **Figures.**
  - Payer name variants: 352, as in the pitch.
  - Matcher back-test: 88.0% right, 0 wrong, 11.2% Check and 0.8% unresolved, against the pitch's 86.8 / 0 / 11.3 / 2.0. Aliases are learned only from earlier receipts. Right and unresolved together match the pitch (88.8%), but the split differs. Reported, not tuned. "0 wrong" holds and is tested.

### WP5. Renewal radar and health (build hour 4)

- **Seat use** is active users ÷ licensed seats in the latest usage month. The trend is the last 6 months.
- **Window.** Renewals due in the next 120 days. From 31 Oct 2026 that ends on 28 Feb 2027, which matches the pitch's "by February 2027".
- **Risk points**, weights kept in config and shown on each row:
  - seat use under 50%: 3
  - an open ticket: 1
  - an overdue invoice: 1 (2 if more than 45 days overdue)
  - latest NPS 0–6 (detractor): 2
- **Rows are ranked** by risk points, then by ARR.
- **Expansion flag** when active users ≥ licensed seats.
- **Health badge** for Customer 360:
  - **red** at 3 or more points
  - **amber** at 1–2 points
  - **green** at 0
- **Health must be checked against history.** Re-run the badge on the usage three months before each of the 43 recent churns. The pitch says 39 of 43 were under 50% seat use. If the badge does not mark most of them red, it is not ready.
- **Expected:** 30 accounts under 50% renewing by February 2027, worth $766k, and 19 expansion accounts.

**Status, 2 December 2026:** built in the initial application and checked against this section. Every expected figure matches the pitch:
- 30 accounts under 50% renewing by 28 February 2027, worth $766k
- 19 expansion accounts
- in the history check, 39 of the 43 recent churners were under 50% seat use three months before they left, and the badge marks those 39 red.

What changed and what was added:
- **Tests (new).**
  - Each risk signal at its boundary: 50% seat use is not low; 45 days overdue is 1 point and 46 is 2, which replaces the 1.
  - NPS 6 is a detractor and 7 is not.
  - Badge bands, weights read from config, and reasons that show the weights.
  - The 120-day window: today is excluded, day 120 is included and day 121 is not. That ends on 28 February 2027.
  - Ranking by points, then ARR. Churned customers are excluded.
  - Expansion and seat use on every active row.
- **No usage data (new).** A customer with no usage data now says "seat use is unknown" in its health reasons. Before, it showed green with no reason. No active customer on the data room is affected.

### WP6. Customer 360 (build hour 5)

- **One row per customer** in a `customer_facts` tab: plan, ARR, renewal date, account manager, seat use for the last 6 months, open tickets (ID, redacted subject and status), unpaid and failed invoices, latest NPS, health badge, and the reason for the badge.
- **The page** is `/customer/<id>` in the web app (section 3a). Every customer name on every other page links to it. The home page has a search box by name, domain or customer ID, and the search uses identity resolution, so "HUME" finds Hume Consulting.

**Status, 2 December 2026:** built in the initial application and checked against this section. Tests are new.
- **Facts.** `customer_facts.csv` has one row per customer, all 508, with every field listed above. Every active row has a health badge and a reason.
- **Ticket and invoice tables.** The ticket table holds sanitised snippets only. The invoice table holds exactly the AR export's rows.
- **Links.** A test checks that every customer on `/collections`, `/renewals`, `/fixes` and `/leads` (existing customers) links to `/customer/<id>`. Removing a link fails it.
- **Search.** "HUME" resolves through the payer alias, and a website domain finds its customer.

### WP7. Lead triage (build hour 4, then 6)

- **Junk rules**, one rule per category, each with its reason shown: spam, test entries, students, vendors, competitors, repeat submissions, and existing customers (by domain).
  - The rules are derived from the SDR's `disqualified_reason` labels on the 14,573 historical leads.
  - **Hard constraint: no flagged lead ever has an `opportunity_id`.**
  - **Expected:** 5,961 flagged, 100% precision against the SDR's labels, about 96% of junk caught.
  - **If the rebuilt rules cannot reach that safely,** we keep precision and report the lower catch rate. We do not loosen the rules to hit 5,961.
- **Existing customer.** A lead whose email domain belongs to an active customer goes to that customer's account manager, never to sales, as the playbook requires.
- **Real prospects.** These are ranked by a fit score using `docs/icp.md` attributes. The score is checked against historical conversion, and where the ICP document and the data disagree, we follow the data and say so.
  - **Routing:** under 200 staff to Nick or Leila; 200 and over to Owen or Grace.
  - A size band that straddles 200 is flagged for the SDR.
- **SDR control.** Junk is set aside and never deleted (the tool is read-only anyway). The SDR can override any flag on `/leads`. An override needs a reason, is stamped with name and date, and survives the next run. The weekly override report covers lead rules too.

**Status, 2 December 2026:** built in the initial application. It has now been checked against this section and the gaps closed. Tests are in `radar/tests/test_leads_fixes.py`.
- **Junk rules.**
  - 6,130 leads flagged, with 100% precision against the SDR's labels, 98.8% of junk caught, and no flagged lead with an opportunity.
  - The pitch says 5,961. We caught more at the same precision. Reported, not tuned.
- **Fit score (rebuilt).** It now uses the ICP's attributes that the lead form carries: size, buyer role and country. Industry is not on the form.
  - Each value's historical conversion is shown beside what the ICP says.
  - An attribute is scored only if the data separates its values by 3 points or more. Each lead shows the basis of its score.
  - Training uses only leads created before the triage window.
- **Where the data and the ICP disagree.**
  - 10–19 staff fit the ICP but convert at 1.6%, against 8.3% overall.
  - The ICP's buyer roles convert no better than other roles (8.7% against 7.9%).
  - Country makes no difference.
  - So only company size is scored. The page highlights each disagreement.
- **Fit back-test.** Trained on leads before 31 October 2025 and tested on the year after, excluding the last 60 days. The higher-scoring half converted at 13.1% and the lower half at 2.9%.
- **Lead overrides.** They are now in the weekly override report (`override_report.py`, `/reports`), by lead rule. The SDR sees every lead, so the rate is overrides divided by the leads in the list.
  - A test shows an override survives two morning runs, and that the original lane and rule stay on the row.
- **Routing.** Tests cover the 200-staff split, a band that straddles it, and a missing size.

### WP8. Data fix list (build hour 6)

**The `/fixes` page in the web app, with a CSV download, one row per fix:**

| Fix type | Contents |
|---|---|
| Stale billing contacts | 52 contacts at 40 active customers (role contains "billing", status "left the firm…"). Suggested replacement: another active contact at the same customer, billing or admin roles first. |
| Unknown ticket senders | Sender not in contacts, matched to the customer by domain. Expected 471 tickets. |
| New payer names | Unresolved payers on unapplied receipts, with the suggested customer. |
| Names that differ between systems | Leads (expected 64 customers), AR aging, tickets. |
| Failed consistency checks | From WP4. |

**Feedback loop.** When the Sales Ops Analyst confirms a payer name or company name on `/fixes`, it is written to `from_app/fix_confirmations.csv`. Identity resolution reads that file on the next run.
- Confirmed aliases are used for leads, tickets and the 360 search straight away.
- They are used for **receipt matching** only after a second person confirms them. A wrong alias would put money on the wrong customer.

**Decision needed from the Head of Support.** Sender names and emails come from the full ticket export, which the sanitiser currently drops. We propose that the sanitiser writes a second file containing sender name, email, customer ID and ticket count, with no ticket text. This goes to the Sales Ops Analyst, who already maintains contacts. Until it is approved, this fix type is left out.

**Status, 2 December 2026:** built in the initial application and checked against this section.
- **Figures.**
  - Stale billing contacts: 52, of which 40 are at active customers.
  - Payer name variants: 352.
  - Lead names that differ: 45 customers against the pitch's 64. These are leads matched by email domain whose typed company differs from the master name. Reported, not tuned.
- **Unknown ticket senders (new, waiting for approval).**
  - The sanitiser has an opt-in `--senders` output. It writes one row per sender: name, email, customer ID, ticket count, first and last ticket date. No ticket text, subject or ID.
  - The loader refuses the file if it has any other column. With the file in `in/ticket_senders.csv`, each sender not in the contact list becomes a fix. Each fix suggests adding the sender, or flags a domain that belongs to another customer.
  - On the data room this gives 471 tickets, as in the pitch. Development runs produce it with `run_daily.py --dev --dev-senders`.
  - Until the Head of Support approves it, the fix list keeps a single "waiting for approval" row, and the acceptance figure says "not run".
- **Feedback loop.** Covered by the existing tests: one confirmation for search and leads, two for receipt matching.

### WP9. After the shadow week (only on the COO's decisions)

**Stage 1, one-click batch.** Built only after the COO decides yes on batch approval.
- An "Approve Standard lane" button stamps her name and the time on every Standard row.
- Drafts are rendered from **approved templates only** into Gmail drafts through Apps Script (within Workspace).
- Before building it, confirm that the Workspace admin allows the Gmail scope.

**Stage 2, auto-send.** A separate COO decision. It is the second-week build named in the pitch.
- **Scope:** courtesy reminders, 7-day Standard reminders, and the day-8 and day-30 card notes.
- **Code guard.** An allowlist of lane and template pairs is the only route to send. Top-50, Hold, Flag, Check, VP review and every 45-day template are excluded in code and by a test.
- **Preconditions (checked before it can be switched on):**
  - overrides under 5% for four weeks
  - no complaints
  - the VP Finance has signed off the templates
  - account managers have been told
- The courtesy reminder needs invoices that are not yet due, which the worklist does not cover today.
- Any monthly cost goes to the COO first.

**Templates.** These live in `radar/config/templates/` with front matter: `status` (not written, draft or approved), `approved_by` and `approved_on`. Only approved templates render.

| Template | Status today | Notes |
|---|---|---|
| Day-120 help note | Awaiting Finance approval | Text as agreed. Its last sentence is re-checked against what the VP Finance says a write-off does. |
| Day-8 and day-30 notes | Not written | VP Finance to write. |
| 45-day "FINAL NOTICE" | Never renders | Set to `never_render: true`. |

**Status, 2 December 2026:** the parts that need no external service are built and switched off. Stage 0 stays in force until the COO's decisions are recorded. Gmail drafts and any sending are the external integration, done last (see "External services come last").
- **Stage switch.**
  - New Config settings: `collections_stage` (default 0, allowed 0 to 2), `stage1_decided_by/on`, `stage2_decided_by/on`, `account_managers_told_on` and `collections_complaints`.
  - `radar/lib/stages.py` holds the requested stage back to the highest stage whose conditions all hold. Each failed condition goes to the run warnings and to `/reports#stages`.
  - Stage 1 needs the COO's decision, approved 7- and 21-day templates, and a Standard-lane override rate under the line this week.
  - Stage 2 also needs its own COO decision, four weeks in a row under 5% on the lanes it would send from, no complaints, every allowlisted template approved, and the account managers told.
  - Stage 2 cannot skip stage 1.
- **Weekly history.** `shadow.weekly_history` gives one row per week from `shadow_week_start` with the override rate on the Standard and card lanes. The auto-send gate reads it.
- **Send allowlist.**
  - `stages.may_send()` is the only gate a future send connection may use. It allows only four pairs: (Standard, 7-day reminder), (card, day-8 note), (card, day-30 note) and (not yet due, courtesy reminder).
  - It refuses Top-50, Hold, Flag, Check, VP review, Likely paid and Wait in code. It also refuses every template that is not approved, and the 45-day notice always.
  - A test also checks that no Radar module and no Apps Script mentions a mail API.
- **Templates.** The company's courtesy, 7-day and 21-day reminders are copied from the template library as `draft`. The 7-day one is flagged as unrevised since 2021. None renders until the VP Finance approves it.
- **Batch approval (stage 1).**
  - From stage 1, the run writes `out/batch_drafts.csv`: the rendered 7- or 21-day draft for each Standard row, or why it is blocked. The collections side panel shows it.
  - The Sheet has a new menu item, Account Radar > Approve Standard lane. It works only when the imported run is at stage 1 or above, and asks for confirmation. It stamps her Google account and the time on every Standard row of that run, once, in a new Batch approvals tab exported as `batch_approvals.csv`.
  - The next run lists any approved invoice that is no longer Standard, so nobody sends on yesterday's facts.
  - It sends nothing: she still sends each reminder.
- **Not built (external, last):** Gmail drafts through Apps Script (check that the Workspace admin allows the Gmail scope first), the send connection for stage 2, and the courtesy reminder's list of invoices not yet due.

### WP10. Modern visual design (day 3, before the first users)

The first version of the app works but looks dated: dense tables, a plain header and default form controls. People judge a tool in the first minute, and most of Radar's users are not technical. The redesign should make Radar look and feel like a 2026 product, without breaking any ground rule.

**Constraints, unchanged from section 3a:**
- Plain HTML, CSS and a small inline script. No JavaScript build, no CDN and no external requests, so the app still works offline.
- No new vendor, library or cost. A self-hosted open-source font (for example Inter, SIL Open Font License) and an icon set (for example Lucide, ISC licence) are allowed only as files committed to `radar/web/static/`.
- The engine, the routes and the data rules do not change. This is a template and stylesheet change.

**What changes:**
- **Design tokens.** One set of CSS custom properties defines colour, type scale, spacing, radius and shadow. Every page uses them, and nothing has a hard-coded colour.
- **App shell.**
  - A left sidebar with icons for the six views, collapsing to a top bar on narrow screens.
  - A slim top bar holding the global customer search (also opened with `/` or `Ctrl+K`), the freshness status as a compact pill instead of a full-width banner, and the user's name.
- **Light and dark themes.** The theme follows the system setting, with a toggle remembered in local storage.
- **Typography and density.**
  - One type scale with tabular figures for money and days.
  - A comfortable/compact density toggle on tables.
- **Lanes, badges and status.**
  - Each lane has one consistent colour, an icon and a pill shape, used everywhere. Colour is never the only signal.
  - Health badges, countdowns and override notes get the same treatment.
- **Tables.**
  - A sticky header and quieter row lines.
  - Long evidence text collapses to one line and opens in a side panel (a slide-over drawer) instead of stretching the row.
  - Filters become a toolbar of segmented controls and chips.
- **Dashboard cards.** Home and the page headers get KPI tiles with a short trend or a share bar in inline SVG.
- **Customer 360.** A header card with the health ring, ARR, renewal countdown and account manager. Below it, tabs or sections for invoices, tickets, leads and fixes, with a larger seat-use chart.
- **Forms and feedback.**
  - Override and confirm forms open in a small dialog with the reason field focused.
  - Flash messages become toasts.
  - Empty states explain what will appear and who supplies it.
- **Accessibility.** WCAG 2.2 AA contrast in both themes, visible focus rings, full keyboard use, and correct table semantics for screen readers.
- **Print.** Printed and saved pages keep the clean tables, without navigation.

**Done when:**
- Every page uses the new shell and tokens, in both themes, at desktop and laptop widths.
- All existing web tests pass, plus three new tests:
  - No template or stylesheet references an external URL.
  - Every page has exactly one `<h1>` and a skip link.
  - The lane colours and labels come from a single definition.
- A contrast check of the token pairs passes AA.
- The VP Finance and one account manager review screenshots before the day-3 setup, and their comments are addressed or noted.

**Status, 2 December 2026:** built. Every page uses the new shell and tokens. `radar/tests/test_design.py` covers the three structural tests and the AA contrast check: 28 token pairs in each theme, the lowest at 5.1:1. Screenshots were checked in light, dark and phone width. Choices made while building:
- **No font files.** The font stack is Inter if it is installed, then the system UI font. Icons are inline SVG in `templates/_ui.html`. Nothing is downloaded, and no licence files were needed.
- **Collections lane chips** filter by lane key, so a lane renamed in the Config tab still filters correctly.
- **Wide work tables** (collections, renewals, leads, fixes) use fixed column widths. Long evidence is clamped to two lines, and "Evidence" or "Details" opens the full text in the side panel.
- **Lead overrides and fix rejections** open in a dialog with the reason field focused. Confirming a fix is one click. The collections page still has no form that writes.
- **Open:** the screenshot review by the VP Finance and an account manager.

## 5. Schedule

Day figures are non-binding estimates. Work moves to the next item as soon as one is done.

| When | Work | Done when |
|---|---|---|
| Day 1 | WP1 and WP2, including the golden test. The web app shell: layout, freshness banner, profile, `/collections`. | All WP1 tests pass. The Sheet round-trips an override end to end. `/collections` shows the same rows as the Sheet. A dry run of the runbook takes under 20 minutes. |
| Day 2 (the pitch's one-day build) | Hours 1–2 WP4; hour 3 matcher back-test; hour 4 WP5 and the WP7 rules; hours 5–7 the `/customer`, `/renewals`, `/leads`, `/fixes` and home pages; hour 8 acceptance run and demo in the web app | Section 7 passes, or each miss is written up. Every page renders on the data room. |
| Day 3 | WP10 visual redesign first. Then `/reports`, launchers, and setup on the machines of the first users (VP Finance, one account manager, the SDR, the Sales Ops Analyst, the COO). | WP10's done-when is met. Each first user opens the app from the launcher without help. |
| Before Monday | VP Finance confirms the top-50 list and sends the invoice count. Head of Support names the sanitiser owner. Someone close to the AR Specialist checks she is comfortable. | Owners in section 9 |
| Shadow week | WP3 reports, daily updates, WP1 rule fixes from her disagreements. The other users work from the app, and their problems go into the daily update. | The end-of-week page, read in `/reports`, goes to the COO |
| Week 2 or later | WP9, only on the COO's decisions | |

The pitch calls the whole app "a day". Two pieces of work come on top of that:
- **Hardening the built worklist (WP1 to WP3),** which comes first because the shadow week depends on it.
- **Day 3 setup work:** the visual redesign (WP10), the reports page, the launchers and getting the app onto people's machines.

## 6. Tests

`python3 -m unittest discover radar/tests`, standard library only. It runs in under a minute on the data room.

**Requirement tests** (synthetic records, no real data needed):
- **Holds.**
  - A how-to ticket, including "how do I cancel an invoice", gives Flag, not Hold.
  - A ticket citing the invoice gives Hold.
  - An escalation phrase gives Hold.
  - A cited and then solved ticket gives Check.
- **Categories ignored.** Shuffling ticket categories changes no lane.
- **Card flow by day.** Days 0, 7, 8, 29, 30, 59, 60 (Growth and Core), 119, 120 and 149 each give the right action. The countdown is shown in every lane.
- **Top-50.**
  - Rank 50 gives person-writes, and so does rank 52.
  - An unconfirmed list shows the banner.
  - A missing list stops the run.
- **The 45-day template never renders,** in any lane and at any stage.
- **Overrides.**
  - An override with no reason is rejected.
  - An override survives a rerun.
  - The original rule is recorded.
  - "Facts changed" appears when it should.
- **Cautious default.** Every Standard row has no receipt, ticket, top-50 or card evidence. Ambiguous receipts give Check.
- **Sanitised input only.** The worklist, Customer 360 and the renewal radar each refuse `support/tickets.csv`.
- **Read-only.**
  - No module under `radar/` (except a future `send/`) imports `smtplib`, `socket`, `urllib.request` or `http.client`.
  - Nothing writes outside `out/`.
  - Nothing writes under the data room.
- **Web app** (Flask test client):
  - **Rendering.** Every page renders on the data-room run, and the pages show the same counts as the section 7 figures.
  - **Local only.** The app binds to 127.0.0.1 only.
  - **Limited writes.** The only POST routes are lead overrides, fix confirmations and the runner-only "Run today's update". The run button is absent without `--runner`.
  - **Where it writes.** It writes only into `from_app/`, one file per person.
  - **No collections overrides.** It has no route that writes a collections override.
  - **Required fields.** A lead override or fix rejection without a reason is rejected.
  - **Ticket text.** No page shows text from an unsanitised ticket file.
  - **Stale data.** A run that is not from today shows the red banner.
  - **Separation.** The engine modules run without Flask installed.
  - **Receipt aliases.** An alias confirmed once is not used for receipt matching.
  - **Design (WP10).** No external URLs in templates or static files; one `<h1>` and a skip link per page; lane colours and labels come from one definition.
- **Send allowlist** (once WP9 exists). Top-50, Hold, Flag, Check and VP review can never be sent.
- **Sanitiser.** The self-test, plus the escalation regression fixture.

**Golden test.** `worklist.csv` matches the frozen file, apart from the listed deliberate changes.

## 7. Done means: acceptance figures

`radar/tests/test_acceptance.py` checks each figure from the pitch on the data room as of 31 October 2026:

| Figure | Expected | Source |
|---|---|---|
| Overdue invoices | 54, $633k, lanes as in the pitch table | Built; matches today |
| Unapplied receipts | $87k matched; 5 overdue invoices ($78k) Likely paid | Built (matcher) |
| Written disputes | 13 invoices ($306k): 3 Hold, 10 Check | Built |
| Failed cards | 16 ($16k); 5 reach write-off within 70 days | Built |
| Matcher back-test | 86.8% / 0 wrong / 11.3% Check / 2.0% unresolved | Re-derive (WP4) |
| At-risk renewals | 30 accounts, $766k | Re-derive (WP5) |
| Expansion accounts | 19 | Re-derive (WP5) |
| Stale billing contacts | 52 contacts at 40 active customers | Re-derive (WP8) |
| Payer name variants | 352 | Re-derive (WP4) |
| Junk leads | 5,961 flagged, none became an opportunity | Re-derive (WP7) |

A figure that cannot be reproduced with a defensible rule is reported to the COO with the number we did get. It is not forced.

## 8. Requirements traceability

| Requirement (PITCH.md) | Where | Verified by |
|---|---|---|
| "A small web app … presents five views"; "Before anyone calls a customer … they open Radar" | Section 3a (main deliverable), WP1, WP5–WP8 | Web app tests, acceptance run in the app, first users on day 3 |
| Clean-up on loading: master record, names, 352 aliases, domain matching, consistency checks | WP4 | Alias count, consistency rows in WP8 |
| Read-only; nothing written back; sends nothing | Ground rule 1, WP9 gate | Read-only tests |
| No new vendor; ticket text only via the sanitiser | Ground rules 2–3, WP1.1 | Sanitised-input tests |
| CSV exports swappable for APIs | `load.py` boundary | Code review |
| R1 Holds on evidence; how-to never freezes; solved citation goes to Check; other open ticket is Flag; categories unused | WP1.1, WP1.2, WP1.6 | Hold tests, escalation fixture |
| R2 Card lane, flow by day, countdown, person decides at 120, cannot stop 150, day-120 note, >$2,000 path | WP1.4, WP9 templates | Card tests; VP Finance confirmations |
| R3 Named top-50 owned by the VP Finance; 51–75 treated the same; drafts only; 45-day template never pre-filled | WP1.5, WP9 allowlist | Top-50 and template tests |
| R4 Lane, rule and evidence on every row; override with reason, name and date that survives; weekly report; over 15% rewritten; cautious default | WP1.3, WP1.8, WP2, WP3 | Override tests, `override_report.py` |
| R5 Stages 0/1/2; batch and auto-send as separate decisions; cost to the COO; her rules and lane names | WP1.6, WP2, WP9 | Config tab; WP9 only built on decisions |
| R6 Honest hours model; invoice count and time log recalibrate it; Check closure report | WP3, `check_report.py` | Shadow-week page |
| R7 Sanitiser on every export; 160-character snippet; first export read by eye; Google Sheet with worklist, overrides and Check-log tabs | WP1.1, WP1.2, WP2 | Sanitised-input tests; Support sign-off on day 1 |
| R8 Repeat-late outreach parked | Not built | Revisit after the time log |
| A tool people want to open: modern, accessible look | WP10 | Design tests, AA contrast check, screenshot review by the VP Finance and an account manager |
| Shadow-week protocol: five-invoice test, baseline guess, light overrides, no Python, daily updates leading with errors, end-of-week page | WP2 (Monday tab), WP3 | Monday session, daily updates |

## 9. What depends on people

The tool shows each missing item rather than guessing.

| Needed | Owner | What the tool does without it |
|---|---|---|
| Top-50 list confirmed | VP Finance | Banner on every view |
| Monthly invoice count | VP Finance | Time model marked "assumed volume" |
| What a write-off does to the account; whether the auto write-off is a Stripe setting; approval path above $2,000; card day count anchor (WP1.4) | VP Finance | Row text "to be confirmed"; day-120 note not rendered |
| Templates approved; day-8 and day-30 notes written | VP Finance | Nothing renders (it sends nothing in stage 0 anyway) |
| Sanitiser runner named; daily export | Head of Support | No ticket file means no run, and the COO is told the same day |
| Sender-list file for the Data fix list (WP8) | Head of Support | Unknown-sender fixes left out |
| The 10 solved disputes followed up | Finance and Support | Stay in Check |
| Time log | AR Specialist | Hours stay "assumed" |

## 10. Risks

- **Re-derived figures may not match the pitch.** The original analysis code is not in the repo. The mitigation is section 7's rule: report the gap, do not force it.
- **Escalation phrases may now miss a real escalation.** A how-to Flag is visible beside the draft and nothing sends in stage 0, so a miss shows up as a disagreement in the shadow week.
  - One known miss on the data room is T880142, "send something formal about the overcharging".
  - Many customers are law firms, so "attorney", "lawyer" and "solicitor" also turn up in ordinary questions (T880311). Support and the AR Specialist should review the phrase list after the shadow week. She can change it in the Config tab, and Support re-runs the sanitiser with it.
- **Disputes made by phone or through the account manager stay invisible.** Corbin Media's credit-note ticket does not cite its invoice. Her override is the remedy, and the override report shows how often it happens.
- **Exports arriving late each morning.** The runbook takes about 15 minutes, and a late input goes to the COO the same day.
- **The Sheet's protected ranges and Apps Script triggers depend on Workspace admin settings.** Check these on day 1.
- **Running locally means a setup on every machine.**
  - **Setup can stall people.** Python, Flask and Drive sync have to be installed for each person, and a non-technical user who hits a setup error may stop opening the app. Mitigation: the Radar team does each setup in person, and the launcher checks its prerequisites and says plainly what is missing.
  - **Customer data sits on each laptop,** because synced files are stored locally. This is no wider than today's Drive access, but each install should be on a managed, encrypted laptop.
  - **A shared internal server would remove both problems,** but it is a host. That decision goes to the COO with a cost estimate.

## 11. Not in this plan

These are as listed in the pitch: AI ticket answering (waits on a data processing agreement), faster lead response, a new CRM or data warehouse, repeat-late outreach, and API pulls.
