# Replay benchmark on bpi2017_sample.csv

Written by `scripts/replay.py`. BPI 2017 loan applications, not partnership data.
651 applications, 4990 events, log ends 2017-01-29. Matured-cohort window: 30 days. Each cutoff hides every event after that day; the estimates use only what is left, and are scored against the full log for the same cases.

## Cutoffs where each estimate is closer

Per cutoff, the mean absolute error over the steps (or stages) where both estimates exist; the smaller mean is closer.

| Metric | Cutoffs | Adjusted closer | Naive closer | Tie | Not compared |
|---|---|---|---|---|---|
| Conversion (matured cohort vs naive) | 12 | 11 | 0 | 0 | 1 |
| Median time in stage (Kaplan-Meier vs naive) | 12 | 7 | 2 | 3 | 0 |

## Mean absolute error per cutoff

| Cutoff | Visible cases | Conversion naive (pp) | Conversion matured (pp) | Closer | Time naive (days) | Time Kaplan-Meier (days) | Closer |
|---|---|---|---|---|---|---|---|
| 2016-01-31 | 37 | - | - | - | 2.50 | 0.25 | adjusted |
| 2016-02-29 | 85 | 7.05 | 2.66 | adjusted | 0.00 | 0.25 | naive |
| 2016-03-31 | 132 | 4.08 | 1.75 | adjusted | 0.25 | 0.00 | adjusted |
| 2016-04-30 | 168 | 2.76 | 0.82 | adjusted | 0.00 | 0.25 | naive |
| 2016-05-31 | 217 | 1.28 | 1.26 | adjusted | 0.00 | 0.00 | tie |
| 2016-06-30 | 285 | 2.86 | 1.12 | adjusted | 0.50 | 0.00 | adjusted |
| 2016-07-31 | 338 | 2.04 | 0.79 | adjusted | 0.25 | 0.00 | adjusted |
| 2016-08-31 | 400 | 2.19 | 0.78 | adjusted | 0.12 | 0.00 | adjusted |
| 2016-09-30 | 468 | 1.79 | 1.06 | adjusted | 0.00 | 0.00 | tie |
| 2016-10-31 | 535 | 1.05 | 0.62 | adjusted | 0.00 | 0.00 | tie |
| 2016-11-30 | 589 | 1.02 | 0.57 | adjusted | 0.25 | 0.00 | adjusted |
| 2016-12-31 | 651 | 0.98 | 0.96 | adjusted | 0.25 | 0.00 | adjusted |

## Closer counts per step and stage, over all cutoffs

| Kind | Step or stage | Adjusted closer | Naive closer | Tie | Not compared |
|---|---|---|---|---|---|
| conversion | created -> accepted | 11 | 0 | 0 | 1 |
| conversion | accepted -> offer_sent | 1 | 2 | 8 | 1 |
| conversion | offer_sent -> validating | 11 | 0 | 0 | 1 |
| conversion | validating -> won | 6 | 5 | 0 | 1 |
| time_in_stage | created | 0 | 0 | 12 | 0 |
| time_in_stage | accepted | 0 | 0 | 12 | 0 |
| time_in_stage | offer_sent | 5 | 2 | 5 | 0 |
| time_in_stage | validating | 4 | 0 | 8 | 0 |

## Conversion at every cutoff

Later = share of the cases that had entered the first stage by the cutoff that entered the second stage at any time in the full log. Errors in percentage points.

| Cutoff | Step | Cases | Naive | Matured | Later | Naive error | Matured error | Closer |
|---|---|---|---|---|---|---|---|---|
| 2016-01-31 | created -> accepted | 37 | 94.6% | - | 100.0% | 5.4 | - | - |
| 2016-01-31 | accepted -> offer_sent | 35 | 100.0% | - | 100.0% | 0.0 | - | - |
| 2016-01-31 | offer_sent -> validating | 35 | 51.4% | - | 71.4% | 20.0 | - | - |
| 2016-01-31 | validating -> won | 18 | 44.4% | - | 77.8% | 33.3 | - | - |
| 2016-02-29 | created -> accepted | 85 | 97.6% | 100.0% | 100.0% | 2.4 | 0.0 | adjusted |
| 2016-02-29 | accepted -> offer_sent | 83 | 100.0% | 100.0% | 100.0% | 0.0 | 0.0 | tie |
| 2016-02-29 | offer_sent -> validating | 83 | 59.0% | 71.4% | 74.7% | 15.7 | 3.3 | adjusted |
| 2016-02-29 | validating -> won | 49 | 69.4% | 72.2% | 79.6% | 10.2 | 7.4 | adjusted |
| 2016-03-31 | created -> accepted | 132 | 98.5% | 100.0% | 100.0% | 1.5 | 0.0 | adjusted |
| 2016-03-31 | accepted -> offer_sent | 130 | 100.0% | 100.0% | 100.0% | 0.0 | 0.0 | tie |
| 2016-03-31 | offer_sent -> validating | 130 | 60.8% | 75.0% | 69.2% | 8.5 | 5.8 | adjusted |
| 2016-03-31 | validating -> won | 79 | 70.9% | 76.0% | 77.2% | 6.3 | 1.2 | adjusted |
| 2016-04-30 | created -> accepted | 168 | 97.6% | 100.0% | 100.0% | 2.4 | 0.0 | adjusted |
| 2016-04-30 | accepted -> offer_sent | 164 | 100.0% | 100.0% | 100.0% | 0.0 | 0.0 | tie |
| 2016-04-30 | offer_sent -> validating | 164 | 62.8% | 69.2% | 69.5% | 6.7 | 0.3 | adjusted |
| 2016-04-30 | validating -> won | 103 | 75.7% | 74.7% | 77.7% | 1.9 | 3.0 | naive |
| 2016-05-31 | created -> accepted | 217 | 99.1% | 100.0% | 100.0% | 0.9 | 0.0 | adjusted |
| 2016-05-31 | accepted -> offer_sent | 215 | 100.0% | 100.0% | 100.0% | 0.0 | 0.0 | tie |
| 2016-05-31 | offer_sent -> validating | 215 | 64.7% | 69.5% | 68.8% | 4.2 | 0.7 | adjusted |
| 2016-05-31 | validating -> won | 139 | 79.1% | 74.8% | 79.1% | 0.0 | 4.4 | naive |
| 2016-06-30 | created -> accepted | 285 | 98.2% | 100.0% | 100.0% | 1.8 | 0.0 | adjusted |
| 2016-06-30 | accepted -> offer_sent | 280 | 100.0% | 100.0% | 100.0% | 0.0 | 0.0 | tie |
| 2016-06-30 | offer_sent -> validating | 280 | 66.1% | 68.4% | 69.3% | 3.2 | 0.9 | adjusted |
| 2016-06-30 | validating -> won | 185 | 74.1% | 77.0% | 80.5% | 6.5 | 3.6 | adjusted |
| 2016-07-31 | created -> accepted | 338 | 99.4% | 100.0% | 100.0% | 0.6 | 0.0 | adjusted |
| 2016-07-31 | accepted -> offer_sent | 336 | 100.0% | 100.0% | 100.0% | 0.0 | 0.0 | tie |
| 2016-07-31 | offer_sent -> validating | 336 | 64.0% | 69.0% | 68.8% | 4.8 | 0.3 | adjusted |
| 2016-07-31 | validating -> won | 215 | 78.1% | 78.1% | 80.9% | 2.8 | 2.9 | naive |
| 2016-08-31 | created -> accepted | 400 | 99.0% | 100.0% | 100.0% | 1.0 | 0.0 | adjusted |
| 2016-08-31 | accepted -> offer_sent | 396 | 100.0% | 100.0% | 100.0% | 0.0 | 0.0 | tie |
| 2016-08-31 | offer_sent -> validating | 396 | 63.9% | 68.4% | 70.5% | 6.6 | 2.0 | adjusted |
| 2016-08-31 | validating -> won | 253 | 78.3% | 78.3% | 79.4% | 1.2 | 1.1 | adjusted |
| 2016-09-30 | created -> accepted | 468 | 99.8% | 100.0% | 100.0% | 0.2 | 0.0 | adjusted |
| 2016-09-30 | accepted -> offer_sent | 467 | 100.0% | 100.0% | 100.0% | 0.0 | 0.0 | tie |
| 2016-09-30 | offer_sent -> validating | 467 | 67.2% | 69.7% | 71.9% | 4.7 | 2.3 | adjusted |
| 2016-09-30 | validating -> won | 314 | 76.4% | 76.7% | 78.7% | 2.2 | 2.0 | adjusted |
| 2016-10-31 | created -> accepted | 535 | 99.6% | 100.0% | 100.0% | 0.4 | 0.0 | adjusted |
| 2016-10-31 | accepted -> offer_sent | 533 | 99.8% | 100.0% | 100.0% | 0.2 | 0.0 | adjusted |
| 2016-10-31 | offer_sent -> validating | 532 | 68.4% | 71.3% | 71.2% | 2.8 | 0.1 | adjusted |
| 2016-10-31 | validating -> won | 364 | 78.0% | 76.4% | 78.8% | 0.8 | 2.4 | naive |
| 2016-11-30 | created -> accepted | 589 | 98.6% | 100.0% | 100.0% | 1.4 | 0.0 | adjusted |
| 2016-11-30 | accepted -> offer_sent | 581 | 99.8% | 100.0% | 99.8% | 0.0 | 0.2 | naive |
| 2016-11-30 | offer_sent -> validating | 580 | 69.8% | 70.3% | 71.6% | 1.7 | 1.3 | adjusted |
| 2016-11-30 | validating -> won | 405 | 76.8% | 76.9% | 77.8% | 1.0 | 0.9 | adjusted |
| 2016-12-31 | created -> accepted | 651 | 99.5% | 100.0% | 100.0% | 0.5 | 0.0 | adjusted |
| 2016-12-31 | accepted -> offer_sent | 648 | 99.8% | 99.8% | 99.8% | 0.0 | 0.0 | naive |
| 2016-12-31 | offer_sent -> validating | 647 | 68.6% | 70.5% | 71.4% | 2.8 | 0.9 | adjusted |
| 2016-12-31 | validating -> won | 444 | 78.4% | 76.1% | 79.1% | 0.7 | 2.9 | naive |

## Median time in stage at every cutoff

Later = median length, in the full log, of the stays in the stage that began by the cutoff (stays still open when the log ends counted as censored). Errors in days.

| Cutoff | Stage | Stays | Open at log end | Naive | Kaplan-Meier | Later | Naive error | KM error | Closer |
|---|---|---|---|---|---|---|---|---|---|
| 2016-01-31 | created | 37 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-01-31 | accepted | 35 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-01-31 | offer_sent | 35 | 0 | 9 | 14 | 14 | 5 | 0 | adjusted |
| 2016-01-31 | validating | 18 | 0 | 2 | 8 | 7 | 5 | 1 | adjusted |
| 2016-02-29 | created | 85 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-02-29 | accepted | 83 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-02-29 | offer_sent | 83 | 0 | 9 | 10 | 9 | 0 | 1 | naive |
| 2016-02-29 | validating | 49 | 0 | 5 | 5 | 5 | 0 | 0 | tie |
| 2016-03-31 | created | 132 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-03-31 | accepted | 130 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-03-31 | offer_sent | 130 | 0 | 9 | 10 | 10 | 1 | 0 | adjusted |
| 2016-03-31 | validating | 79 | 0 | 5 | 5 | 5 | 0 | 0 | tie |
| 2016-04-30 | created | 168 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-04-30 | accepted | 164 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-04-30 | offer_sent | 164 | 0 | 10 | 11 | 10 | 0 | 1 | naive |
| 2016-04-30 | validating | 103 | 0 | 5 | 5 | 5 | 0 | 0 | tie |
| 2016-05-31 | created | 217 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-05-31 | accepted | 215 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-05-31 | offer_sent | 215 | 0 | 10 | 10 | 10 | 0 | 0 | tie |
| 2016-05-31 | validating | 139 | 0 | 5 | 5 | 5 | 0 | 0 | tie |
| 2016-06-30 | created | 285 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-06-30 | accepted | 280 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-06-30 | offer_sent | 280 | 0 | 9 | 10 | 10 | 1 | 0 | adjusted |
| 2016-06-30 | validating | 185 | 0 | 4 | 5 | 5 | 1 | 0 | adjusted |
| 2016-07-31 | created | 338 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-07-31 | accepted | 336 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-07-31 | offer_sent | 336 | 0 | 9 | 10 | 10 | 1 | 0 | adjusted |
| 2016-07-31 | validating | 215 | 0 | 5 | 5 | 5 | 0 | 0 | tie |
| 2016-08-31 | created | 400 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-08-31 | accepted | 396 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-08-31 | offer_sent | 396 | 0 | 10 | 10 | 10 | 0 | 0 | tie |
| 2016-08-31 | validating | 253 | 0 | 5.5 | 6 | 6 | 0.5 | 0 | adjusted |
| 2016-09-30 | created | 468 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-09-30 | accepted | 467 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-09-30 | offer_sent | 467 | 0 | 10 | 10 | 10 | 0 | 0 | tie |
| 2016-09-30 | validating | 314 | 0 | 6 | 6 | 6 | 0 | 0 | tie |
| 2016-10-31 | created | 535 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-10-31 | accepted | 533 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-10-31 | offer_sent | 532 | 0 | 10 | 10 | 10 | 0 | 0 | tie |
| 2016-10-31 | validating | 364 | 0 | 6 | 6 | 6 | 0 | 0 | tie |
| 2016-11-30 | created | 589 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-11-30 | accepted | 581 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-11-30 | offer_sent | 580 | 0 | 10 | 10 | 10 | 0 | 0 | tie |
| 2016-11-30 | validating | 405 | 0 | 5 | 6 | 6 | 1 | 0 | adjusted |
| 2016-12-31 | created | 651 | 0 | 1 | 1 | 1 | 0 | 0 | tie |
| 2016-12-31 | accepted | 648 | 0 | 0 | 0 | 0 | 0 | 0 | tie |
| 2016-12-31 | offer_sent | 647 | 1 | 10 | 11 | 11 | 1 | 0 | adjusted |
| 2016-12-31 | validating | 444 | 0 | 5 | 5 | 5 | 0 | 0 | tie |
