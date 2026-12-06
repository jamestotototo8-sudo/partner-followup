# How it works, in plain language

This page explains the project without assuming any programming background. Every
example uses the invented demo partners in `data/demo/`.

## The job it does

Picture the person at a startup who looks for partners: accelerators, university
clubs, coworking spaces, newsletters. Usually they keep a spreadsheet. This tool
keeps the same information, but adds three things a spreadsheet does not do by itself:

1. It explains **why** a partner is a good fit, point by point.
2. It enforces **rules for the pipeline**, so the history stays honest.
3. Each morning it says **who to follow up with**, and why.

It does not send any email. It only tells a person what to do.

## 1. The fit score

The fit score is a checklist with points. The points are written in one file,
`src/partner_followup/fit_score.toml`, so anyone can read and change them without
touching the code.

| Criterion | Points |
|---|---|
| Category | accelerator 25, university club 20, coworking 15, developer community 15, media 10, anything else 0 |
| Audience size | 5,000 or more: 20; 1,000 to 4,999: 12; 200 to 999: 5; under 200 or unknown: 0 |
| Warm introduction available | 15 |
| Runs a partner programme | 10 |
| In a target region (Bay Area, New York, Boston) | 10 |
| Tags | fintech 10, students 5, founders 5, b2b 5, at most 20 in total |

The best possible score is 25 + 20 + 15 + 10 + 10 + 20 = 100.

**Worked example: Kestrel Launch Lab** (invented)

| Criterion | Fact | Points |
|---|---|---|
| Category | accelerator | 25 |
| Audience | 700, which is in the 200 to 999 band | 5 |
| Warm intro | yes | 15 |
| Partner programme | no | 0 |
| Region | Denver, not a target | 0 |
| Tags | founders | 5 |
| **Total** | | **50** |

The app shows exactly these six lines with the total, so a manager who disagrees can
point to the line they disagree with instead of arguing about a mystery number.

Why not let a model learn the weights? With a few dozen partners there is not enough
history to learn anything reliable, and a written rule can be explained in a meeting.

## 2. The pipeline and its rules

A partner moves through these stages, in order:

`identified -> researched -> contacted -> responded -> meeting -> proposal -> won`

From any open stage it can also go to **lost** (closed) or **parked** (paused for now).
The rules:

- You cannot skip a stage. Going from "identified" straight to "meeting" is refused,
  because it usually means a step was not recorded.
- Lost and parked need a written reason ("price above budget"), so later you can count
  why deals were lost.
- A parked partner can be reopened; won and lost are final.
- Dates cannot go backwards.

Every move is stored as a new line in the history. Old lines can never be edited or
deleted: the database itself refuses. This matters for the metrics: if people could
quietly rewrite dates, "average time in stage" would mean nothing.

## 3. The follow-up queue

Each stage has a waiting time, counted in business days: Monday to Friday, minus
public holidays. Both the waits and the holidays are written in one file,
`src/partner_followup/followups.toml`, so a team with a faster or slower cadence edits
the numbers there instead of the code. The shipped waits are:

| Stage | Wait | What to do when it runs out |
|---|---|---|
| researched | 2 | send the first outreach |
| contacted | 5 | no reply yet: send a follow-up |
| responded | 2 | they replied: propose a meeting time |
| meeting | 3 | send the recap and the proposal |
| proposal | 5 | ask for a decision |
| parked | 20 | look at it again |

A stage left out of the file never shows up in the queue (that is why "identified" has
no wait: nobody follows up a partner who has not been researched yet).

The holiday list ships with the 2026 US federal holidays, such as Thanksgiving on
Thursday 26 November. A holiday is treated exactly like a Saturday: it does not count
towards the wait, and it does not count as a day overdue. A team elsewhere replaces the
list with its own dates, or leaves it empty to skip weekends only.

The clock starts at the last contact with the partner, or when the partner entered
its current stage if that is later.

**Worked example: Kestrel Launch Lab again.** Its last contact was a LinkedIn message
on Wednesday 11 November 2026, and it is in "contacted". Five business days later is
Wednesday 18 November, so that is the due date. On Friday 4 December the queue shows
it as 11 business days overdue: 19, 20, 23, 24, 25, 27 and 30 November, and
1, 2, 3 and 4 December. The weekend days and Thanksgiving (26 November) are not counted.

**Worked example: a wait that crosses a weekend and a holiday.** Quarry Street
Accelerator (invented) was last emailed on Thursday 19 November and is in "contacted",
so it waits five business days: Friday 20 (1), the weekend is skipped, Monday 23 (2),
Tuesday 24 (3), Wednesday 25 (4), Thanksgiving is skipped, Friday 27 (5). It falls due
on Friday 27 November. Without the holiday it would have fallen due on Thanksgiving
itself, a day nobody is at work to send it.

One extra check: if a partner is still "contacted" but the last contact was a reply
from them, the record is out of date. The queue flags it at once ("reply received,
but stage is still contacted").

The queue is sorted by how overdue an item is, then by fit score, so the most urgent,
best-fitting partners come first.

## 4. Clearing the queue: done and snooze

A queue nobody can clear gets ignored. So each item can be dealt with in one of two ways:

- **Done.** You sent the follow-up (or decided it needs nothing more). The partner
  leaves the queue and stays out until something new happens: a contact is logged or
  the partner moves stage. From then on the normal waits apply. If you mark Kestrel
  Launch Lab done on Friday 4 December and log the follow-up email on Monday
  7 December, it is due again five business days later, on Monday 14 December.
  If you never log a contact, it never comes back, which is why a done mark should go
  with the contact it describes.
- **Snooze.** Not now, but on a given date, with a note saying why ("their board meets
  on 10 December"). The partner leaves the queue until that date. If the date is a
  weekend or a holiday, it comes back on the next business day instead, so a snooze
  to Saturday 12 December comes back on Monday 14 December, and a snooze to Christmas
  Day (Friday 25 December) on Monday 28 December. On the day it returns it counts as
  due that day, not as weeks overdue, and the reason line shows the snooze and its note.
  If the partner replies while snoozed, the snooze ends at once: the reply is news.

Two rules keep this honest. You can only act on a partner that is in the queue that
day, because marking done a partner who is not due would quietly hide its next
follow-up. And, as with stages, every action is a new line in a log that the database
will not let anyone edit or delete, so you can always see what was put off, when, and
why (`GET /partners/{id}/followup/history`).

How does the app know "something new happened"? When you act, it records which stage
entry and which contact the item was based on. As long as those two are still the
latest, your action stands; as soon as either changes, the item is a new one.

## 5. Importing from a spreadsheet

Most people already have a sheet. The importer reads three CSV files (what Google
Sheets or Excel export): partners, stage history, contact log. Each row is checked on
its own. A bad row (a date written as 05/01/2026, an audience of "lots", a missing
name) is skipped and reported with its row number and the reason; the good rows still
load. Partners are matched by their web domain, so importing the same file twice does
not create duplicates.

### Catching the same partner typed twice

A shared sheet collects the same partner more than once: one colleague pastes the
website address from the browser, another types the bare domain. Before matching,
the importer reduces every domain to its bare form:

| Typed in the sheet | Used for matching |
|---|---|
| `acme.example` | `acme.example` |
| `ACME.example` | `acme.example` |
| `https://www.Acme.example/` | `acme.example` |
| `www.acme.example/contact?ref=sheet` | `acme.example` |

So all four rows are the same partner: the first one adds it, the others update it.
Stage and contact rows go through the same step, so they find the partner too.

Some duplicates do not share a domain: `Lumen Coworking` at `lumen-cowork.example`
and `Lumen Co-working` at `lumen.example`. The domains differ, so the app cannot
know whether this is one partner with two websites or two different businesses. It
does not guess. It compares names with case, spaces and punctuation removed (both
become `lumencoworking`), keeps both records and lists the pair in the import report
as a possible duplicate, with the row number, so a person can decide. Merging silently
would be worse than reporting: two real partners would lose their separate histories.

Checked by running `seed` on a copy of the demo files with two extra rows added
(the copy was deleted afterwards):

```
partners.csv: 14 rows, 13 inserted, 1 updated, 0 unchanged, 0 rejected
  row 15: possible duplicate, kept separate: Lumen Co-working (lumen.example) looks like Lumen Coworking (lumen-cowork.example)
```

Row 14 gave Harborview's domain as `https://www.Harborview-Founders.example/about`, so
it updated the existing Harborview record (1 updated) instead of adding a 13th partner.
The check only spots names that are identical apart from case, spaces and punctuation;
`The Acme Club` and `Acme Club` are not flagged.

### Exporting back to a spreadsheet, safely

The data can also go the other way: `python -m partner_followup export --db demo.db
--folder sheet` (or `GET /export/partners.csv`, `/export/stages.csv`,
`/export/contacts.csv` from the `/docs` page) writes the same three files, with the
same columns the importer reads. So a team can export, share the files as a Google
Sheet, edit them there and import them again.

There is one trap in this. A spreadsheet treats any cell that starts with `=`, `+`,
`-` or `@` as a formula. Contact summaries are free text, and partners' replies get
pasted into them, so a summary such as `=HYPERLINK("http://bad.example","open")` would
turn into a live link the moment a colleague opens the sheet. This is called formula
injection (or CSV injection), and it has been used to trick people into clicking links
or leaking data from other cells.

The fix is the one spreadsheets themselves use: a single quote in front of a cell
means "this is text, not a formula". The export puts a quote in front of every cell
that starts with one of those characters (or with a tab or line-break character, which
some programs skip before checking). The import takes exactly that quote off again, so
nothing is lost on the way round:

| Stored in the app | Written to the CSV | Read back by the import |
|---|---|---|
| `=HYPERLINK("http://bad.example","open")` | `'=HYPERLINK("http://bad.example","open")` | `=HYPERLINK("http://bad.example","open")` |
| `+1 Founders Club` | `'+1 Founders Club` | `+1 Founders Club` |
| `'90s Club` | `''90s Club` | `'90s Club` |
| `intro through a mutual contact` | unchanged | unchanged |

The `'90s Club` row is the subtle one: a value that already starts with a quote gets a
second one, so the import can always remove exactly one and give back the original.

Checked on the invented demo data: exporting the 12 partners, 46 stage moves and 25
contacts, importing the files into an empty database and exporting again gives the
same records and byte-for-byte the same files, with 0 rows rejected.

## 6. Adding a partner or a contact without a spreadsheet

The same records can be added one at a time through the API, from the `/docs` page.
Adding a partner and logging a contact run exactly the same checks as a spreadsheet
row, written once and shared, so the app cannot accept something through one door
that it refuses through the other. What changes is how a problem is reported:

- A bad value (a domain without a dot, a date written 05/01/2026, a negative audience,
  a channel such as "fax") is refused with code **422** and a message per field, for
  example "audience_size -3 is negative". A misspelt field name is refused too, rather
  than quietly ignored. An audience size too big for the database to hold (more than
  9,223,372,036,854,775,807, usually a pasted cell gone wrong) is refused the same way;
  before #41 it crashed the whole spreadsheet import and the daily job.
- A partner whose web domain is already on file is refused with code **409**
  ("conflict"), naming the partner that already has it. Upper or lower case does not
  matter: `Juniper-Robotics.example` and `juniper-robotics.example` are the same.
- Logging a contact for a partner id that does not exist gives code **404**
  ("not found").

**Worked example: Juniper Robotics Club** (invented), added through the API: a
university club (20), audience 450 (5), warm introduction (15), no partner programme
(0), in Boston (10), tagged students (5). Fit score 55. It has no stage until someone
records `identified`, then `researched`; researched on Friday 4 December, it waits two
business days and falls due on Tuesday 8 December.

Logging a contact moves the follow-up clock. If Quarry Street Accelerator, due since
27 November, is emailed again on Monday 30 November, its next due date becomes Monday
7 December. If Kestrel Launch Lab replies on 4 December while still in "contacted", it
is flagged that same day as a reminder to record the response.

## 7. Working one segment at a time

An associate rarely works the whole list at once. On Monday it might be "fintech
partners", on Tuesday "everyone I own who is waiting on a reply". The list of partners
and the follow-up queue can both be narrowed with filters:

| Filter | On | Keeps |
|---|---|---|
| `tag` | partners | partners with that tag; repeat it to require several tags |
| `stage` | partners | partners whose current stage is that one |
| `min_fit` | partners, queue | partners whose fit score is at least that number |
| `owner` | partners, queue | partners owned by that person |

Two rules make the answers predictable:

- **Every filter must hold** (an AND, not an OR). Asking for `tag=fintech` and
  `min_fit=60` gives partners that are tagged fintech *and* score 60 or more.
- **Upper or lower case does not matter** for tags and owners. `FinTech`, `fintech` and
  ` FINTECH ` are the same tag, because people type tags differently and a filter that
  silently missed half of them would be worse than no filter.

**Worked example on the invented demo data.** Five partners are tagged fintech:
Harborview (fit 95), Quarry Street (72), Northgate (65), Orbit (65) and Pinecrest (55).
Add `min_fit=60` and Pinecrest drops out, leaving four. Separately, three partners are
in "contacted": Quarry Street (owner jr, 72), Summit Student Ventures (jr, 52) and
Kestrel Launch Lab (kb, 50). Ask for `stage=contacted&owner=jr&min_fit=50` and Kestrel
drops out on owner, leaving two. The tests check exactly these lists.

On the follow-up queue for Friday 4 December, the 8 items split into 3 for kb and 5 for
jr. Filtering keeps the order and due dates of what is left; it only hides items.

Tags can be added or removed from the `/docs` page. Because some tags carry points,
the answer shows the new fit score: adding fintech to Kestrel Launch Lab raises its
tags line from 5 (founders) to 15 (founders 5 + fintech 10), so its score goes from 50
to 60. One caution: re-importing the partners spreadsheet resets each partner's tags to
what the sheet says, so a tag added in the app should be added to the sheet too.

## 8. Pipeline numbers, the naive way

Managers ask three questions about a pipeline, and the app answers each with a
database view (a saved query that is worked out afresh every time it is read):

- **Conversion:** of the partners who reached a stage, what share reached the next
  one? For example, of everyone we wrote to, how many replied and moved to
  "responded"?
- **Time in stage:** how many days does a partner usually spend in a stage before
  moving on? "Usually" means the **median**: line the stays up from shortest to
  longest and take the middle one (or, with an even number, the average of the two
  middle ones). The median is used because one partner stuck for months would drag
  an average up.
- **Response rate:** of the partners we have written to, what share wrote back? This
  one reads the contact log, not the stages: a reply only counts if it came on or
  after our first message, because a partner who wrote to us first was not
  responding to anything.

To measure time in stage the app needs to know when each stay ended. The stage
history only stores when a partner *entered* a stage, so for each entry it looks up
that partner's next entry: the next entry's date is when the stay ended. A partner's
latest entry has no next one yet, so that stay is still open.

**Worked example, from the test with ten invented partners.** Eight of them reached
"contacted". Six of those later reached "responded", one (P4) wrote back "no thanks"
and was marked lost, and one (P5, emailed on 18 March) is still waiting. Conversion is 6 / 8 =
75%. The seven finished stays in "contacted" lasted 3, 3, 7, 7, 9, 12 and 21 days;
the middle one, the 4th of 7, is 7 days, so the median is 7. In "proposal" there are
only two finished stays, 14 and 16 days, so the median is the average of the two:
15 days. Eight partners were written to and seven wrote back afterwards, so the
response rate is 7 / 8 = 87.5%. One of the eight, P5, had sent us a message before we
ever wrote to them and nothing since, so it does not count as a reply.

The test builds exactly this history and checks the app gets the same numbers.

**Why "naive"?** These are computed the way most dashboards do: from today's snapshot.
P5 counts against conversion even though it may still reply next week, and stays that
have not ended yet are simply left out of time in stage. Both choices bend the numbers
in a known direction: conversion comes out too low and times come out too short,
because the long stays are exactly the ones still running. The app shows how many
partners are still in each stage next to every number, so the reader can see how much
is unfinished. Section 9 builds the corrected versions.

On the invented demo data (`python -m partner_followup metrics --db demo.db`), 6 of
the 9 partners written to replied (66.7%), but only 5 reached "responded": Summit
Student Ventures replied on 1 December and nobody moved its stage. The two numbers
disagreeing is a useful check that the records are up to date.

## 9. Pipeline numbers, corrected for partners still open

A partner still sitting in a stage is called **censored**: we know it has been there
*at least* this long, but not how the stay ends. The naive numbers either count it as
a failure (conversion) or ignore it (time in stage). Two standard fixes, both written
in `src/partner_followup/censoring.py` and both worked out "as of" a date:

### Matured cohorts, for conversion

Only judge partners who have had enough time. Pick a window, say 30 days. A partner
counts only if it entered the stage at least 30 days before the as-of date (its
**cohort** has **matured**), and it counts as converted only if it reached the next
stage within those 30 days. Everyone counted had the same 30 days to convert, so a
partner emailed yesterday no longer drags the rate down.

On the demo data, as of 4 December: of the 9 partners who reached "contacted", 6 were
contacted on or before 4 November. Of those 6, 4 replied and moved on within 30 days
(Lumen was lost, Kestrel is still waiting). Matured conversion is 4 / 6 = 66.7%, where
the naive snapshot said 5 / 9 = 55.6%. The cost is a smaller count: three recent
partners are simply left out, and for the later stages only one to three partners are
old enough, which is too few to read anything into.

### Kaplan-Meier, for time in stage

Kaplan-Meier is a method from medical statistics (how long patients stay well when
some are still in the study). It keeps the open stays instead of throwing them away.
Picture lining every stay up by its length, and walking along the days:

- On a day when some stays **end**, the share still in the stage drops by the
  fraction that ended out of those still **at risk** (not yet ended and still watched).
- On a day when an open stay reaches its length so far, it leaves the at-risk group
  quietly: it did not end, we just stop watching. This is the key move.
- If an open stay and an ending fall on the same day, the open one still counts as at
  risk for that ending, because it had not ended.

The **median** is the first day on which the share still in the stage falls to one
half or below. If it lands exactly on one half, take the midpoint to the next day a
stay ends, so that with no open stays it gives the ordinary median. If the share never
falls to one half (for example, every stay is still open), the answer is "not reached
yet", which is honest: we do not know.

**Worked example, from the tests.** Eight stays: four ended after 2, 4, 4 and 9 days;
four are still open after 4, 6, 12 and 15 days.

| Day | At risk | Ended | Still open, stop watching | Share still in stage |
|---|---|---|---|---|
| 2 | 8 | 1 | 0 | 7/8 = 0.875 |
| 4 | 7 | 2 | 1 | 7/8 x 5/7 = 5/8 = 0.625 |
| 6 | 4 | 0 | 1 | 0.625 (no one ended) |
| 9 | 3 | 1 | 0 | 5/8 x 2/3 = 5/12 = 0.417 |
| 12 | 2 | 0 | 1 | 0.417 |
| 15 | 1 | 0 | 1 | 0.417 |

The share first falls below one half on day 9, so the median is **9 days**. The naive
median, taken from the four finished stays only (2, 4, 4, 9), is **4 days**: leaving
out the open stays, which are the long ones, halves the answer. The test checks every
cell of this table, as exact fractions, and the median.

**On the demo data**, as of 4 December, the naive median time in "contacted" is 6 days,
from six finished stays. But Summit, Quarry Street and Kestrel have been waiting 9, 15
and 30 days. Counting them as "at least that long" gives a Kaplan-Meier median of
**11 days**. For a follow-up cadence that is a real difference: expecting replies
within a week is optimistic.

Two cautions. Kaplan-Meier assumes a partner still open is as likely to move on soon
as the finished ones were at the same point; a partner that has gone cold but was
never marked lost breaks that, which is one more reason to record "lost" promptly.
And on twelve invented partners, none of this proves which estimate is closer to the
truth. That is what the replay on real data (next section) is for.

`python -m partner_followup metrics --db demo.db --as-of 2026-12-04` prints both the
naive and the corrected tables; add `--window 14` for a different window and `--json`
to see the full survival table behind each median.

[WORKED_EXAMPLE.md](WORKED_EXAMPLE.md) takes the "contacted" stage on the demo data and
works all four of its numbers out by hand, stay by stay, so you can check them with a pen.

## 10. The real data, and why it is loan applications

Sections 9 and 11 are about correcting pipeline numbers such as "what share of
contacted partners end up won" and "how long does a partner sit in each stage". These
are easy to get wrong in a specific way.

Suppose you count, today, how many partners contacted last week have been won. Almost
none, because most of them have not had time to decide. The partners still open are
called **censored**: we know they have been in the pipeline at least this long, but not
how it ends. A naive snapshot treats them as if the story were over, so it reports
conversion that is too low and times in stage that are too short.

The two standard fixes, matured cohorts and Kaplan-Meier, are built (section 9).
To check which estimate is closer to the truth, you need a pipeline whose ending you
already know. No public dataset holds real partnership pipelines, so the project uses
a real, public, anonymised log of 31,509 loan applications (BPI Challenge 2017). Each
application moves through stages and ends paid out, denied or cancelled, like a deal.
Section 11 pretends it is an earlier date, hides everything after that date,
computes both estimates, then compares them with what really happened. This tests the
arithmetic; it says nothing about how partnerships themselves behave, and the README
says so.

### Turning loan statuses into pipeline stages

The log does not speak in stages. It records ten statuses, such as "A_Complete" or
"A_Incomplete", some of which happen several times. Before any pipeline number can be
computed, each status has to be placed in a stage, the same way a sales team agrees
what "qualified" means before it reports conversion. The project uses five:

| Stage | Statuses in it | Partner pipeline equivalent, roughly |
|---|---|---|
| created | Create Application, Submitted, Concept | identified |
| accepted | Accepted (the bank will make an offer) | researched |
| offer_sent | Complete (offer sent; the customer must act) | contacted |
| validating | Validating, Incomplete (documents checked, sometimes sent back) | meeting / proposal |
| won | Pending (loan to be paid out) | won |
| lost | Denied (bank) or Cancelled (customer or timeout) | lost |

Three judgement calls, each explained in `docs/DATA.md`:

1. **Statuses with no decision are merged.** Create, Submitted and Concept happen
   within seconds of each other; three stages lasting seconds would only add noise.
2. **Back-and-forth is one stay.** "Incomplete" sends the documents back to the
   customer, then "Validating" starts again. Counting each round as a new stage
   would make cases move backwards, which a pipeline does not do, so the whole loop
   is one stay in `validating`.
3. **A case with neither won nor lost is open.** That is the censored case the
   corrected metrics are built for: 98 of the 31,509 applications at the end of the log.

**Worked example (a real application from the sample, Application_37839400):**

| Date (UTC) | Status | Stage |
|---|---|---|
| 4 Jan 2016 | Create Application, Concept, Accepted | created, then accepted |
| 9 Jan | Complete | offer_sent |
| 2 Feb | Validating, Incomplete | validating |
| 3 Feb | Validating, Pending | validating (no change), then won |

So it spent 0 days in created (entered and left on 4 January), 5 days in accepted
(4 to 9 January), 24 days in offer_sent (9 January to 2 February) and 1 day in
validating, and was won.

One finding from the mapping is worth knowing: of the 9,307 applications cancelled
straight after the offer was sent, 7,124 were cancelled exactly 31 days later. That is
a rule (no answer, application closed), not 7,124 separate decisions. A partner
pipeline often has the same thing: "no reply in a month, mark lost". It means a
conversion window shorter than a month cannot see most of the losses.

Once mapped, the loan cases go through exactly the same metric code as the partners;
`python -m partner_followup bpi-stages` prints the result.

## 11. The replay: which estimate was closer?

The idea is a time machine. Take the loan log, pretend today is 31 March 2016, and hide
every event after that day. Now compute the pipeline numbers exactly as the app would
have on 31 March: the naive ones and the corrected ones. Then uncover the rest of the
log and see what those same applications actually did. Whichever estimate was nearer
to what happened was the better forecast. Do this at the end of every month of 2016
and count.

Three details make the comparison fair:

1. **Only what was visible.** The hidden events are not just ignored at the end; the
   log is cut first and the stage mapping is rebuilt from what is left. A test turns
   every event after the cutoff into a nonsense status that would crash the mapping if
   it were read, and checks that the estimates come out the same.
2. **The same applications.** For conversion, the "later" number is: of the
   applications that had reached `offer_sent` by 31 March, the share that ever reached
   `validating` in the whole log. For time in stage, it is the median final length of
   the stays that had started by 31 March.
3. **Errors in plain units.** Conversion errors are in percentage points (estimate
   60%, later 70%: error 10 points); time errors in days.

**Worked example (from the test, six invented applications, cutoff 31 January, 10-day
window).** Four applications had an offer sent by 31 January (call them A, B, C and F).
Two of them, A and F, had reached `validating` by then, so the naive conversion is
2 of 4 = 50%. The matured version only counts offers sent at least 10 days before the
cutoff (A, B, F) and asks who reached validating within 10 days: only F, so 1 of 3 =
33%. Uncovering February shows C reached validating on 20 February, so the later
answer is 3 of 4 = 75%. Naive is 25 points off, matured 42 points off: here the naive
number was closer, because A took 15 days, longer than the window. The same six
applications give the opposite result for time in `offer_sent`: naive 9.5 days
(from the two finished stays), Kaplan-Meier 15, later 20.5, so the corrected number
was closer.

**On the 651 real applications in the sample** (`python scripts/replay.py`), matured
conversion was closer at 11 of the 12 month-end cutoffs and naive at none (on 31
January nothing had been in a stage for 30 days, so there was nothing to compare).
Kaplan-Meier time in stage was closer at 7, naive at 2, and 3 were ties. Step by step
it is not one-sided: for `validating -> won` naive was closer at 5 of 11 cutoffs. The
full tables are in `results/replay_sample.md`.

**On all 31,509 applications** (`python scripts/fetch_bpi2017.py`, then `python
scripts/replay.py --events data/raw/bpi2017_application_events.csv --name replay_full`),
matured conversion was closer at all 12 cutoffs and Kaplan-Meier time in stage at 9,
with 3 ties and naive closer at none. The clearest case is the first cutoff, 31 January
2016: of the 2,026 applications that had an offer sent by then, 45.2% had reached
`validating`, but by the end of the log 69.7% did. The naive number was 24.5 points low
because it counted offers sent a few days earlier as failures. The naive error shrinks
to 0.67 points by 31 December, once most visible applications have finished; that is the
whole point of the correction: it matters most when the pipeline is young. Even here,
for `validating -> won` naive was closer at 3 of the 11 compared cutoffs. Tables are in
`results/replay_full.md`.

How to say what it means in an interview: on this loan log the corrected numbers were
as good or better at every month end, and the naive ones were most wrong early on. It
does not prove the same for a partnership pipeline, it does not say 30 days is the right
window, and the twelve cutoffs are not twelve independent trials, because each one
contains all the applications of the ones before. The result is reported however it
comes out; a correction that loses is still worth knowing about.

## 12. The weekly spreadsheet

Managers do not open an API page; they open a spreadsheet. So once a week (on a
Monday, say) the app can write one Excel file with two tabs:

- **Follow-ups**: the follow-up queue for the report date, most overdue first. Each row
  is one partner: who owns it, its stage and fit score, the day it was due, how many
  business days late it is, the last contact and the written reason. The dates are
  real dates, so the tab can be sorted or filtered by due date like any sheet.
- **Pipeline metrics**: the same numbers as `GET /metrics`, with the naive figure and
  the corrected one in neighbouring columns. On the demo data, the contacted row reads:
  9 partners entered, 5 moved on, 3 still there, naive 55.6%; 6 had been in the stage
  at least 30 days, 4 of them moved on within 30 days, corrected 66.7%. A manager sees
  in one line that the snapshot number is held down by three partners who simply have
  not had time yet.

Run it with `python -m partner_followup weekly --db demo.db --as-of 2026-12-04` or
download it from `GET /export/weekly.xlsx` on the `/docs` page.

Two safety details. First, a spreadsheet treats text starting with `=` as a formula,
and so does the library that writes the file; every text cell is marked as text, so a
partner name like `=HYPERLINK(...)` shows as typed and never runs. Second, the demo
partners are invented: when every partner's web address ends in `.example`, the second
row of each tab says the figures are illustrative only, so a screenshot of the file
cannot be mistaken for real results.

The tests open the generated file and check the tab names, the header rows, and a few
cells worked out by hand, for example Kestrel Launch Lab in the first row: last contact
Wednesday 11 November, five business days later is 18 November, and 11 business days
late on 4 December because Thanksgiving is skipped.

## 13. The daily job, and why it counts its rows

A report is only as good as the data that went into it. If ten rows of a spreadsheet
silently fail to load, the follow-up list looks complete and is not. So the daily job
works like a careful clerk: it counts what came in, counts what went into the
database, and refuses to hand out the report if the two do not match.

It runs five steps, always in this order:

1. **Extract.** Copy the three spreadsheets (partners, stage moves, contacts), count
   their rows with a simple reader that knows nothing about partners, and take a
   fingerprint (SHA-256) of each file, so the digest says exactly which files it read.
2. **Load.** Put the copies into a brand-new, empty database using the normal import,
   which rejects bad rows with a reason.
3. **Transform.** Build the follow-up list and the pipeline numbers, both versions.
4. **Check.** For every file: rows in the file = rows loaded + rows merged + rows
   rejected. "Merged" means a row that repeats one already loaded (the same partner
   twice, say). Then: rows in the database table = rows reported loaded.
5. **Publish.** Only if every check passed: write the digest and the files.

On the demo data the check reads: partners 12 = 12 + 0 + 0, stage moves 46 = 46 + 0 + 0,
contacts 25 = 25 + 0 + 0. In a test, one partner row is added twice and one with a bad
web address: 14 = 12 loaded + 1 merged + 1 rejected, which still adds up, so the job
publishes and lists the rejected row. In another test the loader is made to drop the
last contact without saying so: 25 rows in the file, only 24 accounted for, so the job
stops, publishes nothing and writes a short "checks failed" note instead.

Two design choices worth explaining:

- **A rejected row does not stop the job; a missing row does.** A rejected row is known
  and explained, so the report can still go out with it listed. A row that vanished is
  unknown, so nothing built from the data can be trusted.
- **Same inputs, same bytes.** The output contains no clock time and lists rows in a
  fixed order; even the Excel file, which normally records when it was saved, is
  stamped with the report date instead. So running the job twice for 4 December gives
  identical files, and if the files change, the data changed. That makes re-running a
  failed job safe and makes any difference easy to explain.

The output for 4 December lands in `runs/2026-12-04/`: `digest.md` (the readable
summary), `followups.csv`, `conversion.csv`, `time_in_stage.csv`, `reconciliation.csv`,
`rejected_rows.csv` and `pipeline.xlsx` (the weekly workbook's two sheets).

## 14. The scheduled run, and how to read its summary

A daily job is only useful if it actually runs every day without someone remembering
to start it. GitHub Actions, the service that already runs the tests, can also start a
job on a timetable. The file `.github/workflows/daily.yml` tells it: every day at 06:15
UTC (and whenever someone presses "Run workflow"), take a fresh Linux machine, install
the project, and run

```
python -m partner_followup daily --as-of 2026-12-04 --out runs --summary "$GITHUB_STEP_SUMMARY"
```

`$GITHUB_STEP_SUMMARY` is a file GitHub gives every step; whatever is written to it is
shown on the run's page. So the digest, the same text as `runs/2026-12-04/digest.md`,
appears right there: the row-count checks, the 8 follow-ups due on the demo data, the
pipeline tables and the file fingerprints. The `runs/` folder with the CSVs and the
workbook is attached to the run as a download.

Three choices worth explaining:

- **A fixed date, not today.** The demo data is invented and ends in early December
  2026. With today's date the follow-up list would slowly turn into "everyone is
  months overdue", which shows nothing. With a fixed date every run should give the
  same digest, so if the summary ever changes, the code or the data changed, and the
  job's "same inputs, same bytes" promise is being tested every day.
- **No secrets, no email.** The workflow only reads the repository (`contents: read`),
  needs no passwords or tokens, and posts nowhere except its own run page. Someone
  copying it for a real team would point `--source` at an exported sheet; sending the
  digest anywhere would be a separate, deliberate step.
- **A failed check still shows up.** If the counts do not add up, the command writes the
  "checks failed, nothing published" note to the summary instead of the digest and
  exits with an error, so the run turns red and the reason is the first thing on the
  page. The upload step runs anyway, so the failure note can be downloaded too.

**The pictures in the README.** The README shows two images: this run summary and the
replay table from section 11. Both are real output, not drawings. The script
`scripts/screenshot_runs.py` runs the daily job with the workflow's own command, takes
the summary file it writes, turns that markdown into a plain web page and photographs it
with a headless Chrome browser; the replay picture is made the same way from the
committed `results/replay_full.md`. They are rendered on this machine rather than
captured from github.com, which needs no sign-in and gives the same picture every
time, and a grey strip at the top of each image says where it came from. If the code
or the data change, running the script again updates both pictures, and
`tests/test_screenshot_runs.py` checks that the pages it photographs hold the same
figures the README quotes (8 follow-ups, Kestrel Launch Lab 11 business days overdue,
12 of 12 cutoffs for matured conversion on the full log).

## 15. How the pieces fit together

The README has a diagram of the whole project. Read it as two flows that share the
same pipeline-number code in the middle.

- **The CRM flow.** A spreadsheet of partners, stage moves and contacts goes in. The
  importer checks every row and stores the good ones in a small database whose stage
  history cannot be rewritten. From there, the follow-up queue, the pipeline numbers
  (naive and corrected) and the weekly spreadsheet are worked out. The daily job does
  all of this in one go for one date, checks that every row is accounted for, and only
  then publishes its digest; the API serves the same results on request.
- **The test-on-real-data flow.** The real loan-application log is downloaded, its
  statuses are turned into the same kind of stage history, and the replay asks, at each
  past month end, which pipeline number was closer to what later happened. The answers
  are saved in `results/`.

Each box in the diagram is one file of the code, and each arrow between two boxes
means one file uses the other. A test reads the code and the README and fails if a
file is missing from the diagram, if an arrow is missing, or if an arrow points at a
connection the code does not have, so the picture stays a true map rather than a
drawing that slowly goes out of date.

## 16. Where every number in the README comes from

A number is only worth quoting if someone else can get it again. So the README's
Results section opens with a small table, one line per group of figures, giving three
things:

- **The data set.** *Real BPI 2017* is the public loan-application log: real
  applications, but loans, not partnerships. *Invented demo* is the twelve made-up
  partners, so those figures only show what the tool prints, not how real outreach
  goes. *Invented test history* is the ten-partner example inside the tests, worked
  out by hand.
- **The command** that prints the figures, for example
  `python -m partner_followup metrics --db demo.db --as-of 2026-12-04`.
- **The date** it was run.

Each group then has its own heading repeating those three things before the figures.
A test reads this table, checks every group has all three, and runs the demo and
sample commands again to check the tables in the README still match what they print.
So if a code change moves a number, the tests fail until the README is updated.

The badge at the top of the README is a small picture GitHub draws from the latest
test run on `main`: green "passing" means every test passed on the last change. It is
the at-a-glance answer to "does this still work?", and the Results table is the answer
to "where did this number come from?".

One figure needed a small code change to qualify: that most loan offers that are
cancelled are cancelled exactly 31 days after the offer. No command printed it
before; now `bpi-stages` prints it as its own line, "Cancelled straight from offer_sent",
so it comes from a command like everything else (7,124 of 9,307 on the full log, 139
of 182 on the sample).

## 17. The changelog: how the project grew

`CHANGELOG.md` is the project's diary of what changed, written for someone who uses
the tool rather than someone reading the code. It follows a common layout called
"Keep a Changelog": one heading per version, newest first, and under each heading the
changes sorted into *Added* (new things), *Changed* (things that now work differently)
and *Fixed* (things that were wrong).

There are three headings today, newest first:

- **Unreleased** is where the next change is written down. It was empty ("Nothing
  yet.") on release day because everything up to then went into 1.0.0; fixes made
  since, such as the oversized audience size in #41, are listed here. It has no date
  because nothing in it has been released yet.
- **1.0.0, 6 December 2026** is the release: everything merged since the foundation,
  pull requests #21 to #37 and the work on issues #18 to #20. Each line ends with the
  number of the pull request (or issue) that added it, so a reader can open it and see
  the exact change. 1.0.0 is also the version written in `pyproject.toml`, the file that
  tells Python what the package is called and which version it is, and the version
  the `/docs` page shows.
- **0.1.0, 5 December 2026** is the foundation: the database, fit score, pipeline
  rules, follow-up queue, CSV import, API and the BPI download script, committed before
  any pull request.

The version number has three parts, major.minor.patch. A version below 1.0 says
"still taking shape"; 1.0.0 says "the main features are in and their behaviour is
settled". The version heading moves only when a release is made, not with every merge.

A test (`tests/test_changelog.py`) keeps this honest: the newest numbered heading must
match the version in `pyproject.toml`, every line since 0.1.0 must name its pull
request or issue, and, when the full git history is available, every merged pull
request in git must appear, the 0.1.0 date must be the date of the last foundation
commit and the 1.0.0 date the day the version was set to 1.0.0.

### The 1.0.0 release

Moving from "Unreleased" to "1.0.0" is a promise: the features on the roadmap are all
in, and anyone who uses them can expect them to keep working the same way. Making the
release took four steps:

1. **Check everything still holds.** All tests run, the replay is run again on the
   sample and on the full loan log, and the output must equal the committed results
   files exactly. The daily job is run twice for the same date and the two folders must
   be identical.
2. **Change the version number** in `pyproject.toml` and in the package, so the
   `/docs` page says 1.0.0.
3. **Date the changelog.** The lines under Unreleased move under a `1.0.0` heading
   with the day of the release.
4. **Write release notes** (`docs/RELEASE_NOTES.md`): a one-page summary for someone
   who will not read every changelog line, with the headline results and the command
   behind each. A test (`tests/test_release_notes.py`) reads each figure back from
   the same command or file, so the notes cannot drift from the code.

After the pull request is merged, the merge commit on `main` gets the tag `v1.0.0`,
which is what the 1.0.0 link at the bottom of the changelog points at.

## 18. What I learned, and what comes next

Two README sections answer the questions interviewers ask most: "what did building
this teach you?" and "what would you do next?". They are kept short and tied to this
code, and a test (`tests/test_readme_lessons.py`) checks them the same way the Results
section is checked.

**What I learned** has six points. The two that matter most go together. First,
snapshot pipeline numbers are wrong in a known direction: a partner still waiting has
not failed, but the naive count treats it as not converted, so a young pipeline looks
worse than it is. The clearest real example is from the loan log: frozen on 31 January
2016, the naive figure said 45.2% of offers came back, while the full log later showed
69.7%. Second, censoring is the fix: count only partners who have had the full time to
move on (matured cohorts), and count a partner still waiting as "at least this long"
(Kaplan-Meier). The other points are that rules on history must live in the database to
be trusted, that a CSV must be able to go out to a spreadsheet and come back unchanged,
that a job should check its own row counts before publishing, and that mapping real data
onto your stages is a judgement you write down.

The test re-runs the demo metrics and reads the committed replay results to check each
number, and tries each claim on the code: it sends an UPDATE and a DELETE straight to the
history tables and expects both refused, it exports a cell starting with "+44 20" and
checks the import gives it back unchanged, and so on.

**Next steps** opens with "These are not built", because a next step described as if it
existed would be a claim the code does not support. Each step first says what the code
does today: no logins and no record of who made a change, one list of 2026 US holidays,
fit-score points written by hand with no real outcomes to learn from. The test checks
those facts are still true, so the section has to be updated the day one of them is
built.

## Questions you might be asked

**What are the codes 404, 409 and 422?** Standard web answers: 404 means the thing
you named does not exist, 409 means the request clashes with what is already stored,
422 means the request itself is malformed. Using the standard codes lets any other
tool understand the answer without reading the message.

**Why an API with no website?** The interactive `/docs` page lets anyone try every
function from a browser, and any other tool (a sheet script, a dashboard) can call the
same endpoints. Building a custom front end would add work without adding a skill
the project is meant to show.

**Why SQLite?** It is one file, needs no server, and is enough for thousands of
partners. The stage history and follow-up log rules are enforced inside it with triggers.

**Why can a snooze not simply hide a partner for good?** Because then the queue would
stop being trustworthy: a snooze always has a return date and a written reason, and
"done" only lasts until the next contact.

**How do you know the numbers are right?** Each test uses a small example worked out
by hand, like the Kestrel examples above, and checks the code gets the same answer.

**Why AND and not OR for filters?** A segment is a narrowing: each condition you add
should make the list shorter, never longer. With AND, adding a filter can only remove
partners, which is what people expect.

**Why not just delete the `=` from risky cells?** Because then the record would
change on the way round: a summary that really said "+44 20..." would lose its plus
sign. Quoting keeps the text exactly and only changes how a spreadsheet reads it.

**Why are the metrics written in SQL and not Python?** A view lives in the database, so
anyone with a database tool (or a BI dashboard) gets the same numbers as the app,
without running any Python. The "next entry" lookup and the median use window
functions, which compare each row with the rows around it in the same partner's or
stage's history.

**Why is Kaplan-Meier written in Python and not SQL like the naive views?** Each
step depends on the step before (the share still in the stage is multiplied down day
by day), which is clumsy in SQL and easy to follow in a short loop. The stays it reads
still come from the `stage_spells` view, so both versions start from the same data.

**Why not just wait until every partner has finished?** Some never do, and the people
asking want an answer this month. Kaplan-Meier uses what is already known about the
open partners ("at least 30 days") instead of waiting or guessing.

**Why show the naive numbers at all if they are biased?** Because they are the numbers
people already quote. A correction is only convincing next to the thing it corrects.

**Why map loan statuses yourself instead of using the log as it is?** The metric code
only understands "entered this stage on this date". Someone has to decide which status
counts as which stage, and that decision changes the numbers: if "Incomplete" were its
own stage, cases would bounce back and forth and conversion would be meaningless. The
decision is written down with its reasons so it can be challenged, the same as the fit
score.

**Why count cutoffs instead of one overall error?** Because the question a manager
asks is "on a typical month, which number should I trust?". Counting months where one
estimate was closer answers that directly, and the per-cutoff errors are in the table
for anyone who wants the size of the gap too.

**Why write values into the spreadsheet and not formulas?** The numbers are worked out
once, by the tested code, so the sheet and the API always agree. Formulas copied into a
sheet can be edited or broken by accident, and then two versions of "conversion" would
be in circulation, which is the problem this project is meant to fix.

**Why load into a fresh database every day instead of updating one?** A fresh load
means the day's report depends only on the day's files, so the counts can be checked
exactly: every row in the table must have come from this run. Updating a database that
already holds yesterday's rows would mix the two and hide a missing row.

**Why not just publish and fix problems later?** Because people act on the follow-up
list. A list with a partner silently missing is worse than no list, since nobody knows
to look for the gap. Stopping is visible; a quiet gap is not.

**Does it email partners?** No. There is a test that fails if any mail-sending code or
library is ever added.

**Why does the scheduled run use the same date every day?** So a change in its output
means something. The demo data does not grow, so a moving date would only make every
partner look more overdue; a fixed date turns the run into a daily check that the
job still gives the same answer from the same files.
