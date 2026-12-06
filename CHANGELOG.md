# Changelog

All notable changes to this project are listed here.

## [Unreleased]

- Follow-up waits per stage and a list of holiday dates are read from
  `src/partner_followup/followups.toml` (or a file passed with `--followups-config`);
  holidays are skipped like weekends, so 26 November 2026 (US Thanksgiving) is no
  longer counted as a working day.
- The `/docs` page shows real field names and worked examples for every endpoint
  instead of `additionalProp1`.
- New `POST /partners` and `POST /partners/{id}/contacts` add partners and log contacts
  without a CSV, with the importer's checks: 422 with a message per field for bad input,
  409 for a domain already on file or a contact already logged, 404 for an unknown partner.
- `GET /partners/{id}` now includes each contact's `id`, returns `has_partner_program` and
  `warm_intro` as true/false instead of 1/0, and no longer repeats the domain as `partner_key`.
- Follow-up queue items can be marked done (`POST /partners/{id}/followup/done`) or snoozed
  to a date with a note (`POST /partners/{id}/followup/snooze`). A done item stays out of the
  queue until the next contact or stage move; a snoozed item returns on its date, or the next
  business day if that is a weekend or holiday. Every action is kept, append-only, and listed
  by `GET /partners/{id}/followup/history`. Queue items back from a snooze show `snoozed_until`.
- `GET /partners` can be filtered by `tag` (repeat it to require several tags), `stage`,
  `min_fit` and `owner`, and `GET /followups` by `owner` and `min_fit`. Filters combine
  with AND; tags and owners match regardless of case. An unknown stage, a blank tag or
  owner, or a negative `min_fit` is refused with a 422.
- New `POST /partners/{id}/tags` and `DELETE /partners/{id}/tags/{tag}` add and remove
  tags and return the partner with its updated fit score.
- The invented demo partners now have two owners, `kb` and `jr`, six each.
- New `export` command and `GET /export/partners.csv`, `/export/stages.csv` and
  `/export/contacts.csv` write the data in the importer's CSV format. Cells starting with
  `=`, `+`, `-`, `@`, a tab or a carriage return get a leading single quote so a
  spreadsheet shows them as text; the importer removes that quote again, so export then
  import gives the same records.
- Import and `POST /partners` normalise domains before matching: case, scheme, a leading
  `www.` and any path are removed, so `https://www.Acme.example/` updates `acme.example`
  instead of adding a second partner. Partners whose names match apart from case, spaces
  and punctuation but whose domains differ are kept separate and listed as possible
  duplicates in the import report and the `seed` output.
- New `metrics` command prints naive pipeline metrics: stage-to-stage conversion,
  median and mean calendar days in each stage, and the response rate (share of
  partners written to who replied afterwards), with how many partners are still in
  each stage. `--json` gives the same figures as JSON. They come from SQL views
  (`stage_spells`, `stage_conversion`, `stage_time`, `response_rate`) created in every
  database, so any SQLite tool can read them.
- The `metrics` command also prints censoring-aware figures: matured-cohort conversion
  (only partners who entered a stage at least `--window` days earlier, default 30,
  counting a move within that many days) and the Kaplan-Meier median time in each
  stage, which counts stays still open as "at least this long" instead of leaving them
  out. Both are worked out as of `--as-of` (default: the last date in the stage
  history) and ignore anything recorded later. `--json` adds them under
  `censoring_aware`, with the survival table behind each median.
- New `bpi-stages` command maps the BPI 2017 loan-application statuses onto five ordered
  stages (`created`, `accepted`, `offer_sent`, `validating`, then `won` or `lost`) and runs
  the same naive and censoring-aware metrics on them. It reads the committed sample by
  default, or the full log with `--events`; `--as-of`, `--window` and `--json` work as in
  `metrics`. The mapping and its reasons are in docs/DATA.md.
- New `scripts/replay.py` freezes the mapped BPI 2017 log at the end of each month of 2016,
  computes naive and censoring-aware conversion and median time in stage from what was
  visible that day, and scores both against what the full log later showed. Absolute
  errors per cutoff go to `results/replay_sample.json` and `results/replay_sample.md`,
  with the number of cutoffs where each estimate was closer. `--events`, `--window`,
  `--cutoffs`, `--out` and `--name` change the input, window, dates and output files.
- The replay has been run on all 31,509 BPI 2017 applications; the results are committed in
  `results/replay_full.json` and `results/replay_full.md`, and the README Results section
  shows the sample and full-log tables side by side, with the commands, the run date and
  what the comparison does and does not show.
- New `GET /metrics` returns stage conversion and time in stage with the naive and the
  censoring-aware figure side by side for each step and stage, plus the response rate;
  `as_of` and `window` work as on the `metrics` command, and a window below 1 is refused
  with a 422.
- New `weekly` command and `GET /export/weekly.xlsx` write an Excel workbook (openpyxl,
  now a dependency) with a `Follow-ups` sheet (the queue for the report date, with owner)
  and a `Pipeline metrics` sheet (the side-by-side tables and the response rate). Text
  that starts with `=` is stored as text, not a formula, and on the invented demo data
  each sheet is labelled illustrative only.
- New `daily` command runs the daily job for a report date: it copies partners.csv, stages.csv
  and contacts.csv, loads them into a fresh database, builds the follow-up queue and the
  pipeline metrics, and checks that every source row is loaded, merged into a repeat or
  rejected, and that each table holds exactly the rows reported loaded. Only if every check
  passes does it publish `runs/<date>/`: `digest.md`, `followups.csv`, `conversion.csv`,
  `time_in_stage.csv`, `reconciliation.csv`, `rejected_rows.csv` and `pipeline.xlsx`. A failed
  check publishes nothing, keeps any earlier folder for that date, writes
  `runs/<date>.failed.md` and exits with status 1. Two runs for the same date give
  byte-identical files.
- New `--summary PATH` option on the `daily` command appends the digest, or the failure
  report when a check failed, to a markdown file; a malformed `--as-of` is now refused with
  a message instead of a traceback.
- New scheduled workflow `.github/workflows/daily.yml` (daily at 06:15 UTC and on demand)
  runs the daily job on the invented demo data for 4 December 2026, shows the digest as
  the Actions run summary and uploads `runs/` as the `daily-job-<date>` artifact. It uses
  no secrets and only reads the repository. The README explains how to read the summary.
- The README now shows two more real pictures: the daily job's run summary for
  2026-12-04 on the demo data (`docs/run_summary.png`) and the full-log replay tables
  (`docs/replay_table.png`). `python scripts/screenshot_runs.py` re-takes both.
- The README architecture diagram now shows every module, including the metrics,
  censoring, replay and daily job paths, with one arrow per import between modules, and
  a new "How data moves" part walks from the CSVs and the BPI log to the digest, the API
  and `results/`. `tests/test_architecture.py` fails if the diagram or the module table
  stops matching the code.
- The README shows a CI status badge for the test workflow on `main`, and its Results
  section now gives each group of figures its data set (real BPI 2017, invented demo or
  invented test history), the command that produced it and the date it was run.
  `tests/test_readme_results.py` re-runs the demo and sample commands and fails if a
  quoted table no longer matches.
- `bpi-stages` prints a new line, "Cancelled straight from offer_sent", with the number
  of applications cancelled right after the offer and the most common gap in calendar
  days (31 days, 7,124 of 9,307 on the full log; 139 of 182 on the sample); `--json`
  gives it as `offer_cancellations`.
