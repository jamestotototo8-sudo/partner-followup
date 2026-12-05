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
