# Ledgerline: what is holding growth back, and what we can build in a day

All figures are computed from the Ledgerline data room as of 31 October 2026. The process codes (FIN-1, CS-3 and so on) refer to `ledgerline-data-room/docs/processes.md`.

## Summary

Ledgerline is not short of leads or tools. It is short of a **joined-up view of each customer**. Money, product usage and support live in four systems that nobody can see together. As a result:

- the company loses customers it could have seen coming,
- it chases customers who have already paid or are in dispute, and
- its only SDR spends their day reading spam.

We propose **Account Radar**: an app, buildable in one day, that joins the existing data exports into one view of each customer and turns that view into daily work lists for finance, account management and sales. It starts read-only and earns the right to send reminders in stages (see "Requirements agreed with the COO").

**Status:** the COO has accepted the pitch. The collections worklist, the first release, is built and runs on the real overdue ledger (`radar/`). The other views follow.

## The critical problems, ranked by money at stake

### 1. Customers leave through low adoption, and nobody sees it coming
*CS-2 Renewal preparation, CS-3 Account health, CS-5 Spotting expansion*

- "Low adoption" is the most common churn reason: **22 of 56** customers lost since January 2025.
- In 2026 so far, churn and contraction removed **$469k** of ARR, against **$598k** of new ARR won. Most of what sales brings in walks out of the back door.
- One signal predicts churn almost perfectly. **39 of 43** recent churners were using fewer than half their paid seats three months before they left. Only 63 of 384 active accounts are below that line.
- **30 active accounts are below 50% seat use today and renew by February 2027. Together they are worth $766k ARR.** Account health is currently judged by gut feel, and most churned customers were marked green the quarter before they left.
- The opposite signal is missed too: **19 accounts** use every seat they pay for, and nobody is told they are ready to expand.

### 2. Cash collection is getting worse, and finance chases the wrong customers
*FIN-1 Collections, FIN-2 Cash application, FIN-6 Renewal invoicing*

- Receivables are **$1.43M**, up 14% on a year ago. **$633k is overdue** across 54 invoices. The board already names this as the main risk to cash.
- **$87k has arrived in the bank but is not matched to an invoice.** $78k of it pays invoices that are still being treated as overdue, so finance is chasing customers who have already paid.
- **13 of the 54 overdue invoices ($306k, 48% of overdue dollars) have a written dispute about that very invoice** in a support ticket: 3 are still open (Westbrook, Wexler Media, Brandt Ashby) and **10 were marked solved while the invoice stayed unpaid**. Two customers wrote that they would not pay until the invoice was fixed, and support closed both tickets within hours. This says part of the overdue problem is **wrong invoices, not slow payers**, and no amount of chasing fixes that. Finance cannot see Zendesk, so it chases them anyway. We cannot tell from the files whether these invoices were later corrected, which is why the tool asks a person to confirm rather than hold.
- Failed card payments are rarely followed up. **Every one of the 144 write-offs since 2022 is a card invoice**, $71k in 2025. After the March 2026 billing-engine change 47% of first-time card failures still end unrecovered (55% before). All recoveries happen within 10 days, so the engine's retries work, and after that nobody follows up. That is about $36k a year: modest in dollars, but 30% of overdue invoices by count. **16 failed-card invoices ($16k) are open now, and 5 of them hit the automatic write-off within 70 days.**

### 3. The root cause: customer data is split across four systems with no join
*OPS-3 "What do we know about this customer?", OPS-2 Record clean-up, OPS-1 Weekly digest, FIN-4 Board pack*

- There is no data warehouse and no BI tool. Finance has no access to Zendesk, and support has no access to QuickBooks.
- Answering "what do we know about this customer?" takes about ten minutes across HubSpot, Zendesk, QuickBooks and the admin panel. That adds up to roughly 12 hours a week company-wide, and people often skip it before calls.
- **Records disagree wherever there is no shared ID:**
  - **Bank payer names:** 20% of payments arrive under a name that differs from the customer record, for example "HUME" for Hume Consulting. That is why cash application lags three to five days.
  - **Lead company names:** 64 existing customers filled in a sales form under a different spelling of their name.
  - **Ticket senders:** 471 of 1,041 support tickets came from people who are not in the contacts list.
  - **Billing contacts:** 52 billing contacts at **40 active customers** have left their firm but still receive invoice emails.

### 4. The SDR's time goes on junk leads, not on slow replies
*SAL-1 Inbound lead qualification*

- The board worries about speed to lead. The median first reply is about 17 hours, but in four years of data **conversion does not change with reply speed**: 4.5% of leads answered within 1–4 hours became opportunities, against 4.4% answered after more than a day.
- The real waste is volume: **42% of 2026 leads, about 135 a month, are junk.** They are spam, test entries, students, vendors, competitors, repeat submissions and existing customers. One SDR reads every one by hand.
- Existing customers who ask for something, such as "Renewal quote please…", wait in the sales queue instead of reaching their account manager.
- **Simple rules catch this safely.** We tested them on all 14,573 historical leads against the SDR's own labels. They flagged **5,961 leads, every one of them junk** (100% precision), and caught 96% of all junk. **None of the flagged leads ever became an opportunity.**

### 5. Support is stretched (real, but not today's fix)
*SUP-1 Triage, SUP-2 Answering, SUP-3 Help centre*

- Only about 67% of tickets meet the response target. The one-hour Enterprise commitment, which is written into contracts, was missed on **55 of 233** Enterprise tickets (24%).
- 23% of tickets are never categorised, and 87 of 120 help articles predate the March 2026 billing-engine rewrite.
- An AI assistant that reads tickets is **not a one-day job**. Support policy (`docs/sla_policy.md`) forbids sending ticket content to a new vendor without a data processing agreement approved by legal, because tickets contain card fragments, bank details and customers' client lists.

## The pitch: Account Radar

> Before anyone calls a customer, chases an invoice or prepares a renewal, they open Radar.

Account Radar is a small web app that reads the exports Ledgerline already produces: customers, contracts, invoices, payments, AR aging, tickets, usage, NPS and leads. It joins them per customer and presents five views.

**Clean-up is built into loading.** Before anything is shown, Radar works out which customer each record belongs to:
- It treats the customer list as the master record.
- It standardises company names: case, punctuation, "&" against "and", and suffixes such as "Group" or "LLP".
- It learns **352 name variants** from past payments, so "HUME" resolves to Hume Consulting.
- It matches leads and ticket senders by email domain rather than by the company name someone typed.
- It checks that plan, seats and ARR agree between the customer list, the contracts and the usage data.

| View | Who uses it | What it shows |
|---|---|---|
| **Customer 360** | Everyone (OPS-3) | One page per customer: plan, ARR, renewal date, account manager, seat-use trend, open tickets, unpaid and failed invoices, latest NPS, and a red/amber/green health badge. |
| **Collections worklist** (built) | AR Specialist (FIN-1, FIN-2) | Every overdue invoice in exactly one lane, with the rule that put it there and the evidence:<br>• **Likely paid**: apply receipt PAY-xxxx<br>• **Hold**: a ticket cites this invoice and is still open<br>• **Check**: confirm before chasing (a solved dispute, or a receipt that could pay two invoices)<br>• **Top-50 or near it**: a person writes<br>• **Card failed**: its own flow with a write-off countdown<br>• **Flag**: another open ticket, shown beside the draft<br>• **VP review**: 45-day stage<br>• **Standard**: the 7 or 21-day reminder |
| **Renewal radar** | Account Managers, Head of CS (CS-2, CS-3, CS-5) | Renewals due in the next 120 days, ranked by risk. Risk comes from seat use under 50%, open tickets, overdue invoices and detractor NPS scores. Accounts using every seat are flagged as expansion. |
| **Lead triage** | SDR, Account Managers (SAL-1) | Each new lead goes to one of three lanes:<br>• **Junk**, with the reason shown<br>• **Existing customer**, sent to their account manager<br>• **Real prospect**, sent to the SDR, ranked by fit and routed by the playbook's company-size rule<br>Junk is set aside, never deleted, and the SDR can override any flag. |
| **Data fix list** | Sales Ops Analyst (OPS-2) | A downloadable to-do list:<br>• stale billing contacts, each with a suggested replacement<br>• unknown ticket senders to add as contacts<br>• new payer names to confirm<br>• company names that differ between systems<br>• failed consistency checks<br>Confirmed fixes feed back into the matching. |

### Why this, and why first

- **It goes after the money.** About $766k of ARR renewing with low usage, $633k overdue, and $87k already received but unapplied.
- **It fixes the shared root cause** (no joined view of the customer), not one symptom.
- **It takes manual work off people.** The processes it covers take about 69 hours a week today. For collections (FIN-1, 16 hours a week) the committed target is about **half**, not more (see below).
- **It is safe on day one.**
  - It starts read-only, so nothing is written back to HubSpot, Stripe or QuickBooks, and it sends nothing, until a person has seen it work.
  - No customer data goes to a new vendor, so the data processing rule does not apply. Ticket text reaches Finance only through the sanitising step.
  - No integration project is needed.
- **It grows with the company.** The CSV exports can later be swapped for API pulls (HubSpot, Stripe, QuickBooks, Zendesk) without changing what people see.

### What we are not doing today, and why

| Idea | Why not today |
|---|---|
| AI ticket answering | Blocked until legal approves a data processing agreement. Worth starting that approval now. |
| Faster lead response | The data shows reply speed does not change conversion. Removing junk from the queue is the better lever. |
| New CRM or data warehouse | Weeks of work, not one day. |

## Requirements agreed with the COO

**1. Holds rest on evidence, not on any open ticket.**
- A how-to question must never freeze an invoice.
- **Hold** only when a ticket cites that invoice's number, or contains the SLA policy's escalation words (legal, regulator, chargeback, cancel).
- A ticket that cited the invoice and was then marked solved goes to **Check**, not Standard.
- Any other open ticket is a **Flag**: shown beside the draft, never a freeze.
- Ticket categories are not used for this. 23% of tickets are untagged, and only 10 of 185 Billing-tagged tickets cite the customer's own invoice.

**2. Failed cards are their own lane, and a person decides each write-off.**
- **Flow:**
  - Days 0–7: the billing engine retries, and we stay out of it.
  - Day 8: a personal "update your card" note to the billing contact.
  - Day 30: a second note.
  - Day 60: a call, for Growth accounts.
  - Day 120: a review queue where a person decides each write-off, after the help note below goes out.
  - Day 150: the automatic write-off. The tool shows a countdown and cannot switch it off.
- **Day-120 note** (reads as help, not as a warning; Finance to approve):
  > Hi {{first_name}}, the card we have on file for {{company}} hasn't gone through for invoice {{invoice_number}} ({{amount}}). We'd like to help get this sorted: you can update your card here {{link}}, or reply and we can switch you to bank transfer or split the payment. Nothing is changing on your account in the meantime.
- The last sentence must stay true at day 150. **The VP Finance confirms what a write-off does to the account.** If something changes, the sentence changes.
- The COO believes the automatic write-off is a Stripe dunning setting Finance owns, so no engineering is needed. The VP Finance confirms.
- Write-offs above $2,000 are expected to go to the VP Finance with the COO. The VP Finance confirms. The only open invoice above $2,000 today is Eastman Engineering ($3,264).
- The day-8 and day-30 notes are still to be written.

**3. Top-50 accounts are a named list, and no reminder goes to them unread.**
- The list is `radar/top50.csv`, owned by the VP Finance, who confirms it.
- Accounts ranked 51–75 by ARR are treated the same, because ranks 50 and 52 differ by $2,000.
- Drafts only, never auto-sent.
- The existing 45-day "FINAL NOTICE" template threatens suspension and collections, which policy reserves for the VP Finance. It is never pre-filled, and that stage goes to the VP Finance until a rewrite is approved.

**4. The person running it can see why, and correct it.**
- Every row shows its lane, the rule that fired and the evidence: a ticket ID with a quote, a receipt ID with amount and memo, or the top-50 rank.
- An override needs a reason, is saved with name and date, and survives the next run.
- A weekly report shows overrides by rule. A rule overridden more than 15% of the time is rewritten.
- **Cautious default:** an invoice reaches Standard only by passing every check. Anything ambiguous goes to Check, never to a send.

**5. Automation is earned in stages.**

| Stage | What happens | Moves on when |
|---|---|---|
| 0. Shadow, one week at least | The tool sends nothing. Priya works as normal, and we compare. | Lanes match her decisions, and we have her time log. |
| 1. One-click batch | The person approves the Standard lane in one action. | Overrides stay low. |
| 2. Auto-send | Courtesy and 7-day Standard reminders, plus the day-8 and day-30 card notes, go out by themselves. | Overrides under 5% for four weeks, no complaints, the VP Finance signs off the templates, and account managers are told first, as policy requires. |

Top-50, Hold, Flag and Check never auto-send. Stage 2 needs a Gmail or HubSpot send connection, which is a second-week build and not part of the first release.

**Decision rules (COO):**
- **Batch approval and auto-send are separate decisions.** The COO makes each one only after seeing the shadow-week numbers: the override rate, how quickly Check cases close, and the AR Specialist's measured minutes against the 16 hours.
- **Cost:** if the send connection or anything later carries a monthly cost, the estimate goes to the COO before we commit. The shadow week adds none: standard-library Python, no new vendor, and a Google Sheet inside the existing Workspace.
- **Ownership:** the tool only works if the AR Specialist sees it as her tool. Before Monday, someone who works with her checks that she is comfortable running the shadow week. She can change the rules and the lane names, and she owns the overrides.

**6. No made-up numbers.**
- The COO asked for 16 hours a week down to under 5, a 70% cut. We cannot support that.
- **The honest commitment is about half: roughly 16 hours down to roughly 9.** Auto-send alone saves about an hour of that, because calls, payment plans, escalations and review are what remain.
- The model uses our assumed minutes per step and must be recalibrated. The invoice volume itself is in doubt: the ledger shows about 125 invoices a month and the process document says 450.
- **Two inputs recalibrate it:** the real monthly invoice count from QuickBooks, and the AR Specialist's one-week time log. One line per touch: type, minutes, and whether it was top-50, disputed or card.
- **At the end of the shadow week we report how many Check cases closed in a minute and how many dragged.** That decides whether this reaches 70% or stays a sharper worklist.
  - Cases that close fast as "no issue" can move to Standard under a stricter rule.
  - Cases that need a credit or reissue stay slow. They are a billing-quality problem, not a collections-speed one.
  - The report is `radar/check_report.py`, fed by `radar/check_log.csv`.

**7. Data handling.**
- Support runs `radar/sanitise_tickets.py` on every Zendesk export before it reaches Finance. Finance receives a 160-character redacted snippet only, plus the invoice IDs and escalation words found in the full text. Full ticket text never leaves support.
- The redaction was tested on made-up strings, and the real tickets in the data room contain no card or bank details. Support reads the first real export by eye before it is shared.
- The worklist lives in Google Workspace, as a Google Sheet with worklist, overrides and Check-log tabs. No new host.

**8. Parked until the shadow week shows whether it replaces calls.**
- **Repeat-late outreach:** 71 customers account for 84% of call-stage invoices, and 20 of them for 45%. The lever is moving cheque payers to ACH or autopay in one conversation each.
- It is extra work at first. Roughly 14 weeks to pay back on the top 20 if every one converts, using our assumed minutes. It waits for the time log.

**Open items and owners**

| Item | Owner |
|---|---|
| Confirm the top-50 list, **by Monday**; what a write-off does to the account; whether the auto write-off is a Stripe setting Finance owns; approval path above $2,000 | VP Finance |
| Real monthly invoice count, **to the Account Radar team by Monday** | VP Finance (asked by the COO) |
| One-week time log | AR Specialist (Priya) |
| Name someone to run the sanitiser each morning, **by Monday**; then the daily sanitised ticket export | Head of Support (asked by the COO) |
| Approve the card and reminder templates; write the day-8 and day-30 notes | VP Finance |
| Set up the Google Sheet and its tabs **so the AR Specialist never touches Python** | Account Radar team |
| Check what became of the 10 solved disputes: credited, reissued or still wrong | Finance and Support |

## Shadow-week protocol

The COO has approved moving to implementation. The shadow week runs as follows.

**Monday morning with the AR Specialist (about 45 minutes).**
- Her agreement, and her objections to any lane or rule.
- **The five-invoice test:** she picks five overdue invoices she knows well, and we check the lane and reason the tool gave each.
- **Her baseline guess** of how the 16 hours split by step, recorded before she sees the lanes.
- How to keep her time log.
- **Protected if time gets squeezed:** the five-invoice test and the baseline guess are the two parts the COO wants kept.

**Overrides: the lighter version.**
- She does not decide every invoice twice. She marks agree or disagree only on the rows she touches, and an override still needs a reason.
- Deciding every invoice twice while logging every touch is too heavy a week for someone already at 16 hours. If the exercise feels like extra work, she will judge the tool by that.

**She never touches Python.** The Google Sheet is her only interface. Someone else runs the script each morning, and Support's sanitiser owner supplies the ticket export.

**Before Monday (asked by the COO).**
- The VP Finance confirms the top-50 list and gets the real invoice count to the Account Radar team.
- The Head of Support names someone to run the sanitiser each morning.

**Updates to the COO during the week.**
- Short, and each one **leads with what the tool got wrong**, then what went right.
- **If something blocks us, we message the COO the same day and do not work around it.** Examples: exports arriving late, or Support not naming a sanitiser owner by Monday.

**End of week: one page for the COO.**
1. **The AR Specialist's measured hours against the 16**, using her log.
2. **The override rate by lane.**
3. **How the Check cases closed:** how many in a minute, how many dragged, and what the quick ones turned out to be.

These are the numbers the COO uses to decide on batch approval and on auto-send, as two separate decisions.

## What the collections worklist shows on the real ledger

As of 31 October, 54 overdue invoices worth $633k.

| Lane | Invoices | Dollars |
|---|---|---|
| Check | 11 | $236k |
| Standard reminder | 10 | $120k |
| Top-50 or near it | 3 | $93k |
| Likely already paid | 5 | $78k |
| Hold | 3 | $75k |
| Card failed | 16 | $16k |
| Flag | 4 | $7k |
| VP review | 1 | $3k |
| Wait (before day 7) | 1 | $5k |

- Only 19% of overdue invoices (10 of 54) are Standard, so the share that could ever send by itself is lower than first assumed. The hours effect is small, because calls and review are what remain.
- **Receipt matcher:** back-tested on 2,559 historical bank receipts with the invoice ID hidden.
  - 86.8% matched the right invoice, with none matched to the wrong invoice.
  - 11.3% have several invoices with the same amount, so they go to Check.
  - 2.0% have a payer name it cannot resolve, so they go to a person.
  - A looser name rule mis-assigned 4 receipts to the wrong customer, all on truncated names such as "NORTHGATE CONSULTING", and was removed.
- **Known gaps:**
  - Disputes raised by phone or through the account manager are invisible to it.
  - Corbin Media has a credit-note ticket that does not cite the invoice, so it stays in Standard.
  - Rosales has two invoices that should go out as one message.

## One-day build plan

**Stack:** the collections worklist is built in plain Python (standard library only) and reads the CSV exports. Delivery is a Google Sheet. The other views follow; Streamlit or a similar tool is an option for them.

| Hour | Work |
|---|---|
| 1 | Load all exports |
| 2 | Identity resolution: name standardisation, learned aliases, domain matching, consistency checks |
| 3 | Payment-to-invoice matcher and collections actions |
| 4 | Health score, expansion flags and lead triage rules (all already tested in this analysis) |
| 5–7 | The five views |
| 8 | Check against the figures in this document, then demo |

**Done means** the app reproduces this document's numbers:
- 54 overdue invoices worth $633k, in the lanes shown above
- $87k of unapplied receipts matched to their invoices, with 5 overdue invoices ($78k) marked likely paid
- 13 invoices ($306k) with a written dispute: 3 on Hold and 10 on Check
- 16 failed-card invoices ($16k), with 5 hitting the write-off within 70 days
- 30 at-risk renewals worth $766k
- 19 expansion accounts
- 40 customers with stale billing contacts
- 5,961 junk leads flagged, with no real opportunity among them
