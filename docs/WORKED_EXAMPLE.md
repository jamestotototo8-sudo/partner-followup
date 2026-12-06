# Worked example: one stage, checked by hand

This page takes one stage of the pipeline, "contacted", on the invented demo partners
in `data/demo/`, and works out every pipeline number for it with a pen and the dates
below: the naive conversion and median, then the two corrected versions (matured
cohorts and Kaplan-Meier). Nothing here needs code. If your answers match the tables,
you have understood the whole method; [HOW_IT_WORKS.md](HOW_IT_WORKS.md) sections 8 and
9 explain the ideas in more general terms.

The as-of date is Friday 4 December 2026 and the window is 30 days, the same as the
other demo examples. All partners are invented. `tests/test_worked_example.py` builds
the demo database and checks every number on this page against the code.

## Step 1: the nine stays

Nine demo partners reached "contacted". For each, `data/demo/stages.csv` gives the day
it entered "contacted" and the day of its next stage event, if any. The stay lasts from
one to the other, in calendar days. A partner with no next event by 4 December is
still waiting: its stay is **open**, and we only know its length so far (days from
entering to 4 December).

| Partner | Entered contacted | Next event | Days | Stay |
|---|---|---|---|---|
| Harborview Founders Collective | 2026-10-08 | responded 2026-10-13 | 5 | ended |
| Northgate University Fintech Club | 2026-10-12 | responded 2026-10-15 | 3 | ended |
| Tidepool Media | 2026-10-16 | responded 2026-10-27 | 11 | ended |
| Lumen Coworking | 2026-10-20 | lost 2026-11-17 | 28 | ended |
| Orbit B2B Weekly | 2026-11-02 | responded 2026-11-05 | 3 | ended |
| Kestrel Launch Lab | 2026-11-04 | none | 30 | open |
| Quarry Street Accelerator | 2026-11-19 | none | 15 | open |
| Pinecrest Angel Circle | 2026-11-23 | responded 2026-11-30 | 7 | ended |
| Summit Student Ventures | 2026-11-25 | none | 9 | open |

Lumen's stay ended in "lost", not "responded". For time in stage that still counts as
an ended stay (it left "contacted"); for conversion it counts as not converted.

## Step 2: the naive numbers

**Conversion, contacted to responded.** Nine partners entered "contacted"; five of them
reached "responded" (Harborview, Northgate, Tidepool, Orbit, Pinecrest). Naive
conversion is 5 / 9 = **55.6%**. Kestrel, Quarry Street and Summit count as failures,
although they may still reply.

**Median time in stage.** Take only the six ended stays and sort them:
3, 3, 5, 7, 11, 28. With an even count the median is the average of the two middle
ones: (5 + 7) / 2 = **6 days**. (The mean is 57 / 6 = 9.5 days.) The three open stays
are left out, and they include the two longest waits, 30 and 15 days.

## Step 3: matured-cohort conversion

Only judge partners who have had the full 30 days. 4 December minus 30 days is
4 November, so a partner counts only if it entered "contacted" on or before
4 November. It counts as converted only if it reached "responded" within 30 days of
entering.

| Partner | Entered | Matured (on or before 4 Nov)? | Responded within 30 days? |
|---|---|---|---|
| Harborview | 2026-10-08 | yes | yes, after 5 days |
| Northgate | 2026-10-12 | yes | yes, after 3 days |
| Tidepool | 2026-10-16 | yes | yes, after 11 days |
| Lumen | 2026-10-20 | yes | no, lost |
| Orbit | 2026-11-02 | yes | yes, after 3 days |
| Kestrel | 2026-11-04 | yes, exactly 30 days | no |
| Quarry Street | 2026-11-19 | no | not judged |
| Pinecrest | 2026-11-23 | no | not judged |
| Summit | 2026-11-25 | no | not judged |

Matured conversion is 4 / 6 = **66.7%**. Note that Pinecrest is left out even though
it replied: it is judged on whether it had the full window, not on how it turned out.
Leaving out only the failures would bias the number upwards, which is the mistake this
method avoids.

## Step 4: Kaplan-Meier time in stage

Walk along the days on which something happens to a stay, starting with all nine
stays **at risk** (still in the stage and still watched). On each day:

- if stays **end**, multiply the share still in the stage by
  (at risk minus ended) / at risk;
- if an open stay reaches its length so far, it leaves the at-risk group without
  changing the share: we stop watching it, it did not end;
- the next day's at-risk count is this day's, minus the stays that ended or stopped.

| Day | At risk | Ended | Open, stop watching | Share still in contacted |
|---|---|---|---|---|
| 3 | 9 | 2 (Northgate, Orbit) | 0 | 7/9 = 0.778 |
| 5 | 7 | 1 (Harborview) | 0 | 7/9 x 6/7 = 2/3 = 0.667 |
| 7 | 6 | 1 (Pinecrest) | 0 | 2/3 x 5/6 = 5/9 = 0.556 |
| 9 | 5 | 0 | 1 (Summit) | 5/9 = 0.556 |
| 11 | 4 | 1 (Tidepool) | 0 | 5/9 x 3/4 = 5/12 = 0.417 |
| 15 | 3 | 0 | 1 (Quarry Street) | 5/12 = 0.417 |
| 28 | 2 | 1 (Lumen) | 0 | 5/12 x 1/2 = 5/24 = 0.208 |
| 30 | 1 | 0 | 1 (Kestrel) | 5/24 = 0.208 |

The median is the first day the share falls to one half or below. On day 7 it is
5/9, still above one half; on day 11 it is 5/12, below. So the Kaplan-Meier median is
**11 days**, against the naive **6 days**. Summit dropping out on day 9 is what moves
the answer: it was still at risk on days 3, 5 and 7, so it kept the share up, and
then it is not in the denominator on day 11, so Tidepool's exit counts as 1 in 4
instead of 1 in 5.

## Step 5: what the difference means

| Number | Naive | Corrected | Why they differ |
|---|---|---|---|
| Conversion, contacted to responded | 5 / 9 = 55.6% | 4 / 6 = 66.7% | naive counts three partners still waiting as failures |
| Median days in contacted | 6 | 11 | naive leaves out the three open stays, two of them the longest |

For the person running outreach, the naive numbers say "about half reply, within about
a week". The corrected ones say "two in three reply, and the typical wait is closer to
two weeks", so a five-business-day follow-up rule is on the early side. On nine invented
partners neither number proves anything; the replay on the real loan log
(HOW_IT_WORKS.md section 11) is what tests which method is closer to what later
happened.

## Check it with the code

```
python -m partner_followup seed --db demo.db --replace
python -m partner_followup metrics --db demo.db --as-of 2026-12-04
```

The output has the line `contacted -> responded  9  5  3  55.6%` in the naive table,
`contacted  6  3  6  9.5` in the time-in-stage table, `contacted -> responded  9  6  4
66.7%` in the matured table and `contacted  9  6  3  11` in the Kaplan-Meier table.
Add `--json` to see the survival table above, row by row, under
`censoring_aware.km_time_in_stage`.
