# Changelog

All notable changes to this project are listed here.

## [Unreleased]

- Follow-up waits per stage and a list of holiday dates are read from
  `src/partner_followup/followups.toml` (or a file passed with `--followups-config`);
  holidays are skipped like weekends, so 26 November 2026 (US Thanksgiving) is no
  longer counted as a working day.
