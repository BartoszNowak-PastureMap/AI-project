# Account Radar: demo video script (review copy)

**For:** Maya Lindqvist, COO of Ledgerline. Internal only: Google Drive, shared with Maya.
**Narrator:** the person who built Radar, speaking in the first person ("I") and addressing Maya as "you". "We" is used only for what the narrator and Maya did together, such as "the worklist we agreed on".
**Length:** anything from 5 to 10 minutes is acceptable; the target is about 7:30. There are 10 scenes and about 1,150 words of narration, roughly 7:30 at 160 words a minute. As recorded, the video runs 7:45. There is room to slow the voice down or add pauses without cutting anything.
**Data:** the data-room snapshot as of 31 Oct 2026. Every figure comes from the current run (`radar/out/drive/out/`) or from the named document. The figures table at the end lists the source of each one.
**Voice:** an offline AI voice (Piper, en_US-kusal, slowed slightly). Any beat can be replaced with a recording saved as demo/voice/<beat id>.wav. Numbers are written here as they will be spoken. The captions show them as digits.
**Screen:** the real app, light theme, 1920×1080. Profile "Priya Nair, AR Specialist" for scenes 2–7 and "Nadia Upton, Account Manager" at the end of scene 8. A cursor glides to each element as the narration names it. The yellow highlight box and the label are added in the recording only.

Scene 1 sets out Maya's six asks as a checklist. A strip along the bottom ticks each one off as its scene ends.

---

## Scene 0: Cold open · 0:00–0:20

**Answers:** why this matters, and what killed the last tool.

**On screen**
1. Title card over a blurred, slowly drifting Collections page. Large type: **$633,245 overdue · 54 invoices**.
2. Cross-fade to the title: **Account Radar**. Subtitle: "Collections, phase one · for Maya Lindqvist, COO · data as of 31 October 2026".

**Narration**
> Six hundred and thirty-three thousand dollars is overdue at Ledgerline, across fifty-four invoices. The last collections tool was switched off after six weeks, because it chased customers who had already paid. This is Account Radar: the collections worklist we agreed on, running on the thirty-first of October data.

---

## Scene 1: What you asked for · 0:20–0:46

**Answers:** "helps a little everywhere". Phase one is collections and nothing else.

**On screen**
Checklist card. Each line appears as it is spoken:
1. Don't chase customers who already paid
2. Don't chase customers who are disputing the bill
3. Give failed card payments an owner
4. Show Priya why, and let her correct it
5. Earn auto-send, don't assume it
6. Be honest about the 16 hours

The card shrinks into the progress strip at the bottom of the screen.

**Narration**
> You were clear about phase one. Collections, with cash matching underneath, and nothing else. Never chase a customer who has already paid. Never chase one who is disputing the bill. Give failed card payments an owner. Show Priya why each invoice landed where it did, and let her correct it. Earn automatic sending; don't assume it. And be honest about what it does to the sixteen hours.

---

## Scene 2: Priya's morning page · 0:46–1:25

**Answers:** where the data comes from, and stale data (what sank the last tool).

**On screen**
1. Home, signed in as Priya Nair. Highlight the five tiles, then the "Collections at a glance" bar. Stop above "Your work today".
2. The cursor clicks **Overdue $633,245**, which opens /collections. Highlight the header: "54 overdue invoices worth $633,245. Each invoice is in exactly one lane, with the rule that put it there and the evidence for it."
3. Slow pan across the lane tabs and the "Why it is in this lane" column.
4. Hard cut to the same page on the real-date instance. Highlight the red banner "This is not today's data…". Label: **Stale data never passes silently**. Cut back.

**Narration**
> Each morning, Radar reads the exports Ledgerline already has: billing, payments, CRM, usage and support tickets, with card and bank details stripped before they leave Support. It joins them per customer. One payment in five arrives under a different name, so Radar has learned three hundred and fifty-two payer-name variants.
>
> This is Priya's view. Every overdue invoice sits in exactly one lane, with the rule that put it there and the evidence behind it.
>
> If the exports are stale, the run stops, and any page showing old data says so in red. Stale data is what sank the last tool.

---

## Scene 3: Already paid · 1:25–2:10 · ticks ask 1

**Answers:** "chasing customers who'd already paid is what killed our last collections tool."

**On screen**
1. Click the **LIKELY PAID** tab (5 invoices).
2. Open **Evidence →** on Jessop & Orwell Agency, INV-25784, $62,688. Highlight "Receipt PAY-65750 $62,688 ACH on 2026-10-17 … memo 'Jessop payment' … is unapplied" and "Apply the receipt in QuickBooks. Do not chase."
3. Close the drawer and scroll to **Receipts waiting to be applied**. Label: **$87,335 unapplied · $78,348 pays "overdue" invoices**.
4. Cut to /reports#models, the receipt matcher back-test bar. Label: **2,559 past receipts · 88.0% right invoice · 0 wrong**.
5. Back on /collections, the Kingsway rows: P1 INV-25469 and K1 INV-25852, both $5,100. Highlight "matches this amount but was assigned to an older invoice." Label: **Not sure → Check, never Send**.

**Narration**
> First: never chase someone who has already paid. Jessop and Orwell owe sixty-two thousand, six hundred and eighty-eight dollars. But an A-C-H payment for exactly that amount arrived on the seventeenth of October, memo "Jessop payment", and was never applied. So it's Likely paid: apply the receipt, don't chase.
>
> Across the ledger, eighty-seven thousand dollars sits in the bank unapplied, and seventy-eight thousand of it pays invoices still marked overdue.
>
> I tested the matcher on two thousand, five hundred and fifty-nine past receipts. Eighty-eight percent found the right invoice. Not one found a wrong one. When it can't be sure, like Kingsway's single payment against two identical invoices, it doesn't guess. It sends the second one to Check.

---

## Scene 4: Disputes · 2:10–3:30 · ticks ask 2

**Answers:** holding on any open ticket was too blunt; and the solved-but-unpaid disputes.

**On screen**
1. Click the **HOLD** tab and open the evidence for Westbrook Engineering Group, INV-25730, $47,904. Highlight the ticket text: "Open ticket T880739 (Billing, pending) cites INV-25730…", and the subject "Implementation fee was meant to be waived". Then highlight the action "Tell the account manager. Resume only when they say so." and "The 45-day FINAL NOTICE template is never used."
2. Overlay card with two columns:
   - **Hold, on evidence:** the ticket cites the invoice, or uses escalation language (legal action, regulator, chargeback, cancelling).
   - **Flag:** any other open ticket. It shows beside the reminder; Priya decides.
3. Click the **FLAG** tab and open Harbor Engineering Group (T880229, How-to: the timer shows "NaN:NaN"). Highlight "Does not cite this invoice." and "Read the ticket, then send or hold. Your call." Label: **Nothing freezes**.
4. Click the **CHECK** tab and open Castell Engineering, INV-25764. Highlight "now SOLVED … we wont be paying the difference" and "Support closed it but nothing shows the invoice was corrected." Then pan down the other Check rows: Riverside Partners $60,576 (seats billed twice after a workspace merge), Ellery Consulting (sales tax at the old address), and Delacroix, Jessop & Co.
5. Back to the lane bar. Label: **14 invoices · $309k · 49% of overdue dollars · written dispute about that invoice**, with a smaller line under it: "was 13 · $306k: tickets now counted from each invoice's issue date". The CHECK segment pulses.

**Narration**
> Second: never chase a customer who is disputing the bill. Finance can't see support tickets, so now the ticket sits beside the invoice. Westbrook's open ticket cites this exact invoice: the implementation fee was meant to be waived. So it's on Hold, and the account manager hears first.
>
> You were right that holding on any open ticket was too blunt. A hold now needs evidence: the ticket cites the invoice, or uses escalation language like legal action or a chargeback. Anything else is a Flag. Harbor Engineering's ticket is about a timer display: Priya sees it beside the reminder and decides. Nothing freezes.
>
> Then the most useful thing the join found. Castell Engineering was billed for a plan they had already left, and wrote that they won't be paying. Support closed the ticket, but nothing shows the invoice was fixed. Fourteen overdue invoices, three hundred and nine thousand dollars, almost half of everything overdue, carry a written dispute about that very invoice. That's one more than I first told you: counting tickets back to each invoice's issue date found another. Those are wrong invoices, not slow payers. That's why Check is the biggest lane: not a chase, one question to confirm first. This week measures how fast they close.

---

## Scene 5: Failed cards · 3:30–4:15 · ticks ask 3

**Answers:** failed cards had no design; a person must decide each write-off; the day-120 note must read as help.

**On screen**
1. Click the **CARD FAILED** tab (16 invoices). Highlight the red "write-off in Nd" countdown pills.
2. Scroll to **Card write-offs in the next 70 days** (5 rows; Northgate Creative "1d", as of 31 Oct).
3. Highlight Eastman Engineering, $3,264: "Above $2,000: write-off approval path to be confirmed by VP Finance."
4. Timeline card: retries day 0–7 → note day 8 → note day 30 → call day 60 → review day 120 → **a person decides** before day 150.
5. Note card showing the day-120 text, with the tag "Draft, with the VP Finance for approval":
   > Hi {first name}, the card we have on file for {company} hasn't gone through for invoice {number} ({amount}). We'd like to help get this sorted: you can update your card here, or reply and we can switch you to bank transfer or split the payment. Nothing is changing on your account in the meantime.

**Narration**
> Third: failed card payments. Every one of the hundred and forty-four write-offs since twenty twenty-two was a card invoice. The billing engine's retries recover what they can within ten days, and after that, nobody followed up.
>
> Now failed cards have their own lane, with dated steps: a personal note on day eight, another on day thirty, a call on day sixty, and a review on day one hundred and twenty. A countdown shows the days left before write-off, and a person decides every one. Anything over two thousand dollars, like Eastman Engineering, is flagged for the VP Finance.
>
> And the day one-twenty note reads as help, not a warning: the tone you asked for.

---

## Scene 6: Top accounts, and correcting the tool · 4:15–4:57 · ticks ask 4

**Answers:** can the person running it see why, and correct it themselves?

**On screen**
1. Click the **TOP-50** tab. Highlight Thornfield Consulting Group: "ARR rank 53: just outside the named top-50, treated the same (buffer to rank 75)." and "Draft for a person to read and send. Never auto-send."
2. Open the evidence for Ellery Achebe Chartered Accountants (CARD lane). Highlight the amber pill "Stale billing contact on file: Bianca Sinclair. Use Signe Abbott."
3. **Illustration** (demo copy only, labelled on screen "Illustration: example override"): the Riverside Consulting Group row, INV-25885, now shows a HOLD pill with "rule said STANDARD", the reason "Customer disputed this by phone with Maria Yardley on 30 Oct", and "Priya Nair". Then scroll to **Overrides from the Sheet**, where the same row is listed.

**Narration**
> Your largest accounts always get a person. Top-50 invoices are drafted, never sent automatically, and the line has a buffer: Thornfield, ranked fifty-three, is treated the same. Radar also spots stale contacts. Ellery Achebe's billing contact has left, so it names who to write to instead.
>
> And when Priya knows something Radar can't, like a dispute raised by phone, she corrects it. In her sheet she moves the invoice to Hold, with a required reason. Next morning, Radar shows her lane, her reason, her name, and what the rule said. Every override counts in the weekly report, and any rule overridden more than fifteen percent of the time gets rewritten.

---

## Scene 7: Earning automation, and the honest numbers · 4:57–5:45 · ticks asks 5 and 6

**Answers:** the read-only vs auto-send contradiction; 16 hours to under 5; monthly cost.

**On screen**
1. Stage-ladder card:
   - **0 Shadow** (you are here): sends nothing, and Priya's time log runs alongside.
   - **1 Batch approval:** the Standard lane approved in one click.
   - **2 Auto-send:** 7-day reminders, courtesy reminders, and the day-8 and day-30 card notes. Gates: overrides under 5% for 4 weeks · no complaints · VP Finance signs off templates · account managers told first.
   - A red bar across all three stages: **Top-50 · Hold · Flag · Check never send by themselves**, with the tag "enforced in code".
2. Hours card: a bar for **16 h today** and a bar for **≈ 8 h modelled**, tagged "all minutes assumed · replaced by Priya's log this week".
3. Cost line: **No AI · no per-message fees · existing exports + Google Workspace**.

**Narration**
> Automation is earned. Today Radar runs in shadow: it sends nothing, and Priya logs her time alongside. Stage one is one-click approval of the Standard lane. Stage two lets routine reminders and the early card notes send themselves, but only after overrides stay under five percent for four weeks, with no complaints, templates signed off by the VP Finance, and account managers told first. Top-50, Hold, Flag and Check never send by themselves. That's enforced in the code.
>
> On hours, my model takes collections from sixteen hours a week to about eight. That's half, and it rests on assumed minutes. This week, Priya's own log replaces them. Running cost: no AI, no per-message fees, just the exports and the Google Workspace you already have.

---

## Scene 8: Already built, parked · 5:45–6:50

**Answers:** expansion potential, framed as "parked until collections proves itself", not as more scope. These views serve Maya's own teams.

**On screen**
1. Chapter card: **Already built · parked until collections proves itself**.
2. Type "Castell Engineering" in the top search; it jumps to /customer/C1045. Highlight the seat ring (39%, red), the seat-use chart falling below the dashed 50% line, and the health reasons (seat use +3, overdue invoice +1, NPS 6 +2). Then highlight the CHECK pill on the unpaid invoice and the renewal date 2027-02-23.
3. /renewals: highlight the tiles **123 renewing · 33 red · 30 under half their seats ($765,720 ARR) · 19 expansion**, then the note "39 of 43 recent churners…".
4. Click the **Expansion: every seat in use (19)** tab and pan down the list.
5. /leads: highlight the tiles (Real prospects 145 · Existing customers 30 · Junk 105 · Rule precision 100.0%), then scroll to "How the rules were checked": 14,573 leads, 6,130 flagged, the green pill "0 flagged leads became an opportunity". Keep the Fit % column out of frame.
6. /fixes: the "Stale billing contact 40" tab and two rows.
7. The profile switches to Nadia Upton, Account Manager. Home now shows "Your work today": renewals at risk, her customers' overdue invoices, and leads waiting for her.

**Narration**
> Everything so far is phase one. The same join already powers more: built, and parked until collections proves itself.
>
> Any customer is one search away. Castell Engineering: under forty percent of seats in use, a detractor score, the disputed invoice, and a renewal in February. What took ten minutes across four systems is one page.
>
> The renewal radar ranks the hundred and twenty-three renewals of the next four months by risk. Thirty use less than half their seats: seven hundred and sixty-six thousand dollars of A-R-R. That signal matters. Thirty-nine of the last forty-three customers who left were under half, three months before.
>
> Nineteen accounts use every seat they pay for: ready for an expansion conversation.
>
> Lead triage sets junk aside and sends existing customers to their account manager. Tested on fourteen thousand, five hundred and seventy-three past leads, every lead it set aside was junk.
>
> The data-fix list gives Sales Ops forty stale billing contacts.
>
> And every team gets its own morning list. This one is Nadia's.

---

## Scene 9: What's next · 6:50–7:30

**Answers:** expansion potential, and what Maya receives next.

**On screen**
1. Roadmap card in three columns:
   - **Live, in shadow:** Collections (FIN-1) · Cash matching (FIN-2)
   - **Built, ready to switch on:** Customer page (OPS-3) · Renewals (CS-2) · Health (CS-3) · Expansion (CS-5) · Lead triage (SAL-1) · Data fixes (OPS-2). Footer: "≈ 58 h/week spent on these jobs today".
   - **Next, on the same data:** Weekly metrics digest (OPS-1) · Business-review prep (CS-4) · Forecast inputs (FIN-7) · Low-score alerts (SUP-5)
2. End card: **Friday: one page.** Priya's measured hours vs 16 · override rate by lane · how the Check cases closed. All six checklist ticks are shown in the strip.

**Narration**
> So here's the shape of it. Collections and cash matching are live, in shadow. The customer page, renewals, health, expansion, leads and data fixes are built and ready to switch on, for work that takes about fifty-eight hours a week across your teams today. And the same data can feed what's next: the weekly metrics digest, business-review prep, forecast inputs, and alerts on low satisfaction scores.
>
> On Friday you'll get one page: Priya's measured hours against the sixteen, the override rate by lane, and how the Check cases closed. That's the evidence for your next decision.

---

## Figures and where they come from

At build time `facts.py` re-reads every figure from the run, so narration and screen cannot drift apart.

| Figure in the script | Value | Source |
|---|---|---|
| Overdue | $633,245, 54 invoices | `worklist.csv` (sum, count) |
| Last tool switched off after six weeks | Paidly, 2025 | `ledgerline-data-room/docs/tool_stack.md:24` |
| Payer-name variants | 352 | `run.json` acceptance |
| One payment in five under a different name | 20% | `PITCH.md:42` |
| Jessop & Orwell | INV-25784, $62,688; PAY-65750 ACH, 17 Oct, memo "Jessop payment" | `worklist.csv`, `receipts.csv` |
| Unapplied receipts | $87,335 in 7 receipts; $78,348 pays 5 overdue invoices | `receipts.csv`, `run.json` acceptance |
| Matcher back-test | 2,559 receipts; 88.0% right; 0 wrong; 11.2% Check; 0.8% unresolved | `run.json` matcher_backtest |
| Kingsway | PAY-65805 $5,100; INV-25469 (P1) and INV-25852 (K1) | `worklist.csv` |
| Westbrook | INV-25730, $47,904, T880739 cites it | `worklist.csv` |
| Hold rule | ticket cites the invoice, or uses an escalation phrase | `radar/sanitise_tickets.py`, `run.json` config |
| Harbor Engineering | Flag F1, T880229 How-to, "NaN:NaN" | `worklist.csv`, `customer_tickets.csv` |
| Castell | INV-25764 $6,324, T880849 solved, "wont be paying the difference" | `worklist.csv` |
| Written disputes | 14 invoices, $309k (3 Hold, 11 Check); 49% of overdue dollars. Was 13 / $306k: INV-25539 added once tickets are counted from the invoice's issue date | `run.json` acceptance (14 / $309k, with its note) ÷ $633,245 |
| Card write-offs | all 144 since 2022 were card invoices; recoveries within 10 days | `PITCH.md:34` |
| Card steps | day 8, 30, 60, 120; write-off at 150 | `run.json` config |
| Eastman Engineering | $3,264, above the $2,000 approval line | `worklist.csv` |
| Day-120 note | draft text | `radar/config/templates/card_day120_help_note.md` |
| Thornfield | ARR rank 53, buffer to rank 75 | `worklist.csv` |
| Stale contact | Ellery Achebe: "Use Signe Abbott" | `worklist.csv` |
| Override rewrite threshold | 15% | `run.json` config `override_rewrite_threshold` |
| Stage 2 gates; never-send lanes | as listed | `COO_DISCUSSION.md`; `radar/lib/stages.py:21,36` |
| Hours | 16 h today → 8.1 h with the worklist, 7.7 h with auto-send, all minutes assumed | `run.json` time_model.on_baseline |
| Castell customer page | 38.7% seat use, NPS 6, 6 risk points, renews 2027-02-23 | `customer_facts.csv` |
| Renewals | 123 renewing; 33 red; 30 under half their seats, $765,720 ARR; 19 expansion | `renewals.csv`, `run.json` |
| Churn back-test | 39 of 43 churners under half their seats 3 months before leaving | `run.json` churn_backtest |
| Lead back-test | 14,573 leads; 6,130 flagged; 100% precision; 0 became an opportunity | `run.json` lead_backtest |
| Stale billing contacts | 40 | `fixes.csv` |
| Hours spent today on the parked jobs | 58 h/week (OPS-3 12, CS-2 12, CS-3 6, CS-5 3, SAL-1 22, OPS-2 3) | `ledgerline-data-room/docs/processes.md` |

## Kept off screen, on purpose

These are all true, but each needs context the video doesn't have room for.

- **The /reports acceptance table.** It has "differs" pills and internal codes such as WP1.6.
- **Anything still empty until shadow week.** That covers /reports/week, the Check-log and time-log sections, and the override rates.
- **The Leads "Fit %" column.** It reads as a low score.
- **Notes about card templates.** The card rows say "template not yet written". The drawer is closed before the action text is legible.
- **Limits of the parked views.** Cash isn't applied back into QuickBooks, leads run once a morning, and fixes aren't written back. None of these is claimed otherwise.
- **The 19 processes Radar doesn't touch.**

## Decisions made

1. **The example override in scene 6 is shown.** It is seeded into the demo copy only and labelled "Illustration: example override" on screen. It is the only thing in the video that isn't real run data.
2. **Corbin Media is left out.** Its "credit-note" ticket (T880691) asks about the customer's own client's credit note, so it isn't a dispute about Corbin's bill.
3. **The change in the dispute count is acknowledged** in scene 4, in both the narration and the on-screen label (13 / $306k → 14 / $309k).
4. **The narration speaks to Maya directly.** The narrator is the person who built Radar, speaking as "I", not as a team or as the company.
