# Roadmap

The first session built the foundation on `main`: schema, fit score, pipeline rules,
follow-up queue, CSV import, the API and CLI, the BPI 2017 fetch script with a cached
sample, tests and CI. Everything below is built one pull request per item, in this
order, each with its own tests. All twenty are done and shipped as version 1.0.0 on
2026-12-06; later work starts from the Next steps section of the README.

## Standing rules (do not remove)

- The README section **"How this was built"** must stay. It says plainly that the
  project was built by Kishore Balaji with AI-assisted coding tools and that he
  reviewed, ran and can explain the code. This disclosure is required by the account
  owner. It belongs in the README only, never in commit messages.
- Every number in the README or any doc must come from running this repository's code,
  with the command that produced it.
- The BPI 2017 log is loan applications. Never describe it as partnership data.
- Demo partners are invented and must stay labelled as such. No employer's data,
  partners or process appear anywhere.
- The app never sends email; `tests/test_no_email.py` must keep passing.
- The BPI data is used under the 4TU General Terms of Use (attribution, non-commercial).
  If results are published outside GitHub, report the publication to 4TU.ResearchData
  as article 3 of the terms asks.

## Planned pull requests

1. Configurable follow-up waits and a holiday calendar (done: `followups.toml`)
2. Typed API models and endpoints to add partners and log contacts (done: `POST /partners`,
   `POST /partners/{id}/contacts`)
3. Follow-up tasks: snooze and mark done, with history (done: `followup_tasks`,
   `POST /partners/{id}/followup/done` and `/snooze`, `GET .../followup/history`)
4. Filter partners by tag, stage and minimum fit score (done: `tag`, `stage`, `min_fit`,
   `owner` on `GET /partners`, `owner` and `min_fit` on `GET /followups`, tag endpoints)
5. Google Sheets compatible CSV export with formula-injection protection (done: `export`
   command, `GET /export/{partners,stages,contacts}.csv`, quote added and removed again)
6. Stronger duplicate detection on import (done: domains normalised before matching,
   same-name partners with different domains reported as possible duplicates)
7. Naive pipeline metrics as SQL views (done: `stage_spells`, `stage_conversion`,
   `stage_time`, `response_rate`, and the `metrics` command)
8. Censoring-aware metrics: matured cohorts and Kaplan-Meier (done: `censoring.py`,
   `--as-of` and `--window` on the `metrics` command)
9. Map BPI 2017 application statuses onto pipeline stages (done: `bpi_stages.py`, the
   `bpi-stages` command, mapping and reasoning in docs/DATA.md)
10. Replay benchmark: naive versus censoring-aware against later outcomes (done: `replay.py`,
    `scripts/replay.py`, results for the sample in `results/replay_sample.md`)
11. Run the replay on the full BPI 2017 log and report results (done: `results/replay_full.md`,
    sample and full-log tables in the README, checked by `tests/test_replay_full.py`)
12. Metrics endpoints and a weekly Excel export (openpyxl) (done: `GET /metrics`, `compare.py`,
    `workbook.py`, the `weekly` command and `GET /export/weekly.xlsx`)
13. Daily job: extract, load, transform, check, publish, with row reconciliation (done:
    `daily_job.py`, the `daily` command, publishes `runs/<date>/` only when the counts reconcile)
14. Scheduled GitHub Actions run of the daily job on the demo data (done: `.github/workflows/daily.yml`,
    `--summary` on the `daily` command, reading the summary explained in the README)
15. Screenshots of the run summary and the replay table (done: `scripts/screenshot_runs.py`,
    `docs/run_summary.png` and `docs/replay_table.png` embedded in the README with captions)
16. Architecture diagram covering metrics, replay and the daily job (done: README diagram and
    module table, data flow described, checked against the imports by `tests/test_architecture.py`)
17. README CI badge and refreshed Results section (done: badge for `ci.yml` on `main`, every Results
    block names its data set, command and run date, checked by `tests/test_readme_results.py`)
18. CHANGELOG.md (done: Keep a Changelog format, 0.1.0 foundation and every merged pull request
    under Unreleased, checked against pyproject and git history by `tests/test_changelog.py`)
19. "What I learned" and "Next steps" in the README (done: both sections after Limitations,
    every number and code claim checked by `tests/test_readme_lessons.py`)
20. Release v1.0.0 (done: version 1.0.0 in pyproject and the package, dated 1.0.0 heading in
    CHANGELOG.md, docs/RELEASE_NOTES.md, checked by `tests/test_release_notes.py`)
