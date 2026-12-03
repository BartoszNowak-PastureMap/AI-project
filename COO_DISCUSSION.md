
* Maya
Hi, Maya here. I am around all day, so ask whenever something comes up. What are You thinking of building?

* You
I would like to build a small, read-only internal web app that brings each customer's contract, payments, product usage and support tickets onto one screen, and turns that into daily to-do lists for finance, account managers and sales.

* Maya
That's essentially OPS-3, which costs us about 12 hours a week across everyone, so I'd want at least 70% of that gone within a quarter, with "what do we know about this customer?" going from ten minutes to seconds and fewer people walking into calls blind. My worry is that a read-only screen plus to-do lists for three teams is the "helps a little everywhere" tool I've seen not stick. A to-do list still leaves all the routine work to my people. Which single job would this take most of off someone's plate, how many hours is that, and what number moves as a result?

* You
Actually I intend to cover much more by this software. Here is the list:
OPS-3: "What do we know about this customer?" One page per customer showing contract, ARR, seat use, open tickets, unpaid invoices, NPS score and a health badge.
OPS-2: Records that disagree across systems. Clean-up runs on every data load: names are standardised, 352 bank-name variants are learned from past payments, and leads and tickets are matched by email domain. A fix list covers the rest, such as stale billing contacts and mismatched names.
FIN-1: Collections. A worklist gives each overdue invoice one action (already paid, hold for dispute, failed card, needs a person, or send reminder), with emails pre-filled from the existing templates.
FIN-2: Cash application. Payments not yet matched to an invoice are matched automatically by payer name, amount and memo, which clears the $87k sitting unmatched.
FIN-6: Billing disputes. Open billing tickets show next to the invoice, so finance stops chasing customers who are disputing a bill.
CS-3: Account health. A health score replaces gut feel. Using under 50% of paid seats predicted 39 of the last 43 churns.
CS-2: Renewal preparation. Renewals due in the next 120 days are ranked by risk, with unpaid invoices and complaints shown before the call.
CS-5: Spotting expansion. Accounts using every seat they pay for (19 today) are flagged automatically.
SAL-1: Lead qualification. Junk is set aside, existing customers go to their account manager, and real prospects go to sales, routed by company size. The rules removed 96% of junk with no false positives.
OPS-1: Weekly metrics digest. Partly covered: the same joined data can feed it, but the digest itself is not part of the one-day build.

* Maya
That's ten jobs in one day, which is exactly the "helps a little everywhere" pattern I'm wary of, and most of it is still a list my people have to work through by hand. The piece I'd actually back is collections with cash matching underneath it, since chasing customers who'd already paid is what killed our last collections tool. FIN-1 is about 16 hours a week today, and I want that under 5 within a quarter with overdue invoices down by a third in two quarters, so a pre-filled worklist only gets there if most reminders send themselves and a person handles only the exceptions. Also, how many accounts that renewed were under 50% seat use too, and what sample was the 96% junk figure tested on? If You narrowed to collections, what share of the 51 overdue customers would go out with no one touching them, and what does it cost to run each month?

* You
You're right, so let's narrow it. We'll build collections, with cash matching underneath it, and nothing else in phase one. The customer data join stays, but only as the engine for collections. Lead triage and renewal risk wait until this has proven itself.

Why this won't repeat the last collections tool. It failed by chasing customers who had already paid. Our design checks two things before any reminder is allowed to go out:

Has the money arrived? Receipts are matched to invoices by payer name, amount and memo. Today $87k sits in the bank unmatched, and $78k of it pays invoices that are still marked overdue.
Is there an open complaint? If the customer has an open support ticket, the reminder is held. Today that covers 12 customers and $188k, including 3 invoices ($75k) under billing dispute.
Getting FIN-1 under 5 hours, with most reminders sending themselves.

Clean cases send automatically on the policy schedule (5 days before due, then 7, 21 and 45 days after), and the account manager is notified automatically each time.
A person sees only the exceptions: unclear payment matches, disputes, the top-50 accounts (policy requires a person to read those) and phone calls.
Today's step of "asking around" about disputes disappears, because the ticket join answers it.
One trade-off: auto-sending means the tool writes email. It is no longer read-only, so it needs same-day bank and Stripe data. Stale data is exactly what caused the last failure.
Overdue down by a third in two quarters. That means going from $633k to about $420k. Matching alone removes about $78k of "overdue" that has in fact been paid, which is roughly a third of the target. The rest has to come from reminders going out on time. I don't have a baseline for how late reminders go today, so we'd measure it in month one.

Your specific questions:

How many accounts under 50% seat use renewed anyway? I haven't measured renewals specifically. The closest figure: in July 2026, 63 of 384 active accounts were under 50%, against 39 of 43 churners measured three months before they left. So roughly 1 in 3 low-use accounts churns, against about 1 in 80 of the rest. That is a strong signal but no verdict, and it's moot if we narrow to collections.

What sample was the 96% junk figure tested on? All 14,573 leads from January 2023 to October 2026, scored against the SDR's own disqualification labels. 5,961 were flagged, every one labelled junk by the SDR, and none of them became a deal. Caveat: the rules were written by looking at that same data, with no held-out set. That's why the plan included two weeks of "flag only" before anything is automated. It's also moot if we narrow.

What share of the 51 overdue customers would go out with no one touching them? I can't give the exact figure without one more query. The top-50 overlap hasn't been computed. Roughly:

About 12 customers are held because of open tickets.
About 5 are already paid, and one of those is unclear between two invoices.
That leaves at most two-thirds that could be clean before excluding top-50 accounts.
Several large overdue balances (for example $62k, $48k and $42k) are probably top-50, so the true clean share is likely nearer half.
I can run that number in the main conversation.

What does it cost to run each month?

No AI and no per-message fees: matching and reminders are rules and templates, and email goes through Google Workspace, which You already pay for.
Hosting a small internal app is likely tens of dollars a month.
The real cost is people: a few hours a month of upkeep, plus the daily data feeds, which need building beyond day one.
I haven't checked what the last tool cost, so I can't compare against it yet.
The ask: one day to build matching plus the worklist on real data, then a month in shadow mode. In that month the tool proposes every reminder and the AR Specialist approves each one, so we can measure how many would have been safe to send unattended before we switch on automatic sending.

* Maya
This is the version I'd back, and a month of shadow mode with the AR specialist approving every send is how I'd want it introduced. Two things worry me. Holding on any open ticket is too blunt: a how-to question shouldn't freeze $188k, so I'd want only billing or complaint tickets to hold a reminder, with the rest flagged. And failed card payments are a big part of FIN-1's pain but aren't in Your design, so where do they go? Run that top-50 overlap. If only about half send untouched, show me the hours math that still gets 16 down to under 5, and whether the person running it can see why each invoice landed where it did and correct it themselves.

* You
You're right on the ticket hold, and the failed-card lane was underdesigned. The hours claim also needs correcting.

1. Open tickets

My "$188k with open tickets" headline was too blunt. Only 3 of those 13 invoices, worth $75k, are disputes about Ledgerline's own bill: Westbrook, Wexler Media and Brandt Ashby. Each ticket cites the invoice number. The rest are product questions ("remember this device", a timer showing NaN) or concern the customer's own clients' invoices.

Ticket categories can't be trusted for this. 23% of tickets are untagged, and only 10 of 185 Billing-tagged tickets cite the customer's own invoice. My first draft of the filter wrongly held Crane IT Partners, whose ticket says "closing this out".

The revised rule:

Hold only on evidence. Either the ticket cites that invoice number (14 of 14 citations in four months were the customer's own invoice), or it contains the SLA policy's escalation words (legal, regulator, chargeback, cancel). That is 3 invoices, $75k.
Flag any other open ticket. Nothing freezes. The ticket subject and snippet appear next to the draft and the person decides in one click. That is 8 invoices, $64k, plus two more flagged inside other lanes.
If the rules miss a dispute, the failure is a person glancing at it, not a wrong email going out.
2. Failed card payments

They were one line in the design, which isn't a design. There was no template (none of today's four covers it) and no write-off clock. They now get their own lane, triggered by payment status and not by days overdue.

What the data shows:

Open now: 16 invoices at 15 customers, $16.5k. All are Core or Growth, none in the top 50.
Permanent loss: all 144 write-offs since 2022 are card invoices. Since the March engine change, 47% of first-time card failures still end unrecovered (55% before). Every recovery happens within 10 days, so the engine's retries work and after that nobody follows up. The unrecovered amount is about $36k a year, which is modest. The case for this lane is that card failures are 30% of overdue invoices for 3% of the dollars, and the lane is cheap to run.
Flow:
Days 0–7: the engine retries, and we stay out of it.
Day 8: a personal "update Your card" note to the billing contact, using a new template that Finance approves.
Day 30: a second note.
Day 60: a call, for Growth accounts.
Day 120: a last warning.
Day 150: automatic write-off, with a countdown shown on screen.
Urgent today: 5 invoices ($4.1k) hit the 150-day write-off within 70 days. Northgate Creative ($799) was at day 149 on 31 October.
3. Top-50 overlap

Lane (54 overdue invoices)	Invoices	Share	Dollars	Share
Standard reminder	18	33%	$204k	32%
Card failed	16	30%	$16k	3%
Flag (other open ticket)	8	15%	$64k	10%
Likely already paid	5	9%	$78k	12%
Top-50, person writes	4	7%	$195k	31%
Hold (dispute)	3	6%	$75k	12%
The "half": the top 50 hold 6 overdue invoices, $306k, which is 48% of overdue dollars. Two of those need no chase. Jessop & Orwell's $62.7k has already arrived by ACH, and Westbrook is in dispute. That leaves 4 real person-writes, $195k.
Only a third send untouched today. The backlog is skewed to hard cases. In the weekly flow, top-50 accounts are only about 10% of reminders, roughly two a week. The tool drafts them and never sends them, per policy.
Who counts as top-50: I ranked by current ARR, and the policy doesn't define it. Number 50 is $43,680 and number 52 is $41,568. I propose a named list the VP Finance owns.
The 45-day template: the existing "FINAL NOTICE" threatens suspension and a collections agency. Policy requires VP Finance sign-off for that. We won't pre-fill it, so that stage (about 2 a week) goes to the VP until a rewrite is approved.
4. Hours: 16 to under 5

I can't honestly promise it. The ledger shows about 125 invoices a month, while the process doc says 450. That gap decides the answer.

Volume assumed	Today's manual work (my minutes per step)	With the tool (half send standard)
Ledger, 125 invoices/month	6.7h	4.2h
Volume w

* Maya
Your message cut off mid-table, so send me the 450-volume row. The gap matters: if the ledger volume only explains 6.7 of Priya's 16 hours, I want to know where the other nine go before we promise anything. My guess is that the 450 counts every touch, meaning reminders, calls and statement requests, not invoices, but Priya would confirm that, so ask her rather than pick the number that flatters the tool. On the card lane, I don't want an automatic write-off; a countdown is fine, but a person decides. The day-120 note also has to read as helpful, not as a warning, or the CEO will stop it like the last one. What does Priya actually do in those other hours, and how much of it does the tool take?

* You
4. Hours: 16 to under 5

I can't honestly promise it. The ledger shows about 125 invoices a month, while the process doc says 450. That gap decides the answer.

Volume assumed	Today's manual work (my minutes per step)	With the tool (half send standard)
Ledger, 125 invoices/month	6.7h	4.2h
Volume where today = 16h (about 320/month)	16h	9.1h
Process doc, 450/month	about 24h	12.4h
What the tool doesn't touch: about 2.7h of the ledger-volume figure is calls, payment plans, escalations and daily review. A different split of sends changes the total by only about ±0.2h.
Assumptions: these minutes are mine, not measured. Standard send 1.5, flagged 4, top-50 12, call 15, payment plan 25, escalation 30, daily review 10.
What I'd commit to: about 16h down to about 9h, a 45% cut. Under 5h holds only if the ledger volume is right and the extra hours are lookup and drafting that the tool removes.
Two things You can settle:
which invoice volume is real
a one-week time log from the AR Specialist
5. Seeing why, and correcting it

Every row shows:
its lane
the rule that fired, in plain English
the evidence, such as a ticket ID with a quote, a receipt ID with amount and memo, or the top-50 rank
the rules that were checked and didn't fire
Overrides: the person picks another lane and gives a required reason. It is saved with name and time and survives the next reload.
Weekly report: it shows overrides by rule, and any rule overridden more than 15% of the time gets rewritten.
Cautious defaults: a row reaches Standard only by passing every check. Ambiguity goes to a Check lane, never to Send. For example, Kingsway has one $5,100 receipt and two $5,100 invoices.
Read-only: the tool sends nothing itself.

* Maya
The row-level reasons and overrides with a required reason are what Priya needs to trust it, and the cautious default to a Check lane is right. But 9 hours is a 45% cut, not the 70% I asked for, and Your table says why: even at the ledger volume, most of what's left is per-invoice minutes that only disappear if standard reminders send themselves. Your last line says the tool sends nothing, which contradicts Your auto-send design. If it stays read-only after shadow mode, You've built a better worklist, not the automation I'm after. Get Priya's one-week log and the real volume before You commit to a number, and tell me whether You've taken my points on the card lane: a person decides each write-off, and the day-120 note reads as help, not a warning.

* You
Auto-send: You're right about the contradiction. I wrote "read-only" and never said when reminders start sending. The design should be staged:

Stage 0: shadow, 2–4 weeks. The tool sends nothing, and we compare its lanes with what Priya actually does.
Stage 1: one-click batch approval of the standard lane.
Stage 2: auto-send for the courtesy and 7-day standard reminders, and the card day-8 and day-30 notes. It starts only if all of these hold:
overrides stay under 5% for four weeks
there are no complaints
the VP Finance signs off the templates
account managers are told first, as policy requires
Top-50, Hold, Flag and Check never auto-send
Sending needs a Gmail or HubSpot send connection, so that is a week-two build, not part of the one-day build.

It won't get You 70% on its own. My model says it doesn't, so I won't claim it does.

Sends are small. At the volume where today equals 16h, standard sends and card notes together take about 67 minutes a week. Auto-send takes 9.1h to about 8.0h, a 50% cut.
Calls, payment plans and escalations are the bulk. They come to about 4.2h at that volume and don't disappear.
70% needs near-ledger volume. At ledger volume the model gives about 4h, but then today's 16h doesn't reconcile.
The model isn't calibrated until the volume is settled.

Number: I won't commit to one. I need two things first:

Invoice count: the number QuickBooks issued last month, about 125 in the ledger against 450 in the process doc. Finance can pull this in minutes.
Priya's log: one week, one line per touch. Capture the touch type (courtesy, 7/21/45-day, call, plan, escalation, card), whether it was top-50, disputed or card, minutes spent, and any time spent asking around or finding contacts.
Card lane: neither point was in my draft, and I've taken both.

A person decides each write-off: the lane gets a day-120 review queue, so a person decides every case with 30 days left. The automatic day-150 write-off in policy is a rule in the billing or accounting system, and the tool can't switch it off. I don't know who owns it. Finance or engineering would have to change it, so that is a dependency we need to name.
Write-off authority: policy only authorises the VP Finance up to $2,000, and Eastman Engineering's failed invoice is $3,264. We need to know who approves anything above that.
The day-120 note reads as help, not a warning: the draft below is for Finance to approve. It contains no threat, in line with policy.
Hi {{first_name}}, the card we have on file for {{company}} hasn't gone through for invoice {{invoice_number}} ({{amount}}). We'd like to help get this sorted: You can update Your card here {{link}}, or reply and we can switch You to bank transfer or split the payment. Nothing is changing on Your account in the meantime.

* Maya
The staging is right, and the day-120 note is the tone I want. One check: "nothing is changing on Your account" has to stay true at day 150, so confirm with the VP Finance what a write-off actually does to the account. I believe the automatic write-off is a Stripe dunning setting Finance owns, so no engineering is needed, and I'd expect anything over $2,000 to go to the VP Finance with me, but she would confirm both. On outcome, 50% is honest, and I'd rather have that than a made-up 70%. Since calls, payment plans and escalations are the bulk of what's left, what would cut those: reminders going out on time so fewer invoices reach the call stage, or self-serve payment plans in the notes? Get Priya's log this week, and when You come back, show me the model recalibrated to it.

* You
Write-off and the day-120 note. I'll treat "nothing is changing on Your account" as unconfirmed until the VP Finance answers three questions:

What does a write-off do to the account: access, portal, renewal, credit hold, or the Stripe subscription status?
Is the automatic write-off a Stripe dunning setting that Finance owns, so a person can decide each one without engineering?
Who approves anything above $2,000: the VP Finance, You, or both?
If the first answer is "something does change", the note's last sentence changes to say what, in plain words.

What cuts calls, payment plans and escalations. I checked the payment history for non-card invoices due between January 2025 and August 2026.

Lateness is a customer habit:

31% of invoices are still unpaid at day 21, which is the call stage.
84% of those come from customers who hit that stage two or more times.
20 customers account for 45% of them.
Lateness barely depends on invoice size.
Cheque payers are the worst, with 43% unpaid at day 21. ACH is 31% and wire 27%.
That points away from Your first option, and the second one is limited too:

On-time reminders: the invoices that reach a call are mostly from customers who are habitually late. A better-timed template is the least likely thing to move them. I can't test this historically, because no log records when reminders were actually sent.
Self-serve payment plans: only 22% of call-stage invoices are under $2,000, and 82% of the dollars sit in invoices over $10,000. Those are exactly the ones policy sends to the VP Finance.
I'd bet on a third lever: treat the 71 repeat-late customers as a standing list. Earlier contact with the AP person, plus a push to autopay, ACH or card for the cheque payers. Self-serve plans in the notes would only apply to the small invoices, and only if the VP Finance agrees. This is a hypothesis, not a finding. The shadow phase can test it, because from stage 1 the tool will log when each reminder was sent and whether the call still happened.

Priya's log. I need these columns for each touch:

date
invoice ID
touch type (courtesy, 7/21/45-day, call, plan, escalation, card, asking around, finding a contact)
top-50, disputed, or card
minutes
whether the customer replied
whether the call happened
She should also note any time spent on payments that had already arrived. Alongside it, I need last month's QuickBooks invoice count.

When the log arrives, I'll replace my assumed minutes with her measured ones, set the volume from the real invoice count, and re-run the 4.0–13h table. I'll show the result next to today's 16h, with the repeat-late-payer list sized against her actual calls.

* Maya
The repeat-late list makes sense to me, and moving cheque payers onto ACH or autopay is a lever that keeps paying after one conversation. But be clear whether that list is work the tool does or more calls for Priya, because 71 customers of extra outreach could add hours, not remove them. Size it once her log is in. Before then, I want to see the one-day build run on the real overdue ledger: every invoice in its lane with the reason shown, the cases it gets wrong, and what it would take to put it in front of Priya on Monday.

* You
Is the repeat-late list work for the tool or for Priya?

The tool builds the list. It finds the 71 customers, sorts them by how often they reach day 21, and shows which pay by cheque.
The outreach is Priya's. Moving someone to ACH or autopay is a conversation, so it is extra work at first.
It only pays back if it replaces calls. The proposal is: one conversation with each customer's AP contact, then drop them from the recurring 21-day call stage.
The payback is slow on my assumptions. I assumed 20 minutes per conversation and 15 minutes per call, which are my estimates, not measured. Starting with the top 20 customers (45% of call-stage invoices), the one-off cost is about 6.7h against roughly 0.5h a week of calls avoided. That is about 14 weeks if every one converts, and longer if they don't.
What the real ledger shows

Lane	Invoices	Dollars
Check (confirm before chasing)	11	$236k
Standard reminder	10	$120k
Top-50 or near it (person writes)	3	$93k
Likely already paid	5	$78k
Hold (open dispute)	3	$75k
Card failed	16	$16k
Flag (other open ticket)	4	$7k
VP review	1	$3k
Wait (before day 7)	1	$5k
The big finding: disputes are bigger than I told You. Counting tickets that cite the invoice even after support marked them solved, 13 of the 54 overdue invoices ($306k, 48% of overdue dollars) have a written dispute about that invoice:

3 are open: Westbrook, Wexler Media, Brandt Ashby.
10 are marked solved, and the invoice is still unpaid.
Ellery and Castell each wrote that they won't pay until the invoice is fixed. Nothing in the data shows the invoice was corrected.
The first run would have sent both a 21-day reminder. That is why the Check lane exists.
I can't tell from the files whether those invoices were later credited, so the lane says "confirm", not "hold".
Where it still gets things wrong:

Standard sends only 19% of overdue invoices. That is 10 of 54, or 26 of 54 with the card lane. My earlier model tested 33–75%. The hours effect is small, but the automation share is lower than I implied.
Receipt matcher: back-tested on 2,559 historical receipts with the invoice ID hidden:
86.8% matched the right invoice, with none matched to the wrong invoice.
11.3% have several invoices with the same amount, so they go to Check, which is the safe failure.
2.0% have a payer name it can't resolve, so they go to a person.
Before a fix there were 4 wrong-customer matches, all on truncated names like "NORTHGATE CONSULTING". I switched off the loose name rule that caused them.
Top-50 line: I added a buffer to rank 75, because rank 50 and rank 52 differ by $2k. It moved Thornfield ($39k) and Glover ($9.6k) to a person.
Gaps it can't see:
Disputes raised by phone or to the account manager are invisible.
Corbin Media has a recent credit-note ticket that doesn't cite the invoice, so it stays in Standard.
Rosales has two invoices that should go in one message.
Priya will find cases I haven't.
What it takes to put it in front of Priya on Monday

Ready:

It runs with plain Python, with no installs.
It reads the CSV exports and sends nothing.
Not ready, about half a day:

Drafts. It shows the action but doesn't yet render the pre-filled reminder text. The day-8 and day-30 card notes aren't written. Only the day-120 note has Your approved tone.
Overrides. They are a row in overrides.csv, not a button. That's workable for a shadow week, but not what I described earlier.
Needs a decision from someone else:

Fresh exports each morning from QuickBooks, Stripe and Zendesk. Finance has no Zendesk access, so someone in support must export tickets. That gives Finance ticket text containing card fragments and bank details, so it needs Your OK.
The named top-50 list confirmed by the VP Finance (radar/top50.csv is generated from ARR).
A place to put the page, since it contains customer financial data.
I'd run it Monday to Friday in shadow mode alongside Priya's log. That tests the lanes against what she actually does and gives us her real minutes in the same week.

* Maya
The solved-but-unpaid disputes are the most useful thing You've found, because $306k sitting behind written complaints says part of our overdue problem is wrong invoices, not slow payers, and Priya can't call her way out of that. You can give Finance internal ticket exports in shadow week, but strip card fragments and bank details before they leave support, and keep the page on our Google Workspace, not a new host; the VP Finance will confirm the named top-50 list. The repeat-late outreach at 14 weeks' payback can wait until the shadow week shows whether it actually replaces calls. With Check now the biggest lane at $236k and Standard at 19%, tell me after the shadow week how many Check cases closed in a minute and how many dragged, because that decides whether this reaches 70% or stays a sharper worklist.

* You
Do we have a green light for the app implementation?

* Maya
Yes, for shadow week, starting Monday: read-only, nothing sent, Priya's log running alongside, ticket exports stripped of card and bank details before they leave support, and the page kept inside our Google Workspace. Before Monday, check with Priya that she's comfortable running it that week, since it only works if she sees it as her tool. Batch approval and auto-send are separate decisions, and I'll make them only after seeing the shadow-week numbers: override rate, how quickly Check cases close, and her measured minutes against the 16 hours. If the send connection or anything later carries a monthly cost, bring me the estimate first. What would You need from Priya on Monday morning to get her started?

* You
What I'd need from Priya on Monday morning (about 45 minutes)

Her yes, and her objections.

She can change lane names and rules, and she owns the overrides.
If she doesn't trust a lane, that is the first thing we fix.
Her expert test of the tool (10 minutes).

She picks five overdue invoices she knows well, and we look at the lane and the reason the tool gave each.
This finds my mistakes early, and it is how she comes to trust the tool.
Her own baseline before she sees the lanes.

Her estimate of how the 16 hours split across export, asking around, writing, calls, plans and escalations.
That is a guess we record now and compare with the log later.
Her time log (5 minutes to explain).

One line per touch: date, invoice, type, whether it was top-50, disputed or card, minutes, and whether the customer replied or the call happened.
She also logs work the tool doesn't touch, such as calls and asking around, and any time spent on a payment that had already arrived.
How she'd like to work the week.

To measure override rates fairly, she should decide each invoice her usual way first and then compare with the tool's lane, so the tool doesn't steer her.
If that's too heavy, a lighter version has her mark agree or disagree only on the rows she touches.
What the files can't show.

Disputes she knows about by phone or through account managers, so we can measure the tool's blind spot.
Which invoices she actually chases and how.
Whether she has used a payment-plan or autopay conversation before.
Two logistics answers.

Does she have Python on her machine? If not, someone else runs the script each morning and she works from the Google Sheet. That is how I'd set it up anyway.
Who gets her the morning exports from QuickBooks and Stripe.
I don't need her to approve anything or set anything up. The real invoice count should come from Finance in parallel, since it decides what her log means.

Before Monday, someone should still do these:

Support: run the sanitiser on a fresh ticket export each morning.
VP Finance: confirm the top-50 list.
Google Sheet: have the worklist, overrides and Check log tabs ready.

* Maya
That's a sensible 45 minutes, and the five-invoice test and her baseline guess recorded up front are the parts I'd protect if time gets squeezed. I'd go with the lighter override version: deciding every invoice twice plus logging every touch is a heavy week for someone already at 16 hours, and if the exercise feels like extra work she'll judge the tool by it. I'll ask the VP Finance to confirm the top-50 list and to have the invoice count to You by Monday. I'll also ask the Head of Support to name someone to run the sanitiser each morning. Have the sheet set up so Priya isn't touching Python. At the end of the week, bring me one page: her measured hours against the 16, the override rate by lane, and how the Check cases closed.

* You
Noted. In that case I am starting the implementation phase of our plan. I will be updating You in regards to the progress

* Maya
Good, go ahead. Keep the updates short and lead each one with what the tool got wrong, because that tells me more than what went right. If something blocks You, like exports arriving late or Support not naming a sanitiser owner by Monday, message me the same day rather than working around it. I'll look for the one-page summary at the end of the week.