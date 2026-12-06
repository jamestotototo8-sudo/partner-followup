# Replay benchmark on bpi2017_application_events.csv

Written by `scripts/replay.py`. BPI 2017 loan applications, not partnership data.
31509 applications, 239595 events, log ends 2017-02-01. Matured-cohort window: 30 days. Each cutoff hides every event after that day; the estimates use only what is left, and are scored against the full log for the same cases.

## Cutoffs where each estimate is closer

Per cutoff, the mean absolute error over the steps (or stages) where both estimates exist; the smaller mean is closer.

| Metric | Cutoffs | Adjusted closer | Naive closer | Tie | Not compared |
|---|---|---|---|---|---|
| Conversion (matured cohort vs naive) | 12 | 12 | 0 | 0 | 0 |
| Median time in stage (Kaplan-Meier vs naive) | 12 | 9 | 0 | 3 | 0 |

## Mean absolute error per cutoff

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

## Closer counts per step and stage, over all cutoffs

| Kind | Step or stage | Adjusted closer | Naive closer | Tie | Not compared |
|---|---|---|---|---|---|
| conversion | created -> accepted | 12 | 0 | 0 | 0 |
| conversion | accepted -> offer_sent | 11 | 0 | 0 | 1 |
| conversion | offer_sent -> validating | 11 | 0 | 0 | 1 |
| conversion | validating -> won | 8 | 3 | 0 | 1 |
| time_in_stage | created | 0 | 0 | 12 | 0 |
| time_in_stage | accepted | 0 | 0 | 12 | 0 |
| time_in_stage | offer_sent | 9 | 0 | 3 | 0 |
| time_in_stage | validating | 1 | 1 | 10 | 0 |

## Conversion at every cutoff

Later = share of the cases that had entered the first stage by the cutoff that entered the second stage at any time in the full log. Errors in percentage points.

| Cutoff | Step | Cases | Naive | Matured | Later | Naive error | Matured error | Closer |
|---|---|---|---|---|---|---|---|---|
| 2016-01-31 | created -> accepted | 2194 | 93.3% | 100.0% | 100.0% | 6.7 | 0.0 | adjusted |
| 2016-01-31 | accepted -> offer_sent | 2046 | 99.0% | - | 99.8% | 0.7 | - | - |
| 2016-01-31 | offer_sent -> validating | 2026 | 45.2% | - | 69.7% | 24.5 | - | - |
| 2016-01-31 | validating -> won | 916 | 64.3% | - | 79.8% | 15.5 | - | - |
| 2016-02-29 | created -> accepted | 4606 | 97.5% | 100.0% | 100.0% | 2.5 | 0.0 | adjusted |
| 2016-02-29 | accepted -> offer_sent | 4491 | 99.5% | 99.8% | 99.7% | 0.2 | 0.0 | adjusted |
| 2016-02-29 | offer_sent -> validating | 4470 | 55.9% | 67.8% | 69.9% | 13.9 | 2.0 | adjusted |
| 2016-02-29 | validating -> won | 2500 | 71.6% | 77.8% | 79.0% | 7.4 | 1.2 | adjusted |
| 2016-03-31 | created -> accepted | 7060 | 98.9% | 100.0% | 100.0% | 1.1 | 0.0 | adjusted |
| 2016-03-31 | accepted -> offer_sent | 6984 | 99.6% | 99.7% | 99.7% | 0.1 | 0.1 | adjusted |
| 2016-03-31 | offer_sent -> validating | 6954 | 61.7% | 68.6% | 69.2% | 7.4 | 0.6 | adjusted |
| 2016-03-31 | validating -> won | 4294 | 74.2% | 78.0% | 79.4% | 5.1 | 1.4 | adjusted |
| 2016-04-30 | created -> accepted | 9237 | 99.2% | 100.0% | 100.0% | 0.8 | 0.0 | adjusted |
| 2016-04-30 | accepted -> offer_sent | 9166 | 99.5% | 99.7% | 99.7% | 0.1 | 0.0 | adjusted |
| 2016-04-30 | offer_sent -> validating | 9121 | 63.1% | 68.0% | 68.9% | 5.8 | 0.9 | adjusted |
| 2016-04-30 | validating -> won | 5755 | 76.3% | 78.2% | 79.3% | 3.0 | 1.1 | adjusted |
| 2016-05-31 | created -> accepted | 11305 | 99.0% | 100.0% | 100.0% | 1.0 | 0.0 | adjusted |
| 2016-05-31 | accepted -> offer_sent | 11188 | 99.4% | 99.7% | 99.5% | 0.1 | 0.1 | adjusted |
| 2016-05-31 | offer_sent -> validating | 11121 | 65.0% | 67.8% | 69.5% | 4.5 | 1.7 | adjusted |
| 2016-05-31 | validating -> won | 7233 | 76.9% | 78.1% | 78.9% | 2.0 | 0.8 | adjusted |
| 2016-06-30 | created -> accepted | 14306 | 98.3% | 100.0% | 100.0% | 1.7 | 0.0 | adjusted |
| 2016-06-30 | accepted -> offer_sent | 14069 | 99.5% | 99.5% | 99.6% | 0.1 | 0.0 | adjusted |
| 2016-06-30 | offer_sent -> validating | 13993 | 65.3% | 68.2% | 70.0% | 4.7 | 1.8 | adjusted |
| 2016-06-30 | validating -> won | 9135 | 75.5% | 77.8% | 79.2% | 3.7 | 1.4 | adjusted |
| 2016-07-31 | created -> accepted | 17345 | 99.0% | 100.0% | 100.0% | 1.0 | 0.0 | adjusted |
| 2016-07-31 | accepted -> offer_sent | 17164 | 99.5% | 99.6% | 99.6% | 0.1 | 0.0 | adjusted |
| 2016-07-31 | offer_sent -> validating | 17077 | 65.9% | 68.8% | 69.9% | 3.9 | 1.1 | adjusted |
| 2016-07-31 | validating -> won | 11256 | 76.4% | 77.9% | 79.2% | 2.9 | 1.3 | adjusted |
| 2016-08-31 | created -> accepted | 20430 | 99.1% | 100.0% | 100.0% | 0.9 | 0.0 | adjusted |
| 2016-08-31 | accepted -> offer_sent | 20248 | 99.5% | 99.6% | 99.6% | 0.1 | 0.0 | adjusted |
| 2016-08-31 | offer_sent -> validating | 20149 | 66.2% | 68.8% | 69.8% | 3.6 | 1.0 | adjusted |
| 2016-08-31 | validating -> won | 13331 | 77.1% | 77.8% | 79.4% | 2.3 | 1.6 | adjusted |
| 2016-09-30 | created -> accepted | 23472 | 99.8% | 100.0% | 100.0% | 0.2 | 0.0 | adjusted |
| 2016-09-30 | accepted -> offer_sent | 23422 | 99.5% | 99.6% | 99.6% | 0.0 | 0.0 | adjusted |
| 2016-09-30 | offer_sent -> validating | 23316 | 66.7% | 68.7% | 69.6% | 2.9 | 0.9 | adjusted |
| 2016-09-30 | validating -> won | 15550 | 76.8% | 77.9% | 79.2% | 2.5 | 1.3 | adjusted |
| 2016-10-31 | created -> accepted | 26467 | 99.6% | 100.0% | 100.0% | 0.4 | 0.0 | adjusted |
| 2016-10-31 | accepted -> offer_sent | 26363 | 99.5% | 99.6% | 99.6% | 0.0 | 0.0 | adjusted |
| 2016-10-31 | offer_sent -> validating | 26236 | 66.9% | 68.5% | 69.7% | 2.8 | 1.2 | adjusted |
| 2016-10-31 | validating -> won | 17542 | 77.8% | 77.7% | 79.2% | 1.4 | 1.5 | naive |
| 2016-11-30 | created -> accepted | 29143 | 99.7% | 100.0% | 100.0% | 0.3 | 0.0 | adjusted |
| 2016-11-30 | accepted -> offer_sent | 29046 | 99.5% | 99.6% | 99.5% | 0.0 | 0.0 | adjusted |
| 2016-11-30 | offer_sent -> validating | 28908 | 67.6% | 68.6% | 69.8% | 2.2 | 1.2 | adjusted |
| 2016-11-30 | validating -> won | 19542 | 78.0% | 77.7% | 79.1% | 1.1 | 1.3 | naive |
| 2016-12-31 | created -> accepted | 31509 | 99.7% | 100.0% | 100.0% | 0.3 | 0.0 | adjusted |
| 2016-12-31 | accepted -> offer_sent | 31404 | 99.5% | 99.5% | 99.5% | 0.0 | 0.0 | adjusted |
| 2016-12-31 | offer_sent -> validating | 31252 | 68.1% | 68.7% | 69.7% | 1.6 | 1.1 | adjusted |
| 2016-12-31 | validating -> won | 21298 | 78.3% | 77.7% | 79.0% | 0.7 | 1.3 | naive |

## Median time in stage at every cutoff

Later = median length, in the full log, of the stays in the stage that began by the cutoff (stays still open when the log ends counted as censored). Errors in days.

| Cutoff | Stage | Stays | Open at log end | Naive | Kaplan-Meier | Later | Naive error | KM error | Closer |
|---|---|---|---|---|---|---|---|---|---|
| 2016-01-31 | created | 2194 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-01-31 | accepted | 2046 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-01-31 | offer_sent | 2026 | 0 | 7 | 11 | 10 | 3 | 1 | adjusted |
| 2016-01-31 | validating | 916 | 0 | 1 | 2 | 2 | 1 | 0 | adjusted |
| 2016-02-29 | created | 4606 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-02-29 | accepted | 4491 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-02-29 | offer_sent | 4470 | 0 | 8 | 10 | 10 | 2 | 0 | adjusted |
| 2016-02-29 | validating | 2500 | 0 | 3 | 4 | 3 | 0 | 1 | naive |
| 2016-03-31 | created | 7060 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-03-31 | accepted | 6984 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-03-31 | offer_sent | 6954 | 0 | 9 | 10 | 10 | 1 | 0 | adjusted |
| 2016-03-31 | validating | 4294 | 0 | 4 | 4 | 4 | 0 | 0 | tie |
| 2016-04-30 | created | 9237 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-04-30 | accepted | 9166 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-04-30 | offer_sent | 9121 | 0 | 9 | 10 | 10 | 1 | 0 | adjusted |
| 2016-04-30 | validating | 5755 | 0 | 4 | 4 | 4 | 0 | 0 | tie |
| 2016-05-31 | created | 11305 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-05-31 | accepted | 11188 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-05-31 | offer_sent | 11121 | 0 | 9 | 10 | 10 | 1 | 0 | adjusted |
| 2016-05-31 | validating | 7233 | 0 | 4 | 4 | 4 | 0 | 0 | tie |
| 2016-06-30 | created | 14306 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-06-30 | accepted | 14069 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-06-30 | offer_sent | 13993 | 0 | 9 | 10 | 10 | 1 | 0 | adjusted |
| 2016-06-30 | validating | 9135 | 0 | 4 | 4 | 4 | 0 | 0 | tie |
| 2016-07-31 | created | 17345 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-07-31 | accepted | 17164 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-07-31 | offer_sent | 17077 | 0 | 9 | 10 | 10 | 1 | 0 | adjusted |
| 2016-07-31 | validating | 11256 | 0 | 4 | 4 | 4 | 0 | 0 | tie |
| 2016-08-31 | created | 20430 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-08-31 | accepted | 20248 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-08-31 | offer_sent | 20149 | 0 | 9 | 10 | 10 | 1 | 0 | adjusted |
| 2016-08-31 | validating | 13331 | 0 | 5 | 5 | 5 | 0 | 0 | tie |
| 2016-09-30 | created | 23472 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-09-30 | accepted | 23422 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-09-30 | offer_sent | 23316 | 0 | 9 | 10 | 10 | 1 | 0 | adjusted |
| 2016-09-30 | validating | 15550 | 0 | 5 | 5 | 5 | 0 | 0 | tie |
| 2016-10-31 | created | 26467 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-10-31 | accepted | 26363 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-10-31 | offer_sent | 26236 | 0 | 10 | 10 | 10 | 0 | 0 | tie |
| 2016-10-31 | validating | 17542 | 0 | 5 | 5 | 5 | 0 | 0 | tie |
| 2016-11-30 | created | 29143 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-11-30 | accepted | 29046 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-11-30 | offer_sent | 28908 | 1 | 10 | 10 | 10 | 0 | 0 | tie |
| 2016-11-30 | validating | 19542 | 4 | 5 | 5 | 5 | 0 | 0 | tie |
| 2016-12-31 | created | 31509 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-12-31 | accepted | 31404 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-12-31 | offer_sent | 31252 | 20 | 10 | 10 | 10 | 0 | 0 | tie |
| 2016-12-31 | validating | 21298 | 13 | 5 | 5 | 5 | 0 | 0 | tie |
