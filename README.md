# partner-followup

[![CI](https://github.com/jamestotototo8-sudo/partner-followup/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/jamestotototo8-sudo/partner-followup/actions/workflows/ci.yml?query=branch%3Amain)

The badge shows the latest run of the test workflow (`.github/workflows/ci.yml`) on `main`.

A small CRM for partnership outreach, run as an API. It keeps partner records with
tags, scores how well each partner fits using a written points rule, tracks each
partner through the outreach pipeline, and lists who needs a follow-up today and why.
It never sends email: the follow-up queue is a to-do list for a person.

Status: version 1.0.0, released 2026-12-06 (release notes in
[docs/RELEASE_NOTES.md](docs/RELEASE_NOTES.md)). The naive pipeline metrics and their censoring-aware
versions (matured cohorts and Kaplan-Meier) are built, and the real BPI 2017 log is
mapped onto pipeline stages so the same metric code runs on it. The replay benchmark
that scores both versions against later outcomes has been run on the committed
651-application sample and on all 31,509 applications (results below). Both versions
are served side by side by `GET /metrics` and written to a weekly Excel workbook, and a
daily job loads the CSVs into a fresh database, reconciles row counts and publishes a
digest only when they add up. A scheduled GitHub Actions workflow runs that job on the
demo data every day and shows the digest as the run summary. Every item in
[docs/ROADMAP.md](docs/ROADMAP.md) is done; what could come next is under Next steps
below, and [CHANGELOG.md](CHANGELOG.md) lists what each pull request added.

![The /docs page after running GET /followups for 4 December 2026 on the invented demo data](docs/followups_docs.png)

*Real capture of the running API (`python scripts/screenshot_docs.py`). The partners in it are invented.*

## Problem

A partnerships or startup operations associate usually tracks prospective partners in
a shared spreadsheet. Three things go wrong:

1. Follow-ups get missed, because nothing says "this one is due today".
2. Nobody can explain why one partner ranks above another, because the ranking lives
   in someone's head.
3. The pipeline numbers mislead. A conversion rate or average time in stage taken from
   today's snapshot ignores partners that are still open, so it is biased in a known
   direction.

## Approach

- **Fit score with a written rule.** The points live in
  [`fit_score.toml`](src/partner_followup/fit_score.toml). Every score comes with one
  line per criterion (category, audience size, warm intro, partner programme, region,
  tags), so the total can be checked by adding the lines. Best possible score: 100.
- **Pipeline with rules.** Stages run identified, researched, contacted, responded,
  meeting, proposal, won. A partner can be marked lost or parked from any open stage,
  but only with a written reason. Skipping stages is refused. The history is
  append-only: the database itself refuses to edit or delete a past stage move.
- **Follow-up queue.** Each open stage has a waiting time in business days (for example
  5 days after outreach with no reply). The waits and a list of holiday dates live in
  [`followups.toml`](src/partner_followup/followups.toml), next to the fit score rule;
  business days are Monday to Friday minus those holidays. The queue lists every partner whose wait has
  passed, the date it fell due, how many business days overdue it is, its fit score
  breakdown and a one-line reason.
- **Done and snooze, with history.** A queue item can be marked done, or snoozed to a
  date with a note saying why. A done item stays out of the queue until the next
  contact or stage move is recorded. A snoozed item comes back on its date, or on the
  next business day if that date is a weekend or holiday, and is due from that day.
  Every action is kept in a `followup_tasks` table that, like the stage history, the
  database refuses to edit or delete.
- **Segments.** `GET /partners` takes `tag`, `stage`, `min_fit` and `owner`, and
  `GET /followups` takes `owner` and `min_fit`, so an associate can work one segment at
  a time (for example "my fintech partners scoring 60 or more"). Every filter given must
  hold (AND); repeating `tag` asks for partners carrying all the listed tags. Tags and
  owners match regardless of case. Tags can be added and removed through the API, and
  the response shows the new fit score, since some tags carry points.
- **CSV import.** Partners, stage history and contact log load from CSV files (the
  format a Google Sheet exports). Bad rows are skipped with the row number and reason;
  importing the same file twice changes nothing.
- **Duplicate checks on import.** Domains are normalised before matching (lower case,
  scheme, leading `www.` and any path removed), so `https://www.Acme.example/` updates
  the `acme.example` record instead of adding a second one. Two partners whose names
  match once case, spaces and punctuation are ignored (`Lumen Coworking`,
  `Lumen Co-working`) but whose domains differ are both kept and listed in the import
  report as possible duplicates, for a person to merge or leave.
- **CSV export, safe to open in a spreadsheet.** The `export` command and
  `GET /export/{partners,stages,contacts}.csv` write the same three files in the
  importer's format. Any cell starting with `=`, `+`, `-` or `@` (or a tab or carriage
  return) gets a single quote in front, so a summary like
  `=HYPERLINK("http://bad.example","open")` shows as text instead of running as a
  formula. The importer removes exactly that quote, so a sheet can go out and come back
  without changing a record.
- **Typed API.** Every endpoint declares its response fields, so the `/docs` page shows
  real field names and a worked example taken from the demo data. Partners can be added
  (`POST /partners`) and contacts logged (`POST /partners/{id}/contacts`) without a CSV;
  both run the same checks as the importer and refuse bad input with a 422 that names
  the field and the problem, a domain already on file with a 409, and a contact for an
  unknown partner with a 404.
- **Naive pipeline metrics as SQL views.** Four views, created in every database:
  `stage_spells` (each stage stay with its exit date, taken from the partner's next
  stage event with the `LEAD` window function), `stage_conversion` (of partners who
  ever entered a stage, the share who ever entered the next one), `stage_time`
  (median and mean calendar days in each stage, the median found with `ROW_NUMBER`
  and `COUNT` windows) and `response_rate` (of partners written to, the share with an
  inbound contact on or after the first outbound one). They are computed the naive
  snapshot way on purpose: a partner still in a stage counts as not converted, and an
  unfinished stay is left out of time in stage. These are the numbers people quote,
  and the baseline the censoring-aware versions will be compared with.
  `python -m partner_followup metrics` prints them.
- **Censoring-aware metrics in plain Python.** A partner still in a stage is
  *censored*: we know it has been there at least so long, not how the stay ends.
  `censoring.py` gives two corrections, worked out as of a date (`--as-of`, default
  the last date in the stage history), ignoring anything recorded after it.
  *Matured-cohort conversion*: only partners who first entered a stage at least
  `--window` days earlier (default 30) are counted, and conversion means reaching the
  next stage within that many days, so every partner counted had the same time to
  convert. *Kaplan-Meier time in stage*: every stay counts; an open one adds to the
  number at risk until the day it was last seen, then drops out without counting as
  an exit. The median is the first day the share still in the stage falls to one half
  or below (the midpoint to the next exit if it lands exactly on one half, so with
  nothing open it equals the ordinary median). Survival is kept as exact fractions,
  and the table behind each median is in the `--json` output.
- **Both versions side by side, and a weekly Excel workbook.** `GET /metrics` returns
  each conversion step and each stage's time with the naive figure and the
  censoring-aware one next to each other, as of a date (`as_of`, default the last date
  in the stage history) and a matured window (`window`, default 30 days). Managers read
  spreadsheets, so the `weekly` command and `GET /export/weekly.xlsx` write the same
  numbers into an Excel file built with openpyxl: a `Follow-ups` sheet (the queue for
  the report date, with owner, due date, business days overdue, last contact and the
  reason, dates stored as real dates) and a `Pipeline metrics` sheet (the side-by-side
  tables and the response rate, conversion stored as fractions shown as percentages).
  Text cells are always stored as text, so a partner name starting with `=` cannot run
  as a formula. When every partner's domain ends in `.example`, as in the invented demo
  data, the second row of each sheet says the figures are illustrative only.
- **A daily job that checks its own row counts.** `python -m partner_followup daily
  --as-of 2026-12-04` runs five steps in order. *Extract*: copy partners.csv, stages.csv
  and contacts.csv, count their rows with a plain CSV reader (not the importer) and take a
  SHA-256 fingerprint of each. *Load*: import the copies into a fresh, empty database with
  the usual row checks. *Transform*: build the follow-up queue and the side-by-side
  metrics. *Check*: for each file, source rows must equal loaded + merged (a repeat of a
  row already loaded) + rejected, and the table must hold exactly the rows reported
  loaded. *Publish*: only if every check passed, write `runs/<date>/` with `digest.md`,
  `followups.csv`, `conversion.csv`, `time_in_stage.csv`, `reconciliation.csv`,
  `rejected_rows.csv` and `pipeline.xlsx`, built in a temporary folder and renamed into
  place. A failed check publishes nothing, leaves any earlier folder for that date as it
  was, writes `runs/<date>.failed.md` and exits with status 1. Nothing in the output
  depends on the clock: the workbook's zip timestamps and "modified" date are set to the
  report date, so two runs for the same date give byte-identical files.
- **A scheduled run with its digest on the run page.** `.github/workflows/daily.yml` runs
  the daily job on the invented demo data every day at 06:15 UTC, and on demand from the
  Actions tab. It uses the fixed report date 4 December 2026, so each run reads the same
  files for the same day and should publish the same digest; a change in the summary
  means the code or the demo data changed. `--summary "$GITHUB_STEP_SUMMARY"` appends
  the digest (or, if a check failed, the failure report) to the run summary, and the whole
  `runs/` folder is uploaded as an artifact. It uses no secrets, only reads the
  repository and sends nothing. See [Reading the scheduled run](#reading-the-scheduled-run).
- **Real data for the metric test.** No public dataset holds real partnership
  pipelines, so the metric code is checked on the BPI Challenge 2017 loan
  application log: real, anonymised, timestamped stage histories. That log is loan
  applications, not partnerships. Its ten application statuses are mapped onto five
  ordered stages, `created -> accepted -> offer_sent -> validating -> won`, with
  `A_Denied` and `A_Cancelled` as lost and every other case open; the
  `Incomplete`/`Validating` back-and-forth counts as one stay, so cases only move
  forward. The table and the reason for each line are in
  [docs/DATA.md](docs/DATA.md). The metric views and `censoring.py` take the stage
  line as a parameter, so the mapped log goes through the same code as the partners
  (`python -m partner_followup bpi-stages`).
- **Replay benchmark.** `scripts/replay.py` pretends it is the last day of each month
  of 2016. It hides every event after that day, maps what is left onto stages from
  scratch, and computes naive and censoring-aware conversion and median time in stage
  with the same code as above. Each estimate is then scored against the full log for
  the same applications: for conversion, the share of those that had entered the first
  stage by the cutoff that ever entered the next one; for time in stage, the median
  final length of the stays that had begun by the cutoff. The absolute errors (in
  percentage points and days) go to `results/replay_sample.json` and
  `results/replay_sample.md` (sample) or `results/replay_full.json` and `.md` (full
  log), with how many cutoffs each estimate was closer at. A test
  rewrites every event after a cutoff into a status with no stage, which would stop the
  mapping with an error if it were read, and checks the estimates do not change.

## Architecture

Two inputs feed the project. The partner CSVs (invented demo data, or a team's own
exported sheet) are the CRM; the BPI 2017 log (real loan applications) is only used to
test the metric code. Every box named after a file in `src/partner_followup/` is that
module, and every arrow between two modules is an import: it points from the module
that is used to the module that uses it. The only other arrows between modules touch
`db`, because data passes through the SQLite database rather than through an import.
`tests/test_architecture.py` checks both rules against the code, so the picture cannot
quietly drift away from it.

```mermaid
flowchart TB
    subgraph inputs["Inputs"]
        CSV["partners.csv, stages.csv, contacts.csv<br/>(invented demo data or an exported sheet)"]
        CONF["fit_score.toml, followups.toml<br/>(points rule, waits, holidays)"]
        LOG["BPI 2017 event log<br/>(real loan applications, 4TU)"]
    end

    subgraph crm["CRM core"]
        pipeline["pipeline<br/>stages, allowed moves"]
        importer["importer<br/>row checks, rejections"]
        db[("db<br/>SQLite, append-only<br/>stage_events and followup_tasks")]
        fit_score["fit_score<br/>points with reasons"]
        followups["followups<br/>business-day due dates"]
        tasks["tasks<br/>done and snooze"]
        segments["segments<br/>tag, stage, fit, owner"]
        export["export<br/>import-format CSV,<br/>formula cells quoted"]
    end

    subgraph metrics_layer["Pipeline metrics"]
        metrics["metrics<br/>naive SQL views"]
        censoring["censoring<br/>matured cohorts, Kaplan-Meier"]
        compare["compare<br/>naive and adjusted side by side"]
        workbook["workbook<br/>Excel with openpyxl"]
    end

    subgraph replay_layer["Replay on the real log"]
        FETCH["scripts/fetch_bpi2017.py<br/>download, checksum, parse"]
        EXTRACT["data/extract/ sample (committed)<br/>data/raw/ full log (not committed)"]
        bpi["bpi<br/>parse, load, freeze at a cutoff"]
        bpi_stages["bpi_stages<br/>statuses to stages"]
        replay["replay<br/>estimate at cutoffs, score"]
        RSCRIPT["scripts/replay.py"]
    end

    subgraph entry["Entry points and outputs"]
        daily_job["daily_job<br/>extract, load, transform,<br/>check, publish"]
        api["api<br/>FastAPI routes, /docs page"]
        api_models["api_models<br/>request and response models"]
        cli["cli<br/>seed, export, followups, metrics,<br/>weekly, daily, bpi-stages, serve"]
        main["__main__<br/>python -m partner_followup"]
        RUNS["runs/date/<br/>digest.md, CSVs, pipeline.xlsx"]
        GHA["daily.yml (GitHub Actions)<br/>run summary and artifact"]
        HTTP["/docs page, JSON,<br/>CSV and xlsx downloads"]
        RES["results/<br/>replay_sample, replay_full"]
    end

    CSV -->|rows| importer
    importer -->|checked rows| db
    tasks -->|done and snooze log| db
    CONF --> fit_score
    CONF --> followups
    export -->|edit in a sheet, import again| CSV

    pipeline --> importer & followups & segments & api
    fit_score --> followups & api
    followups --> tasks & workbook & daily_job & api & cli
    importer --> export & daily_job & api & api_models & cli
    export --> daily_job & api & cli
    db --> daily_job & api & cli
    tasks --> api
    segments --> api

    metrics -->|views created on connect| db
    metrics --> censoring & compare & bpi_stages & replay & cli
    censoring --> compare & workbook & daily_job & replay & api & cli
    compare --> workbook & daily_job & api
    workbook --> daily_job & api & cli

    LOG --> FETCH
    bpi -->|parser| FETCH
    FETCH --> EXTRACT
    EXTRACT --> RSCRIPT
    EXTRACT -->|bpi-stages command| cli
    bpi --> bpi_stages & replay & cli
    bpi_stages --> replay & cli
    replay --> RSCRIPT
    RSCRIPT --> RES

    CSV -->|copy, count, fingerprint| daily_job
    daily_job -->|only if row counts reconcile| RUNS
    RUNS --> GHA
    daily_job --> cli
    api_models --> api
    api --> HTTP
    api -->|serve| cli
    cli --> main
```

### How data moves

**From the CSVs to the digest.** `daily_job` copies `partners.csv`, `stages.csv` and
`contacts.csv`, counts their rows with a plain CSV reader and fingerprints each file
(extract). It hands the copies to `importer`, which checks every row (moves against the
rules in `pipeline`) and writes the good ones into a fresh SQLite database made by `db`
(load). `followups` builds the queue for the report date from the waits in
`followups.toml` and the scores from `fit_score`; `compare` puts the naive figures from
the `metrics` SQL views next to the matured-cohort and Kaplan-Meier figures from
`censoring`; `workbook` writes both into an Excel file (transform). The job then checks
that source rows equal loaded plus merged plus rejected for every file (check) and only
then writes `runs/<date>/` with `digest.md`, the CSVs and the workbook (publish). The
scheduled `daily.yml` workflow runs this through `cli` and shows the digest as its run
summary.

**From the CSVs to the API.** `cli seed` loads the same CSVs through `importer` into a
database, and `cli serve` starts `api` on it. Each request reads that database: the
follow-up queue from `followups` (narrowed by `segments`), queue actions through
`tasks`, `GET /metrics` from `compare`, and downloads from `export` and `workbook`.
Partners and contacts added through the API are checked by the models in `api_models`,
which call the same functions as `importer`, and stage moves go through `pipeline`, so
the API cannot store anything a CSV import would reject.

**From the BPI log to the replay results.** `scripts/fetch_bpi2017.py` downloads the
log, checks its checksum and uses the parser in `bpi` to write the committed
651-application sample in `data/extract/` and the full extract in `data/raw/`. `replay`
freezes the events at each cutoff with `bpi`, maps them onto stages with `bpi_stages`
into a database that has the same `metrics` views, runs the naive and `censoring`
estimates on it, and scores them against the full log. `scripts/replay.py` writes the
scores to `results/`.

| Module | One job |
|---|---|
| `__init__.py` | Marks `partner_followup` as a package and holds its version number, which the API reports. |
| `__main__.py` | Lets `python -m partner_followup` run the command line in `cli.py`. |
| `db.py` | Creates the SQLite schema, with triggers that make the stage history and the follow-up task log append-only. |
| `fit_score.py` | Reads the points rule in `fit_score.toml` and scores a partner with one line of reasoning per point. |
| `pipeline.py` | Defines the stages and the allowed moves between them, requires a reason for lost or parked, and keeps the history. |
| `followups.py` | Reads the waits and holidays in `followups.toml` and builds the follow-up queue with business-day due dates and a reason per item. |
| `tasks.py` | Marks a queue item done or snoozes it to a later date, refusing actions the rules forbid and keeping every action. |
| `segments.py` | Holds the filter rule (tag, stage, minimum fit score and owner), all of which must hold for a partner to be kept. |
| `importer.py` | Checks CSV rows field by field (the same checks the API uses), rejects bad rows with a reason and makes re-imports safe. |
| `export.py` | Writes the data back out in the importer's CSV format, quoting cells a spreadsheet would run as formulas. |
| `metrics.py` | Defines the naive stage conversion, time in stage and response rate as SQL views, with a text report of them. |
| `censoring.py` | Computes matured-cohort conversion and Kaplan-Meier time in stage as of a date, in plain Python. |
| `compare.py` | Joins the naive and censoring-aware figures into one row per step and per stage, for `GET /metrics`, the workbook and the digest. |
| `workbook.py` | Builds the Excel workbook with openpyxl, with a follow-up queue sheet and a pipeline metrics sheet. |
| `daily_job.py` | Runs the daily extract, load, transform, check and publish steps and publishes the digest only if every row count reconciles. |
| `bpi.py` | Parses the BPI 2017 log, loads the extract and freezes it at a cutoff date. |
| `bpi_stages.py` | Maps BPI application statuses onto ordered stages ending won, lost or open and loads them for the metric code. |
| `replay.py` | Freezes the log at each cutoff, computes naive and censoring-aware estimates from what is left and scores them against the full log. |
| `api_models.py` | Defines the API's request and response models with their worked examples, checking new partners and contacts with the importer's own functions. |
| `api.py` | Serves the HTTP endpoints on those models, with the OpenAPI `/docs` page as the interface. |
| `cli.py` | Provides the `seed`, `export`, `followups`, `metrics`, `weekly`, `daily`, `bpi-stages` and `serve` commands. |

## Results

Every figure in this section was produced by running the command listed with it, in
this repository, on the date given. The figures come from three data sets, and each
block says which one it uses:

- **Real BPI 2017**: the public BPI Challenge 2017 log of loan applications (real,
  anonymised; not partnership data). The 651-application sample is committed in
  `data/extract/`; the full 31,509-application log is downloaded by
  `python scripts/fetch_bpi2017.py`.
- **Invented demo**: the twelve hand-written demo partners in `data/demo/`. Fictional;
  every figure from them is illustrative only and says nothing about real outreach.
- **Invented test history**: the ten-partner history written into
  `tests/test_metrics.py`, whose figures are worked out by hand in the test comments.

Where a block names a test file, that test checks the figure against the code, so
`python -m pytest -q` fails if the figure stops being true.

| Block | Data set | Command | Run on |
|---|---|---|---|
| Real data reconciliation | Real BPI 2017 | `python scripts/fetch_bpi2017.py` | 2026-12-05 |
| Follow-up queue | Invented demo | `python -m partner_followup followups --db demo.db --as-of 2026-12-04` | 2026-12-05 |
| Segments | Invented demo | `python -m pytest tests/test_api_filters.py` | 2026-12-05 |
| CSV round trip | Invented demo | `python -m partner_followup export --db demo.db --folder sheet` | 2026-12-05 |
| Naive pipeline metrics | Invented demo | `python -m partner_followup metrics --db demo.db` | 2026-12-05 |
| Censoring-aware metrics | Invented demo | `python -m partner_followup metrics --db demo.db --as-of 2026-12-04` | 2026-12-05 |
| Weekly workbook | Invented demo | `python -m partner_followup weekly --db demo.db --as-of 2026-12-04` | 2026-12-05 |
| Daily job | Invented demo | `python -m partner_followup daily --as-of 2026-12-04 --out runs1` | 2026-12-05 |
| Ten-partner test history | Invented test history | `python -m pytest tests/test_metrics.py tests/test_censoring.py` | 2026-12-05 |
| BPI 2017 statuses mapped onto stages | Real BPI 2017 | `python -m partner_followup bpi-stages` | 2026-12-05 |
| Replay: naive against censoring-aware, sample and full log | Real BPI 2017 | `python scripts/replay.py` | 2026-12-05 |

The demo blocks start from `python -m partner_followup seed --db demo.db`. The table
gives the main command; each block below gives the full sequence.
`tests/test_readme_results.py` checks that this table and the blocks below agree, and
re-runs the demo and sample commands to check the tables quoted from them.

### Real data reconciliation

Data set: real BPI 2017. Command: `python scripts/fetch_bpi2017.py`, which downloads the
log, extracts the application events and saves the counts in
[`data/extract/bpi2017_manifest.json`](data/extract/bpi2017_manifest.json). Run on:
2026-12-05.

| | Count |
|---|---|
| Applications (cases) in the BPI 2017 log | 31,509 |
| Application-status events parsed | 239,595 |
| Cases in the committed sample (case number divisible by 50) | 651 |
| Events in the committed sample | 4,990 |

The 239,595 parsed events equal the sum of the ten `A_` activity counts in the log's
own header, so the parser lost no application event.

### Follow-up queue

Data set: invented demo, illustrative only. Command:
`python -m partner_followup seed --db demo.db` then
`python -m partner_followup followups --db demo.db --as-of 2026-12-04`. Run on: 2026-12-05.

12 partners loaded with 0 rejected rows; 8 partners due or overdue on 2026-12-04.
The most overdue is Kestrel Launch Lab: last outreach Wednesday 11 November, due five
business days later on 18 November, 11 business days overdue (Thanksgiving, 26 November,
is not counted).

### Segments

Data set: invented demo, illustrative only. Command:
`python -m pytest tests/test_api_filters.py`, which seeds the demo data and calls
`GET /partners` and `GET /followups?as_of=2026-12-04` with filters, checking counts worked
by hand; the same calls can be made from the `/docs` page after
`python -m partner_followup serve --db demo.db`. Run on: 2026-12-05.

5 of the 12 partners are tagged fintech, 2 carry both
fintech and founders, and 2 are in `contacted`, owned by `jr` and score 50 or more
(Quarry Street Accelerator 72, Summit Student Ventures 52). Of the 8 queue items on
4 December, 3 belong to `kb` and 5 to `jr`; 2 of `jr`'s score 50 or more.

### CSV round trip

Data set: invented demo, illustrative only. Command:
`python -m partner_followup export --db demo.db --folder sheet`, then
`python -m partner_followup seed --db again.db --folder sheet`, then
`python -m partner_followup export --db again.db --folder sheet2` and
`diff -r sheet sheet2`, which printed nothing; checked in `tests/test_export.py`. Run on:
2026-12-05.

12 partners, 46 stage moves and 25 contacts exported, re-imported
with 0 rejected rows, and the second export is byte-for-byte the first. The exported
stage and contact files are identical to the hand-written demo files; the partner file
differs only in tag order, which the export sorts.

### Naive pipeline metrics

Data set: invented demo, illustrative only. Command:
`python -m partner_followup metrics --db demo.db` (the first two tables and the last line
it prints); the response rate and the contacted step are checked by hand in
`tests/test_metrics.py`. Run on: 2026-12-05.

| Step | Entered | Moved on | Still in stage | Conversion |
|---|---|---|---|---|
| identified -> researched | 12 | 11 | 1 | 91.7% |
| researched -> contacted | 11 | 9 | 1 | 81.8% |
| contacted -> responded | 9 | 5 | 3 | 55.6% |
| responded -> meeting | 5 | 3 | 1 | 60.0% |
| meeting -> proposal | 3 | 2 | 1 | 66.7% |
| proposal -> won | 2 | 1 | 1 | 50.0% |

Median calendar days in stage over finished stays: identified 4, researched 4,
contacted 6, responded 14.5, meeting 13, proposal 17. Response rate: 6 of the 9
partners written to replied (66.7%). The response rate is higher than the 5 who
reached `responded` because Summit Student Ventures replied on 1 December and its
stage was never moved. The 3 partners still in `contacted` count against
conversion even though two of them were first emailed less than two weeks
before the last date in the data; that is the bias the censoring-aware versions
correct.

### Censoring-aware metrics

Data set: invented demo, illustrative only. Command:
`python -m partner_followup metrics --db demo.db --as-of 2026-12-04` (30-day window, the
default); the contacted rows are worked by hand in `tests/test_censoring.py`. Run on:
2026-12-05.

| Step | Entered | Matured (entered by 4 Nov) | Moved on within 30 days | Matured conversion | Naive |
|---|---|---|---|---|---|
| identified -> researched | 12 | 10 | 9 | 90.0% | 91.7% |
| researched -> contacted | 11 | 9 | 7 | 77.8% | 81.8% |
| contacted -> responded | 9 | 6 | 4 | 66.7% | 55.6% |
| responded -> meeting | 5 | 3 | 3 | 100.0% | 60.0% |
| meeting -> proposal | 3 | 2 | 2 | 100.0% | 66.7% |
| proposal -> won | 2 | 1 | 1 | 100.0% | 50.0% |

| Stage | Stays | Finished | Still open (censored) | Kaplan-Meier median days | Naive median days |
|---|---|---|---|---|---|
| identified | 12 | 11 | 1 | 4.5 | 4 |
| researched | 11 | 10 | 1 | 5 | 4 |
| contacted | 9 | 6 | 3 | 11 | 6 |
| responded | 5 | 4 | 1 | 14.5 | 14.5 |
| meeting | 3 | 2 | 1 | 13 | 13 |
| proposal | 2 | 1 | 1 | 17 | 17 |
| parked | 1 | 0 | 1 | not reached | - |

The clearest gap is time in contacted: the naive median of 6 days uses only the six
finished stays, while three partners have been waiting 9, 15 and 30 days; counting
them as "at least that long" puts the median at 11 days. The later steps rest on one
to three matured partners, so their 100% says little. On 12 partners none of this is
evidence about which estimate is better; that is what the BPI replay below is for.

[docs/WORKED_EXAMPLE.md](docs/WORKED_EXAMPLE.md) works out the contacted rows of both
tables by hand: the nine stays with their dates, the naive numbers, the six-partner
matured cohort and the Kaplan-Meier table day by day, so a reader can check 55.6%,
66.7%, 6 days and 11 days with a pen.

### Weekly workbook

Data set: invented demo, illustrative only. Command:
`python -m partner_followup weekly --db demo.db --as-of 2026-12-04`; checked cell by cell
in `tests/test_workbook.py`. Run on: 2026-12-05.

The command printed
`weekly-2026-12-04.xlsx: sheets Follow-ups, Pipeline metrics; 8 follow-ups due on
2026-12-04`. The
`Follow-ups` sheet has the 8 queue items above, first Kestrel Launch Lab (owner `kb`,
due 18 November, 11 business days overdue, last contact 11 November, 23 days earlier)
and last Cedar and Pine Workspace (owner `jr`, due 2 December, 2 overdue, no contact
yet). The `Pipeline metrics` sheet holds the two tables above in one: for contacted to
responded, entered 9, moved on 5, still in stage 3, naive 55.6%, matured 6, moved on
within 30 days 4, censoring-aware 66.7%; for time in contacted, naive median 6 and mean
9.5 over 6 finished stays, Kaplan-Meier median 11 over all 9 stays, 3 of them censored.
`GET /metrics?as_of=2026-12-04` returns the same figures as JSON (`tests/test_api_metrics.py`).

### Daily job

Data set: invented demo, illustrative only. Command:
`python -m partner_followup daily --as-of 2026-12-04 --out runs1`, then again with
`--out runs2`, then `diff -r runs1/2026-12-04 runs2/2026-12-04`, which printed nothing;
checked in `tests/test_daily_job.py`. Run on: 2026-12-05.

| File | Source rows | Loaded | Merged | Rejected | Rows in table | Result |
|---|---|---|---|---|---|---|
| partners.csv | 12 | 12 | 0 | 0 | 12 (partners) | ok |
| stages.csv | 46 | 46 | 0 | 0 | 46 (stage_events) | ok |
| contacts.csv | 25 | 25 | 0 | 0 | 25 (contacts) | ok |

Both runs published the same seven files, byte for byte, with the 8 follow-ups and the
metrics above. With the `channel` column deleted from a copy of contacts.csv, the same
command printed `contacts.csv: 25 source rows = 0 loaded + 0 merged + 0 rejected; 0 in
contacts: fail`, wrote `runs1/2026-12-04.failed.md`, exited with status 1 and left the
earlier `runs1/2026-12-04/` folder unchanged. `tests/test_daily_job.py` checks these
cases, a file with one repeated and one rejected partner (14 source rows = 12 + 1 + 1),
and an importer that silently drops the last contact (25 source rows, 24 accounted for,
nothing published).

### Ten-partner test history

Data set: invented test history, written into `tests/test_metrics.py`. Command:
`python -m pytest tests/test_metrics.py tests/test_censoring.py`, which builds the history
and checks each figure below against values worked out by hand in the test comments. Run
on: 2026-12-05.

Frozen on its last date (17 April), the Kaplan-Meier
medians are identified 6, researched 6.5, contacted 8, responded 8.5, meeting 11.5,
proposal 15 and parked 24 days, against naive 6, 6, 7, 8, 9, 15 and 24; matured
conversion from contacted to responded with a 14-day window is 5 of 7, against the
naive 6 of 8.

Naively, conversion from contacted to responded is 6 of 8 (75%), the median time in
contacted is 7 days (in proposal 15, the mean of the two middle stays 14 and 16), and the
response rate is 7 of 8.

### BPI 2017 statuses mapped onto stages

Data set: real BPI 2017, loan applications, not partnerships. Command:
`python -m partner_followup bpi-stages` for the committed sample (checked in
`tests/test_bpi_stages.py`), and `python scripts/fetch_bpi2017.py` then
`python -m partner_followup bpi-stages --events data/raw/bpi2017_application_events.csv`
for the full log. Run on: 2026-12-05.

| | Sample | Full log |
|---|---|---|
| Applications | 651 | 31,509 |
| Won (`A_Pending`) | 368 | 17,228 |
| Lost (`A_Denied` or `A_Cancelled`) | 281 | 14,183 |
| Open when the log ends | 2 | 98 |

Every case starts in `created`, only moves forward and ends won, lost or open; one
event in the full log (a second `A_Denied` on an already denied case) falls after an
outcome and is ignored. On the full log the naive conversion from `offer_sent` to
`validating` is 69.7% (21,870 of 31,362) and from `validating` to `won` 78.8%; the
median time in `offer_sent` is 10 calendar days both naively and by Kaplan-Meier as of
1 February 2017, because only 53 of 31,362 offer stays are still open at the end of the
log. 7,124 of the 9,307 applications cancelled straight from `offer_sent` were cancelled
exactly 31 calendar days after the offer (the `Cancelled straight from offer_sent` line of
the full-log output), which looks like an automatic timeout. On the sample it is 139 of 182. These describe
the mapped log; the replay below compares the two estimates.

### Replay: naive against censoring-aware, sample and full log

Data set: real BPI 2017, loan applications, not partnerships. Command:
`python scripts/replay.py` for the sample, and the full-log command below. Run on:
2026-12-05; re-running both left `results/` unchanged (`git diff --exit-code results/`,
which CI also runs for the sample).

Each run freezes the log at the end of every month of
2016, computes both estimates from what was visible, and scores them against what the
whole log later showed for the same applications (30-day matured window; the method
is checked on a six-application log worked by hand in `tests/test_replay.py`). At each
cutoff the errors are averaged over the steps (or stages) where both estimates exist,
and the smaller average is closer.

- Sample: `python scripts/replay.py`, run on 2026-12-05, full tables in
  [results/replay_sample.md](results/replay_sample.md).
- Full log: `python scripts/fetch_bpi2017.py` then `python scripts/replay.py --events
  data/raw/bpi2017_application_events.csv --name replay_full`, run on 2026-12-05 (about
  15 seconds), full tables in [results/replay_full.md](results/replay_full.md).
  `tests/test_replay_full.py` checks that this README quotes those files exactly.

| Log | Metric | Cutoffs | Adjusted closer | Naive closer | Tie | Not compared |
|---|---|---|---|---|---|---|
| Sample, 651 applications | Conversion: matured cohort against naive | 12 | 11 | 0 | 0 | 1 |
| Sample, 651 applications | Median time in stage: Kaplan-Meier against naive | 12 | 7 | 2 | 3 | 0 |
| Full log, 31,509 applications | Conversion: matured cohort against naive | 12 | 12 | 0 | 0 | 0 |
| Full log, 31,509 applications | Median time in stage: Kaplan-Meier against naive | 12 | 9 | 0 | 3 | 0 |

Mean absolute error per cutoff on the full log (conversion in percentage points, time
in stage in days):

| Cutoff | Visible cases | Conversion naive (pp) | Conversion matured (pp) | Closer | Time naive (days) | Time Kaplan-Meier (days) | Closer |
|---|---|---|---|---|---|---|---|
| 2016-01-31 | 2194 | 6.75 | 0.00 | adjusted | 1.00 | 0.25 | adjusted |
| 2016-02-29 | 4606 | 6.00 | 0.84 | adjusted | 0.50 | 0.25 | adjusted |
| 2016-03-31 | 7060 | 3.43 | 0.50 | adjusted | 0.25 | 0.00 | adjusted |
| 2016-04-30 | 9237 | 2.44 | 0.53 | adjusted | 0.25 | 0.00 | adjusted |
| 2016-05-31 | 11305 | 1.91 | 0.65 | adjusted | 0.25 | 0.00 | adjusted |
| 2016-06-30 | 14306 | 2.54 | 0.81 | adjusted | 0.25 | 0.00 | adjusted |
| 2016-07-31 | 17345 | 1.98 | 0.60 | adjusted | 0.25 | 0.00 | adjusted |
| 2016-08-31 | 20430 | 1.71 | 0.66 | adjusted | 0.25 | 0.00 | adjusted |
| 2016-09-30 | 23472 | 1.40 | 0.56 | adjusted | 0.25 | 0.00 | adjusted |
| 2016-10-31 | 26467 | 1.18 | 0.69 | adjusted | 0.00 | 0.00 | tie |
| 2016-11-30 | 29143 | 0.92 | 0.65 | adjusted | 0.00 | 0.00 | tie |
| 2016-12-31 | 31509 | 0.67 | 0.60 | adjusted | 0.00 | 0.00 | tie |

![The first two tables of results/replay_full.md: cutoffs where each estimate is closer, and mean absolute error per cutoff](docs/replay_table.png)

*The same full-log tables as a picture: BPI 2017 loan applications, all 31,509 of them,
frozen at each month end of 2016; read from the committed `results/replay_full.md` and
rendered locally by `python scripts/screenshot_runs.py`. Not partnership data.*

On the sample, on 31 January no application had been in a stage for 30 days, so there
is no matured figure. The naive conversion error falls from 7.05 points on 29 February
to 0.98 on 31 December and the matured error from 2.66 to 0.96. Step by step the sample
is mixed: matured conversion was closer for `offer_sent -> validating` at all 11
compared cutoffs, but for `validating -> won` only at 6, with naive closer at 5. Time in
stage differs little, because the later medians are 0 to 14 days; the largest gap is at
the first cutoff, where the naive median in `validating` was 2 days, Kaplan-Meier 8 and
the later median 7.

On the full log the same pattern holds with less noise. The naive conversion error
shrinks from 6.00 points on 29 February to 0.67 on 31 December, because as the year goes
on a larger share of the visible applications have finished; the matured error stays
between 0.50 and 0.84 points from February on. The biggest single gap is `offer_sent ->
validating` on 31 January: naive 45.2%, later 69.7%, a 24.5-point miss, because many
offers sent in January had not come back by the 31st. Matured conversion was
closer on that step and on `accepted -> offer_sent` at all 11 compared cutoffs, but on
`validating -> won` naive was closer at 3 of 11 (31 October, 30 November and 31
December): on 31 December naive was 78.3% (16,666 of 21,298), matured 77.7% and later
79.0%. For time in stage, Kaplan-Meier was closer at 9 cutoffs, almost entirely
because of `offer_sent`, where the naive median was 7 to 9 days and both Kaplan-Meier and the later
median were 10 or 11 days, until October, when the naive median also reached 10 and the
cutoffs tie.

What this shows: on this loan log, at month ends of 2016, the censoring-aware estimates,
averaged over the steps at each cutoff, were as close or closer to the eventual outcome
than the naive ones at every cutoff,
and the naive error is largest early, when many applications are still open. What it
does not show: that the same holds for partnership pipelines, which move slower and
end less clearly; that 30 days is the right window; or that the gaps are statistically
significant. The twelve cutoffs are not independent tests, because each later cutoff
contains every application of the earlier ones. The 31 January conversion verdict on
the full log rests on one step (`created -> accepted`), the only one with matured
applications that early. Near the end of 2016 the "later" values come from a log that
stops on 1 February 2017, so a few applications are still open (20 `offer_sent` and 13
`validating` stays at the 31 December cutoff) and are counted as censored.

## How to run

Needs Python 3.11 or newer.

```
python -m pip install -e ".[test]"
python -m pytest -q                                   # run the tests
python -m partner_followup seed --db demo.db          # load the invented demo partners
python -m partner_followup followups --db demo.db --as-of 2026-12-04
python -m partner_followup export --db demo.db --folder sheet   # partners.csv, stages.csv, contacts.csv
python -m partner_followup metrics --db demo.db --as-of 2026-12-04   # naive and censoring-aware metrics (--window, --json)
python -m partner_followup weekly --db demo.db --as-of 2026-12-04    # weekly-2026-12-04.xlsx: follow-ups and metrics sheets
python -m partner_followup daily --as-of 2026-12-04   # daily job: runs/2026-12-04/ digest and artifacts, if counts reconcile
python -m partner_followup daily --as-of 2026-12-04 --summary summary.md   # also append the digest to summary.md
python -m partner_followup bpi-stages                 # BPI 2017 sample mapped onto stages, same metrics
python scripts/replay.py                              # replay benchmark on the sample, writes results/
python scripts/fetch_bpi2017.py                       # download the full log (about 30 MB) and extract it
python scripts/replay.py --events data/raw/bpi2017_application_events.csv --name replay_full
python -m partner_followup serve --db demo.db         # then open http://127.0.0.1:8000/docs
```

Endpoints (all try-able from the `/docs` page):

| Method and path | What it does |
|---|---|
| `GET /partners?tag=&stage=&min_fit=&owner=` | List partners with current stage and fit score; every filter is optional |
| `POST /partners/{id}/tags` | Add tags (stored in lower case); returns the partner with its new fit score |
| `DELETE /partners/{id}/tags/{tag}` | Remove a tag, any case (404 if the partner does not have it) |
| `GET /partners/{id}` | One partner: record, fit breakdown, stage history, contacts |
| `POST /partners` | Add a partner (201; 409 if the domain is already on file) |
| `POST /partners/{id}/contacts` | Log a call, email, meeting, LinkedIn message or event (201; 404 if no such partner) |
| `POST /partners/{id}/stage` | Move a partner to its next stage (409 if the move breaks a pipeline rule) |
| `GET /followups?as_of=YYYY-MM-DD&owner=&min_fit=` | The follow-up queue for that day, optionally one owner's or above a fit score |
| `GET /metrics?as_of=YYYY-MM-DD&window=30` | Conversion and time in stage, naive and censoring-aware side by side, and the response rate |
| `GET /export/weekly.xlsx?as_of=YYYY-MM-DD&window=30` | Download the weekly Excel workbook: `Follow-ups` and `Pipeline metrics` sheets |
| `GET /export/partners.csv`, `/export/stages.csv`, `/export/contacts.csv` | Download one table in the import format, formula-like cells quoted |
| `POST /partners/{id}/followup/done` | Mark that day's follow-up done (409 if the partner is not in the queue that day) |
| `POST /partners/{id}/followup/snooze` | Snooze it to a later date with a note (422 without a later date or a note) |
| `GET /partners/{id}/followup/history` | Every done and snooze action for the partner, oldest first |

A partner added through the API has no stage yet; record `identified` with
`POST /partners/{id}/stage` to put it in the pipeline.

To use your own cadence or holidays, copy `src/partner_followup/followups.toml`, edit
it, and pass `--followups-config path/to/file.toml` to `followups`, `weekly`, `daily` or `serve`.

### Reading the scheduled run

The workflow is called **Daily job (demo data)** in the repository's Actions tab. It
runs by itself at about 06:15 UTC each day (GitHub can start scheduled runs late, runs
them only from the default branch, and pauses them after 60 days without activity in
the repository). To start one by hand, open the workflow, press **Run workflow** and
keep or change the report date (it must be written YYYY-MM-DD).

Open a run and the summary page shows the digest, top to bottom:

1. **Title and labels.** The report date, a line saying the data is invented and every
   figure illustrative, and a line saying nothing is emailed.
2. **Checks.** One row per source file: source rows, loaded, merged, rejected, rows in
   the database table and `ok` or `fail`. On the demo data for 4 December 2026 these are
   12 = 12 + 0 + 0 partners, 46 = 46 + 0 + 0 stage moves and 25 = 25 + 0 + 0 contacts,
   all `ok`, and "No rows rejected."
3. **Follow-ups due.** The queue for the report date, most overdue first: partner,
   owner, stage, fit score, due date, business days overdue and why. On the demo data
   there are 8, starting with Kestrel Launch Lab, due 18 November and 11 business days
   overdue.
4. **Pipeline.** Conversion per step and days in each stage, the naive figure next to
   the censoring-aware one, then the response rate.
5. **Source files and artifacts.** The SHA-256 of each file read, and the names of the
   files in the artifact.

![The daily job's run summary for 2026-12-04 on the invented demo data: checks, 8 follow-ups due, pipeline tables](docs/run_summary.png)

*The run summary for 2026-12-04 on the invented demo partners: the reconciliation checks,
the 8 follow-ups due and the naive and censoring-aware pipeline tables. Produced by the
workflow's own command, `python -m partner_followup daily --as-of 2026-12-04 --out runs
--summary summary.md`, and rendered locally by `python scripts/screenshot_runs.py`; it is
the file GitHub shows as the summary, not a capture of the github.com page.*

A green run means every check passed and the digest was published. A red run whose
summary starts with "checks failed, nothing published" means some rows were not
accounted for; the table under it says which file and the list says which check. The
artifact `daily-job-<date>` (kept 30 days) holds the `runs/` folder: `digest.md`,
`followups.csv`, `conversion.csv`, `time_in_stage.csv`, `reconciliation.csv`,
`rejected_rows.csv` and `pipeline.xlsx`, or `<date>.failed.md` after a failed check.

Running the workflow's command here (`AS_OF=2026-12-04 GITHUB_STEP_SUMMARY=runs-summary.md`,
then the workflow's `run:` line) exited 0 and wrote a 73-line, 3,803-byte summary
identical to `runs/2026-12-04/digest.md`; `tests/test_daily_workflow.py` runs the same
command line twice and checks both summaries match the published digest.

Optional:

```
python scripts/fetch_bpi2017.py        # download the real BPI 2017 log (about 30 MB) and rebuild the extract
python -m partner_followup bpi-stages --events data/raw/bpi2017_application_events.csv   # the full log
pip install playwright && python scripts/screenshot_docs.py   # re-take the screenshot (uses Google Chrome)
python scripts/screenshot_runs.py     # re-take the run summary and replay table pictures (same needs)
```

## Limitations

- Holidays are a plain list of dates in `followups.toml`. The shipped list holds the
  2026 US federal holidays only, so it must be extended for 2027 and changed for teams
  in other countries; a date not on the list counts as a working day.
- One calendar applies to every partner. A partner in another country with different
  holidays is still counted on the team's calendar.
- The fit score weights are a judgement written down in a file, not learned from
  outcomes. The value is that they are visible and can be argued with.
- Re-importing a partners CSV sets each partner's tags back to what the sheet says,
  so a tag added through the API is lost if it is not also added to the sheet. Exporting
  first and editing the exported file avoids this.
- The export protects against formulas, not against everything a person might paste:
  a cell starting with `|` or a full-width `＝` is written as it is. The import removes a
  leading quote only in front of `=`, `+`, `-`, `@`, a tab, a carriage return or a second
  quote, so a sheet value typed as `''x` comes back as `'x`.
- The duplicate check compares names character by character after removing case, spaces
  and punctuation. It does not catch abbreviations, typos or word order
  (`Acme Club` against `The Acme Club` or `Acme Clb`), and it only reports; merging two
  records is left to a person.
- A database built before domains were normalised may hold a key such as
  `www.acme.example`. Re-importing the sheet then adds `acme.example` as a new partner,
  and the import report lists the pair as a possible duplicate.
- Follow-up done and snooze actions are not exported; they live only in the database.
- The weekly workbook is a snapshot written by openpyxl with plain values, not formulas
  or charts; editing it changes nothing in the database, and it is not read back in.
  Making it every week is up to a person or a scheduler; the app does not send it.
- The daily job's checks are about row counts: they catch rows that went missing or were
  counted twice between the file and the database, not wrong values in rows that loaded.
  Rejected rows do not stop the publish; they are listed in the digest and
  `rejected_rows.csv` for a person to fix in the sheet.
- The scheduled workflow only runs the invented demo data for a fixed date. It shows
  that the job runs unattended and reports itself; it does not read a live sheet, and
  with a fixed date the follow-up list does not move from day to day.
- "Byte-identical" holds for the same code and library versions. The CSV and markdown
  files depend only on the data, but a different openpyxl or zlib version may compress
  the workbook differently.
- The censoring-aware figures need a choice of window. A longer window counts fewer,
  older partners; a shorter one misses conversions that take longer than the window.
  30 days is a default, not a finding.
- Kaplan-Meier assumes a partner still open is as likely to move on soon as the
  finished partners were at the same point. A partner that has quietly gone cold but
  was never marked lost breaks that assumption and keeps the median too long.
- Kaplan-Meier treats every way out of a stage (next stage, lost, parked) as an exit,
  like the naive time in stage. It measures how long partners stay, not how long they
  take to say yes.
- The metric views are naive by design. Conversion counts a partner still in a stage
  as not converted, so it reads low while a pipeline is young; time in stage leaves
  out unfinished stays, so it reads short. Both are biased in a known direction.
- Time in stage is in calendar days, not business days, and a stay ends at the next
  stage event, whether that is the next stage, lost or parked.
- Conversion counts partners, not visits: a partner parked and reopened that enters
  a stage twice is counted once. A partner reopened at `contacted` after parking is
  never counted as entering `researched`.
- The response rate reads the contact log, not the stage, so it depends on replies
  being logged as inbound contacts.
- A filter on stage takes one stage at a time; "contacted or responded" needs two calls.
- No users, logins or permissions: it is a single-user tool on a local database.
- The BPI 2017 log is loan applications, not partnerships. It can show whether the
  metric arithmetic handles open cases correctly; it cannot show how partnership
  pipelines behave.
- The BPI stage mapping is a judgement, written down in docs/DATA.md. It drops offer and
  workflow events and the time of day, so a stage entered and left on the same day
  lasts 0 days, and the payout after `A_Pending` is not in the log, so "won" means
  approved for payout.
- The replay's "later" value for conversion is the share that ever moved on, while the
  matured figure counts only moves within the window, so a step whose moves often take
  longer than the window is scored against a target the matured figure cannot see. The
  window stays at 30 days; on BPI, most offer cancellations come at 31 days.
- In the replay, stays still open when the log ends are counted as censored in the later
  value (Kaplan-Meier on the full log). On the sample this affects one stay
  (`offer_sent`, 31 December cutoff); on the full log 5 stays at the 30 November cutoff
  and 33 at the 31 December cutoff, out of more than 19,000 in each stage.
- The replay covers one year of one lender's applications and twelve overlapping
  cutoffs. It gives a direction, not a significance test.
- The demo partners are invented. No number from them says anything about real outreach.
- The app does not send email and has no code path that could (a test checks this).

## What I learned

- **Snapshot pipeline metrics are biased in a known direction.** A partner still in a
  stage has not failed yet, but the naive view counts it as not converted, so conversion
  reads low while the pipeline is young; time in stage leaves the open stays out, so it
  reads short. On the full BPI 2017 log frozen at 31 January 2016, naive
  `offer_sent -> validating` conversion was 45.2% against 69.7% later, a 24.5-point
  miss. On the demo data the naive median in `contacted` is 6 days, while three
  partners still there have waited 9, 15 and 30 days.
- **Censoring fixes this by using what is known about the open cases.** A matured
  cohort only counts partners who have had the full window (30 days) to move on;
  Kaplan-Meier counts an open stay as "at least this long" and then drops it from the
  number at risk. With both, the demo `contacted` median becomes 11 days, and in the
  replay the matured conversion was closer to the later outcome at 12 of 12 month ends
  on the full log (all 11 compared cutoffs on the sample). It is not a free win: on
  `validating -> won` naive was closer at 3 of 11 cutoffs, and the window is a choice
  the method cannot make for you.
- **A history is only trustworthy if the database enforces it.** `stage_events` and
  `followup_tasks` have SQLite triggers that abort any UPDATE or DELETE, so the rule
  holds even for someone editing the file with a database tool, not only through the
  API. The pipeline also refuses skipped stages, moves dated before the previous one
  and `lost` or `parked` without a reason. The cost is real: a move entered by mistake
  stays in the history, and `won` and `lost` are final.
- **CSV handling has to survive a round trip.** A cell starting with `=`, `+`, `-` or
  `@` runs as a formula when a spreadsheet opens the file, so the export puts a single
  quote in front and the importer removes exactly that quote. Deleting the sign instead
  would change the record (a note starting "+44 20 ..." would lose its plus). The Excel
  workbook needed its own fix, because openpyxl stores any text starting with `=` as a
  formula unless the cell is forced to text.
- **A job should check its own counts before it publishes.** The daily job compares
  source rows with loaded, merged and rejected rows for each file and publishes nothing
  if they do not add up. Fixing the workbook's zip timestamps to the report date made
  two runs for the same date byte-identical, which turned "did anything change?" into
  a `diff`.
- **Mapping real data onto your model is a judgement you have to write down.** The
  BPI statuses `Incomplete` and `Validating` alternate; treated as two stages, cases
  would move backwards and conversion would mean little, so they count as one stay.
  The mapping and the reason for each line are in [docs/DATA.md](docs/DATA.md).

## Next steps

These are not built. Each says what the code does today and what would change.

- **Multi-user access.** Today there are no logins and `owner` is a free-text field on
  the partner; `stage_events` and `followup_tasks` do not record who made a change.
  Next: sign-in on the API, an author column on both history tables, the follow-up
  queue filtered to the signed-in owner by default, and a server database such as
  PostgreSQL instead of one SQLite file once several people write at the same time.
- **Calendar integration.** Holidays are a list of 2026 US federal dates in
  `followups.toml`, and one calendar applies to every partner. Next: read holidays from
  a calendar file (iCalendar) per team or per partner country, and write the follow-up
  queue out as calendar entries for each owner. The app would still send no email.
- **Learning the fit-score weights once real outcomes exist.** The points in
  `fit_score.toml` are a written judgement, and the twelve demo partners are invented,
  so there is nothing to learn from yet. With a real pipeline of won and lost partners,
  fit a simple model (logistic regression on the same fields: category, audience size,
  warm introduction, partner programme, region, tags) and compare it with the written rule on partners
  it was not fitted on. Partners still open would be left out or treated as matured
  cohorts, for the same reason as above: open is not lost.
- **Correcting a mistaken stage move without editing history.** Add a correction event
  that voids an earlier one, so the history stays append-only but a wrong `lost` can be
  undone and the metrics skip the voided move.
- **Testing the window.** The replay was run with a 30-day window only, and most BPI
  offer cancellations come at 31 days. `scripts/replay.py --window` already takes other
  values; running 14, 45 and 60 days would show how much the result depends on it.

## How this was built

Built by Kishore Balaji with AI-assisted coding tools. He reviewed, ran and can
explain the code. [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) walks through it in
plain language. [docs/WORKED_EXAMPLE.md](docs/WORKED_EXAMPLE.md) is one stage
of the method worked out by hand.

## Data and licence

Data sources, licences and retrieval dates are in [docs/DATA.md](docs/DATA.md). The code
is under the MIT licence; the data is not. The BPI Challenge 2017 log is by Boudewijn van
Dongen (2017), 4TU.ResearchData, https://doi.org/10.4121/uuid:5f3067df-f10b-45da-b98b-86ae4c7a310b,
used under the 4TU General Terms of Use (attribution, non-commercial use). Only a small
subset is committed, for offline tests; the full file is downloaded by the fetch script.
