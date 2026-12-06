# Data

The project uses two kinds of data. Only the first one is real.

## 1. BPI Challenge 2017 event log (real, public, anonymised)

| | |
|---|---|
| What | Loan applications at a Dutch financial institute, January 2016 to February 2017, with a timestamp for every status change. Customer and staff identities are anonymised by the publisher. |
| Publisher | 4TU.ResearchData, author Boudewijn van Dongen |
| Source | https://doi.org/10.4121/uuid:5f3067df-f10b-45da-b98b-86ae4c7a310b |
| File | `BPI Challenge 2017.xes.gz`, 29,658,747 bytes, MD5 `10b37a2f78e870d78406198403ff13d2` |
| Licence | 4TU General Terms of Use, https://doi.org/10.4121/resource:terms_of_use (as listed on the dataset page, read on 2026-12-05) |
| Citation | van Dongen, Boudewijn (2017): BPI Challenge 2017. 4TU.ResearchData. Dataset. https://doi.org/10.4121/uuid:5f3067df-f10b-45da-b98b-86ae4c7a310b |
| Retrieved | 2026-12-05, by `scripts/fetch_bpi2017.py`; no sign-in needed |

**Why a loan log in a partner CRM?** No public dataset records real partnership
pipelines with timestamps. This log has the same shape: cases enter, move through
stages, and end won (`A_Pending`: loan paid out), lost (`A_Denied`, `A_Cancelled`)
or are still open. The project uses it only to check whether its pipeline metric
code gives the right answer on real, messy timestamps. It is not partnership data,
and no result from it is described as one.

### What the terms allow, and how this repository follows them

The 4TU General Terms of Use (version of August 2016, a two-page PDF linked from the
licence page) say, in short:

- Cite the source and name the rights-holder (the dataset creator) whenever the data is
  used or distributed. This repository does so here, in the README and in
  `data/extract/README.md`, which also asks anyone who passes the file on to keep the
  acknowledgement.
- Part or all of the dataset may be distributed to others with that acknowledgement.
  The committed sample is a small part (651 of 31,509 cases).
- Remixing, transforming or building on the data is allowed for non-commercial
  purposes only. This is a non-commercial portfolio project. The MIT licence covers
  the code only, not the sample data.
- Publications that use the data should be reported to 4TU.ResearchData (article 3);
  see docs/ROADMAP.md.

### What the fetch script does

```
python scripts/fetch_bpi2017.py
```

1. Downloads the file into `data/raw/` (not committed) and checks the MD5 above.
2. Streams through the XML and keeps only events whose `EventOrigin` is
   `Application` (the application's own status changes). Workflow (`W_`) and
   offer (`O_`) events are dropped.
3. Converts every timestamp to UTC, to the second.
4. Writes `data/raw/bpi2017_application_events.csv` with every kept event (not committed),
   and `data/extract/bpi2017_sample.csv` with the cases whose number is divisible by 50
   (committed, so the tests run offline).
5. Writes `data/extract/bpi2017_manifest.json` with the source, checksum, date and row counts.

### Row counts from the run on 2026-12-05

| | Count |
|---|---|
| Cases (applications) in the log | 31,509 |
| Application-status events kept | 239,595 |
| Cases in the committed sample | 651 |
| Events in the committed sample | 4,990 |

The 239,595 kept events equal the sum of the ten `A_` activity counts that the
log's own header lists (for example `A_Create Application` 31,509, `A_Validating`
38,816, `A_Pending` 17,228), so no application event was lost in parsing.

### From application statuses to pipeline stages

The metric code expects a partner-style history: a few stages in a fixed order, each
entered on a date, ending won, lost or still open. `src/partner_followup/bpi_stages.py`
turns each application into that shape with this table:

| A_ activity (events in the full log) | Stage | Order |
|---|---|---|
| `A_Create Application` (31,509), `A_Submitted` (20,423), `A_Concept` (31,509) | `created` | 1 |
| `A_Accepted` (31,509) | `accepted` | 2 |
| `A_Complete` (31,362) | `offer_sent` | 3 |
| `A_Validating` (38,816), `A_Incomplete` (23,055) | `validating` | 4 |
| `A_Pending` (17,228) | `won` | outcome |
| `A_Denied` (3,753), `A_Cancelled` (10,431) | `lost` | outcome |

Why each line:

- **created.** `A_Create Application` opens every case. `A_Submitted` appears in
  20,423 of the 31,509 cases, and in all of them within 26 seconds of
  `A_Create Application` (20,404 within 2 seconds); `A_Concept` follows in every case.
  None of the three is a decision by anyone, and in 509 of the 651 sample cases (24,956
  of the full log) the next event has the very same timestamp as
  `A_Create Application`, so splitting them would create stages that last a few
  seconds. They are one stage.
- **accepted.** `A_Accepted` is the bank's first decision: it will prepare an offer.
  Every case reaches it.
- **offer_sent.** `A_Complete` follows once the offer has gone to the customer; the
  next move is the customer's. This is the stage where most cases stop: of the 14,183
  lost cases, 9,307 are cancelled straight from here, and 7,124 of those 9,307
  cancellations come exactly 31 calendar days after `A_Complete` (the "Cancelled
  straight from offer_sent" line printed by `bpi-stages`). That pattern looks
  like an automatic cancellation when the customer does not answer, not a person
  deciding; it matters for the replay, because a window shorter than 31 days cannot see
  those losses.
- **validating.** `A_Validating` starts when the customer sends the documents back.
  `A_Incomplete` means something is missing, and the case goes back and forth (in the
  sample up to four `A_Incomplete` rounds, in the full log up to seven). Making `A_Incomplete` its own stage would make cases move
  backwards, which the partner pipeline never does, so the whole loop is one stay,
  entered at the first `A_Validating`.
- **won.** `A_Pending` means the documents are complete and the loan is to be paid
  out. Nothing follows it in the log, so it is the closest the log has to a signed
  deal. The payout itself is not recorded.
- **lost.** `A_Denied` is the bank saying no; `A_Cancelled` is the application
  ending on the customer's side or by the timeout above. Both close the case. The
  activity is kept as the stage's reason, like the written reason a lost partner needs.

Rules, applied to each case in event order:

1. A case enters a stage at the first event that maps to it.
2. Stages only move forward; an event that maps to the current stage or an earlier one
   adds nothing.
3. `won` or `lost` can follow any open stage and closes the case. Any later event is
   ignored and counted.
4. A case with no `won` or `lost` event is **open**: still in its last stage. Open cases
   are the censored cases the corrected metrics are for.
5. An activity not in the table stops the run with an error, so a status added in a
   later release of the log has to be mapped on purpose.
6. In the database the metric code reads, each entry keeps only its UTC date, as a
   partner stage move does, so naive and Kaplan-Meier time in stage are both whole
   calendar days. A stage entered and left on the same day lasts 0 days.

The stage line `created -> accepted -> offer_sent -> validating -> won` takes the place
of the partner line `identified -> ... -> won`; the metric SQL views and `censoring.py`
take the line as a parameter and are otherwise unchanged.

What the mapping drops: offer (`O_`) and workflow (`W_`) events, so how many offers a
customer got and how long staff worked on a case are not used; and the time of day.

**Checks, from `python -m partner_followup bpi-stages` (sample) and
`python -m partner_followup bpi-stages --events data/raw/bpi2017_application_events.csv`
(full log, after the fetch script), run on 2026-12-05:**

| | Sample | Full log |
|---|---|---|
| Applications | 651 | 31,509 |
| Won | 368 | 17,228 |
| Lost (denied + cancelled) | 281 (74 + 207) | 14,183 (3,752 + 10,431) |
| Open at the end of the log | 2 | 98 |
| Reached `offer_sent` | 650 | 31,362 |
| Reached `validating` | 465 | 21,870 |
| Events ignored after an outcome | 0 | 1 |

Every case starts in `created`, moves only forward, and ends won, lost or open; no case
in either file goes backwards or skips from `offer_sent` to `won` without `validating`.
The only path that skips an open stage is lost straight from `accepted` (1 sample case,
147 in the full log), which the partner pipeline also allows. The one ignored event is
a second `A_Denied` on a case already denied, which is why the full log has 3,753
`A_Denied` events but 3,752 denied cases. The 98 open cases sit in `offer_sent` (53)
or `validating` (45); the log ends on 1 February 2017, and the oldest of them has had
no status change since 1 November 2016. Whether those are still alive or quietly
dead is exactly what the log cannot say. `tests/test_bpi_stages.py` checks these
properties on the hand-written fixture and the committed sample, and on the full log
when it has been downloaded.

## 2. Demo partners (invented)

`data/demo/` holds 12 partners, 46 stage moves and 25 contact-log rows written by
hand for this repository. The organisations are fictional and every web domain ends
in `.example`, a name reserved for documentation by RFC 2606
(https://www.rfc-editor.org/rfc/rfc2606), so nothing in them can reach a real inbox.
They are synthetic, exist only to show the app working, and back no performance claim.
No employer's records, partners or process are used anywhere in this repository.

## Test fixture

`tests/fixtures/tiny_log.xes` is a synthetic two-case log written by hand in the same
format as the BPI file, used to test the parser.
