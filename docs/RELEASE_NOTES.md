# partner-followup 1.0.0 release notes

Released 2026-12-06. The full list of changes, one line per pull request, is in
[CHANGELOG.md](../CHANGELOG.md).

1.0.0 marks the end of the planned work in [docs/ROADMAP.md](ROADMAP.md): all twenty
items are done. The features below are in place and their behaviour is settled; later
changes will be listed under a new version heading.

## What the release contains

- **A partner CRM run as an API.** Partners with tags and owners, a fit score whose
  points are listed line by line from `fit_score.toml`, pipeline stages with enforced
  moves and a required reason for lost or parked, and a contact log. The stage history
  and the follow-up log are append-only: database triggers refuse edits and deletes.
- **A follow-up queue.** Who to contact today and why, with due dates in business days
  that skip weekends and the holidays in `followups.toml`. Items can be marked done or
  snoozed to a date with a note, and every action is kept.
- **Spreadsheet in and out.** CSV import with a reason for every rejected row and
  domain-based duplicate matching, and CSV export in the same format with formula-like
  cells quoted, so export then import gives the same records.
- **Pipeline metrics two ways.** Naive conversion, time in stage and response rate as
  SQL views, and censoring-aware versions (matured cohorts and Kaplan-Meier) next to
  them, from the `metrics` command, `GET /metrics` and a weekly Excel workbook.
- **A daily job that checks itself.** It loads the CSVs into a fresh database, checks
  that every source row was loaded, merged or rejected, and publishes a digest and its
  files only when the counts add up. A scheduled GitHub Actions workflow runs it on the
  invented demo data.
- **A test on real data.** The BPI Challenge 2017 loan-application log (real, public,
  anonymised; loan applications, not partnerships) is mapped onto five stages, and a
  replay freezes it at each month end of 2016 to see which estimate was closer to what
  the full log later showed.
- It never sends email.

## Results this release ships with

Each figure below was re-run for this release on 2026-12-06 with the command shown and
matched the committed files. `tests/test_release_notes.py` reads them back from the
same commands and files.

Replay benchmark, BPI 2017 loan applications, 12 month-end cutoffs in 2016, 30-day window:

| Log | Command | Conversion: matured closer / naive closer | Time in stage: Kaplan-Meier closer / naive closer / tie |
|---|---|---|---|
| Full log, 31,509 applications | `python scripts/replay.py --events data/raw/bpi2017_application_events.csv --name replay_full` | 12 / 0 | 9 / 0 / 3 |
| Committed sample, 651 applications | `python scripts/replay.py` | 11 / 0 (1 cutoff not compared) | 7 / 2 / 3 |

Offer cancellations (`python -m partner_followup bpi-stages`, add `--events` for the
full log): of applications cancelled straight from `offer_sent`, 7,124 of 9,307 on the
full log and 139 of 182 on the sample were cancelled exactly 31 days after the offer.

Daily job on the invented demo data (`python -m partner_followup daily --as-of 2026-12-04`),
illustrative only: 12 partners, 46 stage moves and 25 contacts loaded with none
rejected, 8 follow-ups due, and two runs for the same date gave byte-identical files.

## How to check it

```
python -m pip install -e ".[test]"
python -m pytest -q
python scripts/replay.py && git diff --exit-code results/
python -m partner_followup serve --db demo.db   # after seed; /docs shows version 1.0.0
```

The same steps run in CI on every push and pull request (`.github/workflows/ci.yml`).

## Known limits

The Limitations section of the README lists them. The main ones: the demo partners are
invented, so no figure on them says anything about real outreach; the real-data test
is on loan applications, which are not partnerships; the replay uses one 30-day window;
and there are no logins, so nobody's changes are attributed.

## After merging

Tag the merge commit on `main` as `v1.0.0` and publish a GitHub release with this
file as its text. The `[1.0.0]` link at the bottom of CHANGELOG.md points at that tag.
