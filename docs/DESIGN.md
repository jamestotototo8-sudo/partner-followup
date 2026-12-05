# Design: partner-followup

## Problem
A partnerships or startup operations associate tracks prospective partners in a shared sheet. Follow-ups get missed, nobody can say why one partner ranks above another, and the pipeline numbers mislead: a conversion rate or average time in stage taken from today's snapshot ignores records that are still open.

This project is a CRM-lite built as a small API plus a scheduled job:
- It keeps partner records with tags, a written fit-score rule, a contact log and pipeline stages.
- Each run lists who is due for follow-up and why.
- It reports stage conversion, time in stage and response rate in two ways: the naive snapshot, and a version that accounts for records still open (matured cohorts and Kaplan-Meier).

To test which way is closer to the truth, the same metric code replays a real, anonymised stage history. It freezes the history at past dates, computes both versions, and compares them with what later happened. That history is loan applications, not partnerships, and the README says so.

The app never sends email. All partner records are invented and labelled as such, and no employer's data or process is used.

Target roles: Partnerships, business development, startup operations, revenue or sales operations, and CRM analyst or coordinator internships and entry roles

## Data (real, public)
- BPI Challenge 2017 event log (real, anonymised loan application histories with timestamped status changes), used only to test the pipeline metric calculations; downloaded without sign-in and not committed to the repo: https://doi.org/10.4121/uuid:5f3067df-f10b-45da-b98b-86ae4c7a310b (4TU.ResearchData General Terms of Use (confirm on the dataset page before building and record it in the README))
- Invented demo partners and contact log, hand-written for this repo (fictional names, reserved example.com addresses); not real data and not used for any performance claim: https://www.rfc-editor.org/rfc/rfc2606 (Own work, released with the repository licence; the link only documents the reserved example domains)

Project type: orchestrated-elt-job

## Architecture
api-service; UI: api-docs; stack: Python, FastAPI (interactive OpenAPI docs are the interface; no custom front end), SQLite, SQL (window functions and views for stage history and metrics), CSV import and export compatible with Google Sheets, openpyxl (weekly follow-up and metrics export), GitHub Actions (tests, and a scheduled daily job on the demo data), pytest, Git

## Modules
- schema: partners, tags, contacts, append-only stage events, follow-up tasks
- fit_score: points rule held in a readable config file, returning the score with a line for each point awarded
- pipeline: allowed stage transitions, required reason when a partner is lost or parked, full history
- followups: due and overdue rules by stage and last contact, waits and holidays read from a config file, skipping weekends and holidays, with the reason for each item
- importer: CSV validation with row-level rejection reasons, duplicate detection, safe re-import, formula-injection-safe export
- metrics_sql: stage conversion, time in stage and response rate as SQL views
- censoring: matured-cohort conversion and Kaplan-Meier time in stage, written out in plain Python
- replay: load the BPI 2017 log, freeze it at past cutoff dates and score naive against censoring-aware estimates
- daily_job: extract CSVs, load, transform, check, then publish a digest to the Actions run summary and as artifacts
- api: FastAPI endpoints with worked examples in the docs page
- docs: HOW_IT_WORKS.md, ROADMAP.md, README with the 'How this was built' section

## Results to measure
- Absolute error of naive and censoring-aware stage conversion against the later observed outcome, at each replay cutoff
- Absolute error of naive and censoring-aware median time in stage against the full-history value
- Number of cutoffs where the adjusted estimate is closer than the naive one, reported even if it is not
- Row counts reconciled from source to loaded to rejected on every job run
- Pipeline metrics on the demo data (conversion, time in stage, response rate, overdue follow-ups), labelled as illustrative only

## Tests
- Fit score for several partners worked by hand, including boundary and missing-field cases
- Stage conversion and time in stage on a ten-partner history calculated by hand
- Kaplan-Meier median on a small censored example checked by hand
- Follow-up due dates across weekends and holidays, with no contact yet and in closed stages
- Illegal stage transitions are rejected and history is never overwritten
- Importing the same CSV twice creates no duplicates; export then import gives the same records
- Bad rows are rejected with a reason and cells beginning with = + - @ are neutralised on export
- Replay uses no event dated after the cutoff
- The codebase has no email-sending path (no SMTP or mail client imports)
- Running the daily job twice for the same date gives identical output

## Demo
One screenshot shows the FastAPI docs page with the follow-up queue response, each item giving the partner, fit score breakdown, stage, days since last contact and why it is due. A second shows the scheduled GitHub Actions run summary with today's follow-ups and pipeline table. Below it is the replay table comparing naive and censoring-aware estimates with what actually happened. One command seeds the invented demo data and starts the API locally.
