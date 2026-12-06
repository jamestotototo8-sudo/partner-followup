# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the version numbers follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). The version in
`pyproject.toml` and `src/partner_followup/__init__.py` is the latest heading with a
number. Each line under [Unreleased] and [1.0.0] names the pull request (or the
issue) that added it.

## [Unreleased]

### Added

- `docs/WORKED_EXAMPLE.md`: the "contacted" stage of the demo data worked out by hand,
  from the nine stays to naive conversion (55.6%) and median (6 days), matured-cohort
  conversion (66.7%) and the Kaplan-Meier table and median (11 days), linked from the
  README and checked against the code by `tests/test_worked_example.py`. (issue #43)

### Changed

- The API's request and response models moved from `api.py` into a new
  `api_models.py`; `api.py` now holds only the routes. Every endpoint, field, example
  and error message on the `/docs` page is unchanged. (issue #42)

### Fixed

- An `audience_size` above 9,223,372,036,854,775,807 (the largest whole number SQLite
  can store) is now one rejected row, or a 422 from `POST /partners`, instead of an
  `OverflowError` that stopped the whole import and the daily job. (#44)
- A partner id in a URL too large for SQLite (such as `/partners/9223372036854775808`)
  now gives 404 "no partner with id ..." instead of a 500 server error. (#44)

## [1.0.0] - 2026-12-06

Everything merged on `main` since 0.1.0: pull requests #21 to #37 (merged on
2026-12-05) and the changelog, README lessons and release work (issues #18 to #20,
merged on 2026-12-06). Release notes: [docs/RELEASE_NOTES.md](docs/RELEASE_NOTES.md).

### Added

- Follow-up waits per stage and a list of holiday dates are read from
  `src/partner_followup/followups.toml`, or from a file passed with
  `--followups-config` to the `followups` and `serve` commands. (#21)
- New `POST /partners` and `POST /partners/{id}/contacts` add partners and log contacts
  without a CSV, with the importer's checks: 422 with a message per field for bad input,
  409 for a domain already on file or a contact already logged, 404 for an unknown
  partner. (#22)
- Follow-up queue items can be marked done (`POST /partners/{id}/followup/done`) or
  snoozed to a date with a note (`POST /partners/{id}/followup/snooze`). A done item
  stays out of the queue until the next contact or stage move; a snoozed item returns on
  its date, or the next business day if that is a weekend or holiday. Every action is
  kept, append-only, and listed by `GET /partners/{id}/followup/history`. Queue items
  back from a snooze show `snoozed_until`. (#23)
- `GET /partners` can be filtered by `tag` (repeat it to require several tags),
  `stage`, `min_fit` and `owner`, and `GET /followups` by `owner` and `min_fit`.
  Filters combine with AND; tags and owners match regardless of case. An unknown stage,
  a blank tag or owner, or a negative `min_fit` is refused with a 422. (#24)
- New `POST /partners/{id}/tags` and `DELETE /partners/{id}/tags/{tag}` add and remove
  tags and return the partner with its updated fit score. (#24)
- New `export` command and `GET /export/partners.csv`, `/export/stages.csv` and
  `/export/contacts.csv` write the data in the importer's CSV format. Cells starting
  with `=`, `+`, `-`, `@`, a tab or a carriage return get a leading single quote so a
  spreadsheet shows them as text; the importer removes that quote again, so export then
  import gives the same records. (#25)
- Partners whose names match apart from case, spaces and punctuation but whose domains
  differ are kept separate and listed as possible duplicates in the import report and
  the `seed` output. (#26)
- New `metrics` command prints naive pipeline metrics: stage-to-stage conversion,
  median and mean calendar days in each stage, and the response rate (share of
  partners written to who replied afterwards), with how many partners are still in
  each stage. `--json` gives the same figures as JSON. They come from SQL views
  (`stage_spells`, `stage_conversion`, `stage_time`, `response_rate`) created in every
  database, so any SQLite tool can read them. (#27)
- The `metrics` command also prints censoring-aware figures: matured-cohort conversion
  (only partners who entered a stage at least `--window` days earlier, default 30,
  counting a move within that many days) and the Kaplan-Meier median time in each
  stage, which counts stays still open as "at least this long" instead of leaving them
  out. Both are worked out as of `--as-of` (default: the last date in the stage
  history) and ignore anything recorded later. `--json` adds them under
  `censoring_aware`, with the survival table behind each median. (#28)
- New `bpi-stages` command maps the BPI 2017 loan-application statuses onto five
  ordered stages (`created`, `accepted`, `offer_sent`, `validating`, then `won` or
  `lost`) and runs the same naive and censoring-aware metrics on them. It reads the
  committed sample by default, or the full log with `--events`; `--as-of`, `--window`
  and `--json` work as in `metrics`. The mapping and its reasons are in docs/DATA.md.
  (#29)
- New `scripts/replay.py` freezes the mapped BPI 2017 log at the end of each month of
  2016, computes naive and censoring-aware conversion and median time in stage from
  what was visible that day, and scores both against what the full log later showed.
  Absolute errors per cutoff go to `results/replay_sample.json` and
  `results/replay_sample.md`, with the number of cutoffs where each estimate was
  closer. `--events`, `--window`, `--cutoffs`, `--out` and `--name` change the input,
  window, dates and output files. (#30)
- The replay has been run on all 31,509 BPI 2017 applications; the results are
  committed in `results/replay_full.json` and `results/replay_full.md`, and the README
  Results section shows the sample and full-log tables side by side, with the commands,
  the run date and what the comparison does and does not show. (#31)
- New `GET /metrics` returns stage conversion and time in stage with the naive and the
  censoring-aware figure side by side for each step and stage, plus the response rate;
  `as_of` and `window` work as on the `metrics` command, and a window below 1 is
  refused with a 422. (#32)
- New `weekly` command and `GET /export/weekly.xlsx` write an Excel workbook (openpyxl,
  now a dependency) with a `Follow-ups` sheet (the queue for the report date, with
  owner) and a `Pipeline metrics` sheet (the side-by-side tables and the response
  rate). Text that starts with `=` is stored as text, not a formula, and on the
  invented demo data each sheet is labelled illustrative only. (#32)
- New `daily` command runs the daily job for a report date: it copies partners.csv,
  stages.csv and contacts.csv, loads them into a fresh database, builds the follow-up
  queue and the pipeline metrics, and checks that every source row is loaded, merged
  into a repeat or rejected, and that each table holds exactly the rows reported
  loaded. Only if every check passes does it publish `runs/<date>/`: `digest.md`,
  `followups.csv`, `conversion.csv`, `time_in_stage.csv`, `reconciliation.csv`,
  `rejected_rows.csv` and `pipeline.xlsx`. A failed check publishes nothing, keeps any
  earlier folder for that date, writes `runs/<date>.failed.md` and exits with status 1.
  Two runs for the same date give byte-identical files. (#33)
- New `--summary PATH` option on the `daily` command appends the digest, or the failure
  report when a check failed, to a markdown file. (#34)
- New scheduled workflow `.github/workflows/daily.yml` (daily at 06:15 UTC and on
  demand) runs the daily job on the invented demo data for 4 December 2026, shows the
  digest as the Actions run summary and uploads `runs/` as the `daily-job-<date>`
  artifact. It uses no secrets and only reads the repository. The README explains how
  to read the summary. (#34)
- The README shows two more real pictures: the daily job's run summary for 2026-12-04
  on the demo data (`docs/run_summary.png`) and the full-log replay tables
  (`docs/replay_table.png`). `python scripts/screenshot_runs.py` re-takes both. (#35)
- The README shows a CI status badge for the test workflow on `main`. (#37)
- `bpi-stages` prints a new line, "Cancelled straight from offer_sent", with the number
  of applications cancelled right after the offer and the most common gap in calendar
  days (31 days, 7,124 of 9,307 on the full log; 139 of 182 on the sample); `--json`
  gives it as `offer_cancellations`. (#37)
- This changelog lists every version and every merged pull request, and
  `tests/test_changelog.py` checks it against `pyproject.toml` and the git history.
  (issue #18)
- The README has two new sections: "What I learned" (why snapshot pipeline metrics
  are biased and how censoring corrects them, append-only history, safe CSV and Excel
  handling, the self-checking daily job, the BPI mapping) and "Next steps" (multi-user
  access, calendar integration, learning fit-score weights once real outcomes exist,
  correcting a stage move without editing history, testing other replay windows).
  `tests/test_readme_lessons.py` re-derives every number in them from the code.
  (issue #19)

- Release notes for 1.0.0 in `docs/RELEASE_NOTES.md`: what the release contains, the
  results it ships with and the commands that reproduce them. (issue #20)

### Changed

- The package version is 1.0.0 in `pyproject.toml` and `src/partner_followup/__init__.py`,
  so the `/docs` page and `/openapi.json` report 1.0.0. The README status line,
  docs/HOW_IT_WORKS.md and docs/ROADMAP.md now describe the released state. (issue #20)
- The `/docs` page shows real field names and worked examples for every endpoint
  instead of `additionalProp1`. (#22)
- `GET /partners/{id}` now includes each contact's `id`, returns `has_partner_program`
  and `warm_intro` as true/false instead of 1/0, and no longer repeats the domain as
  `partner_key`. (#22)
- The invented demo partners now have two owners, `kb` and `jr`, six each. (#24)
- Import and `POST /partners` normalise domains before matching: case, scheme, a
  leading `www.` and any path are removed, so `https://www.Acme.example/` updates
  `acme.example` instead of adding a second partner. (#26)
- The README architecture diagram now shows every module, including the metrics,
  censoring, replay and daily job paths, with one arrow per import between modules,
  and a new "How data moves" part walks from the CSVs and the BPI log to the digest,
  the API and `results/`. `tests/test_architecture.py` fails if the diagram or the
  module table stops matching the code. (#36)
- The README Results section gives each group of figures its data set (real BPI 2017,
  invented demo or invented test history), the command that produced it and the date
  it was run. `tests/test_readme_results.py` re-runs the demo and sample commands and
  fails if a quoted table no longer matches. (#37)

### Fixed

- Holidays from `followups.toml` are skipped like weekends, so 26 November 2026 (US
  Thanksgiving) is no longer counted as a working day. (#21)
- A malformed `--as-of` on the `daily` command is refused with a message instead of a
  traceback. (#34)

## [0.1.0] - 2026-12-05

The foundation, committed straight to `main` before any pull request.

### Added

- SQLite schema with partners, tags, contacts and a stage history that triggers make
  append-only: a past stage move cannot be edited or deleted.
- Fit score read from a rule file (`fit_score.toml`) with one explained line per
  criterion, so the total can be checked by adding the lines.
- Pipeline stages from identified to won, with allowed moves only, no skipped stages,
  and a written reason required to mark a partner lost or parked.
- Follow-up queue with business-day due dates (weekends skipped), days overdue and a
  one-line reason per partner.
- CSV import of partners, stage history and contacts with row-level rejections; importing
  the same file twice changes nothing. Invented demo partners in `data/demo/`.
- FastAPI endpoints (`/partners`, `/followups`, the `/docs` page) and a CLI with
  `seed`, `followups` and `serve`.
- `scripts/fetch_bpi2017.py`, which downloads and parses the real BPI 2017
  loan-application log, with a committed sample extract and data provenance notes in
  docs/DATA.md.
- A test that no code path or dependency can send email.
- GitHub Actions workflow running the tests and the demo follow-up queue on push and
  pull request.
- README, docs/DESIGN.md, docs/HOW_IT_WORKS.md, docs/ROADMAP.md and a screenshot of
  the `/docs` page (`scripts/screenshot_docs.py`).

[Unreleased]: https://github.com/jamestotototo8-sudo/partner-followup/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/jamestotototo8-sudo/partner-followup/compare/b1ef5d1...v1.0.0
[0.1.0]: https://github.com/jamestotototo8-sudo/partner-followup/tree/b1ef5d1
