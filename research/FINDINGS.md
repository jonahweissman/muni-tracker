# Where Muni prediction error comes from (Sep 17 - Nov 30, 2026)

Train Sep 17 - Oct 31, validate Nov 1-14, final test Nov 15-30 (opened once, after
freezing: commit 310caa3). Plan and deviations: PLAN.md. Intervals are day-level 95%.

## Result: a better predictor from public data
| | Official | Ours, live feed only | Ours, plus other buses' live arrivals |
|---|---|---|---|
| Contract accuracy, final test | 78.3% | **81.9%** (+3.5, CI 2.7 to 4.4, 15/16 days) | 82.7% (+4.4, CI 3.8 to 5.0, 16/16) |
| Contract accuracy, validation | 77.5% | 82.5% | 82.7% |
| Mean absolute error, final test | 186 s | 170 s | 166 s |

- Fixes 7.9% of predictions, breaks 4.3%. Improves 62 of 66 routes. Still short of 90%.
- Some of the gain is aiming at the contract's lopsided window. A constant shift aimed the
  same way gets 78.9%, so most of it is not. But our plain best guess (median), with no
  aiming, scores 78.1% on the contract, no better than official, with 9% lower mean error.
- Validation gains were larger than test: model selection plus Thanksgiving week and
  lighter late-November traffic. Our median error drifted to -12 s: it needs regular retraining.

## Version 2
Adding what the feed itself shows (each bus's progress over the last 15 minutes, its earlier
departures today, its position, the bus ahead, current speed on the route) and a larger model:

| | Official | Version 1, feed only | Version 2 |
|---|---|---|---|
| Nov 1-14 (model selection) | 77.7% | 82.5% | 83.3%, mean error 194 s to 160 s |
| Nov 15-30 (not clean: already opened for version 1) | 78.4% | 81.9% | 83.7%, CI of gain 4.5 to 5.9, 16/16 days |

- The new signals together cut mean error by 5.0 s on validation days; every group helped a little.
- The plain best guess, with no aiming, now also beats the official predictions on the contract
  measure: 81.2% against 77.7%, and 80.8% against 78.4%.
- Retraining a week later changed almost nothing (0.15 s).
- Correcting by our own last hour of errors does nothing on ordinary days, but adds 0.9 points
  over Thanksgiving weekend (strength chosen on those same days).

## How Cubic's predictions appear to be made (added Dec 31, story.py)
Inferred from the public feed; Cubic has not published its method.
- **Departure:** the later of the timetable and the incoming bus's predicted arrival + 120 s. Matches
  99.99% of 1.24M predictions (within 5 s) for buses still on an earlier trip.
- **Travel time:** a nearly fixed table per trip. Day-to-day SD 2% predicted, 12% actual. Not the
  timetable itself: only 9% of values are within 10 s of it.
- **Moving buses:** position updates, but the same table follows. Buses 5+ min late then take 13%
  longer than predicted, others 5%.
- Rebuilt from these rules for Nov 15-30 with tables from before then: 81% within a minute of Cubic's
  number (69% of predictions could be rebuilt). The rules themselves were found using all the data.

## Accounting for the misses (why.py, Nov 15-30)
Of 21.6 misses per 100 predictions, net: 2.4 (CI 1.7-3.0) go away with our plain best guess, i.e. information
Cubic ignores; 2.9 (CI 2.4-3.3) go away by showing the minute most likely to fit the contract's window;
16.3 remain. As shares: 11%, 13%, 76%. 63% of what remains is trips not yet started.
What remains is mostly specific to each bus. Share of error variance in common with other buses in the same
snapshot, after our model: moving buses 9% (same route and direction) and 2% (other routes); not-started
trips 6% and under 1%. Before our model: 17% and 6%; 15% and 1%. So not widespread traffic or weather. Crowding, signals
and driver behavior are untested guesses. 76% is an upper limit on the unforeseeable part.

## Context: other cities, the floor and the ceiling (peers.py)
- MBTA (Boston) and WMATA (Washington) use the same windows: 0-3 min -60/+60 s, 3-6 -90/+120, 6-12
  -150/+210, 12-30 -240/+360. On it, Sep 18 - Nov 5: Muni 89.1% (stops 7+: 89.6%), Boston 85.4%.
  Washington 89.8% in FY2025, 88.0% in Jul-Dec 2025. Arrival records differ, so this is not a ranking.
- Our lead there depends on binning. Nov 15-30: 92.6% vs 90.1% binned by predicted time, but 92.1% vs
  91.7% binned by actual arrival. On the Transit/Swiftly ETA Accuracy Benchmark our plain median loses
  (79.6% vs 82.1%); aimed at that benchmark it gets 89.4%.
- Floor: the timetable alone scores 62.2% on the contract's rule; Cubic 78.4%, ours 83.7%.
- The contract's windows, not its 60-minute horizon, make it hard: Cubic gets 78.8% even under 30 minutes.

## Correction: departures and travel time matter about equally
511's "observed" times at the first stops are partly Cubic's own rule written back. Late buses
"depart" almost exactly 120 s after arriving far too often, and about 20% of stop-2 arrivals sit in a
spike at the predicted time. The spike fades over the next few stops. So anything here that measures the
actual departure at stop 2 (H3, "departure known") understates departure error and overstates travel error.
Judged at stop 6 instead, for trips not started and stops 14+: accuracy 73% as is, 87% if the time at
stop 6 were known, 88% if travel after it were known. (Stop 2: 78% and 92%.)

## Where the misses are (train days)
| Situation | Predictions | Miss rate | Share of misses |
|---|---|---|---|
| Not started, under 3 min to turn around | 7.5% | 50% | 16% |
| Not started, otherwise, left > 2 min later than predicted | 8.7% | 45% | 17% |
| Not started, left > 1 min early | 1.6% | 35% | 2% |
| Not started, left about when predicted | 43.1% | 14% | 27% |
| Already en route | 39.2% | 22% | 37% |

68% of misses are buses later than predicted.

## Hypotheses (validation days; seconds of mean error removed when that information is added; official 197 s, baseline 191 s)
| Hypothesis | Gain | Holm p | Verdict |
|---|---|---|---|
| H3 actual terminal departure (oracle) | 40.3 | <.001 | Largest by far |
| X2 usual running times (exploratory) | 10.2 | <.001 | Yes |
| H7a route / hour bias | 10.1 | <.001 | Yes |
| H4/5 schedule relationship | 9.9 | <.001 | Yes: too close to the schedule before departure |
| H10 bunching | 5.3 | <.001 | Modest |
| H6 place | 4.1 | <.001 | Modest; stable (split-half r = .81) but cells differ by only ~2 points |
| X1 last bus's running time (exploratory) | 3.2 | <.001 | Modest |
| H8 incoming bus late | 3.1 | <.001 | Small on average, severe when turnaround is tight |
| H7c run (driver proxy) | 1.4 | <.001 | Real but small. Runs are consistent in departure lateness (split-half r = .50) |
| H1b traffic, last 30 min | 1.1 | .04 | Negligible |
| H1a citywide traffic, actual (oracle) | 0.4 | .80 | None detected |
| H7b vehicle | 0.0 | .99 | None detected |
| H9 stale GPS | -0.1 | .62 | None: 99% of reports are <= 15 s old |
| H2 weather | -0.3 | .99 | None detected; only 139 rainy hours in Sep-Nov, so weakly tested |

Local traffic (exploratory, after the citywide null): other buses on the same segments within
20 min explain ~9% of running-time error variance. 86% of en-route error variance is shared by
all stops of the same trip; only ~6% is shared by different routes at the same moment.

## Key facts, recomputed on the final test
| | Train | Validation | Final test |
|---|---|---|---|
| Predictions for trips not started | 61% | 61% | 62% |
| ...whose departure is exactly the timetable's | 84% | 86% | 87% |
| Accuracy, bus still on previous trip | 77% | 78% | 79% |
| ...if its departure had been known | 86% | 86% | 86% |
| Accuracy with < 3 min turnaround | 50% | 52% | 53% |
| Trips slower than predicted, weekdays 2-4 pm | +12% | +10% | +8% |
| ...weekdays 7-8 pm | +12% | +10% | +8% |
| ...weekdays 4-6 pm | +9% | +10% | +4% (CI includes 0) |
| ...weekdays 10 am - 1 pm | +4% | +4% | +3% |

Simple rules on the final test (accuracy after aiming): constant shift 78.9%; running times by
route and hour 79.9%; plus realistic departures 80.1%.

## Caveats
- Observed arrivals come from the same vehicle tracking as the predictions.
- "Departure known" assumes the rest of the trip would have gone the same way.
- No driver IDs exist publicly; a run is a proxy and changes hands.
- One autumn, no real rainy season. December is a clean prospective test once 511 publishes it.
- Exploration scripts are kept as run; paths are absolute to data/research.

## Where buses lose the time (exploratory, Sep 17 - Nov 14 only; explore/where_delay_*.py)
Moving buses, predictions 4+ stops out, late misses of version 2 (Nov 1-14, 28,963 traced stop by stop). "Delay" is time over the usual for that stretch.
- Enough on its own to cause the miss, assigned in this order: wait at the last stop 5%; 2+ minute stalls en route 36%; smaller delays 50%; none of these 9%.
- Last stop: 53% of time in 2+ minute stalls is logged there. In 87% of the 5+ minute ones GPS had the bus within 100 m earlier, typically 10 min before the logged arrival. A recording problem. Last stops are 5% of these predictions and 9% of their misses.
- En route: 0.8% of stop-to-stop hops stall 2+ min, holding 21% of delay. 10% of stop pairs hold 57% of stall time.
- After a bus stalls 2+ min, the next bus there within 40 min stalls about 15% of the time, against 4-5% expected for that place and time on other days. Only 16% of stalls follow another.
- Not covered: trips that have not started, which are most of the remaining misses.

### Trips that had not started (exploratory; where_delay_6 and _7)
Version 2, Nov 1-14, stops 10+. GPS positions are 5 minutes apart, so terminal times are approximate. "Late" means 3+ min behind the timetable at stop 6.
- Late misses: bus reached the terminal late 18%; was there but left late 27%; left about on time but late by stop 6 11%; on time at stop 6, lost it later 31%; ahead at stop 6 5%; no GPS at the terminal 9%.
- Leftover error, within route and direction: 50% moves with lateness at stop 6, 36% with travel time after it (the rest is overlap and unassigned).
- Of buses seen at the terminal a minute or more before their time (Oct 1 - Nov 14), 12% still run 3+ min late at stop 6. The late rate of a scheduled trip repeats: correlation 0.83 between odd and even days. After a 5+ min late previous departure by the same bus: 46%, against 7-9% when that one was under 2 min late. Cable car terminals lead the list.
- Version 2 already sees the bus's last departure and the route's last departure; it did not see the scheduled trip's own history.

### Correcting last-stop arrivals with GPS (where_delay_8)
Arrival moved to the first GPS fix within 100 m when that was 2+ min before the logged time (17% of last-stop rows; conservative, since fixes are 5 min apart).
- Last stop: Cubic 62.3 -> 70.2% in the window, version 2 70.7 -> 72.2%. Most of version 2's lead at last stops came from learning the logging quirk, not from predicting buses better.
- All stops: Cubic 77.8 -> 78.1%, version 2 83.5 -> 83.6%. The overall lead goes from 5.7 to 5.5 points.

### Round 3 screens: 20 tests, 3 of them placebos (train Sep 17 - Oct 17, check Oct 18-31; Holm across all 20)
- Passed: H1 scheduled trip's habits +1.73 s, M1 separate models +0.92, R2 departure habit +0.74 (on top of H1 and M1; not-started trips +1.18), M4 three seeds +0.55, M3 twice the rows +0.54. All 14/14 days.
- Under the 0.5 s bar: S1 movement +0.37, S4 and S3 live travel times +0.34 and +0.22, H4 half-hour +0.32, S2 terminal arrival +0.28, H3 terminal habits +0.27, H2 stop habits +0.07.
- Nothing: R1 stall ahead 0.00, S5 spacing -0.01, S6 terminal crowd -0.01. Worse: M5 recency -0.20, M2 relative error -0.54. Placebos: -0.03, -0.12, -0.12.
- R1 flagged a hold-up ahead on more than half of predictions, so it may be too loose a definition; it was not retuned.
- H1 + M1 + M3 + M4 together: 161.15 -> 157.58 s (official 191.9). R2 is not in the frozen Nov 1-14 confirmation.

### Crowding is in the feed (checked Dec 31, 2026, 6:05 pm, one snapshot; research/check_crowding.py)
511's vehicle positions carry `occupancy_status` for 626 of 628 vehicles; no percentages. Of the 474 on a trip: empty 223, many seats 167, few seats 66, standing room 18. The recorder has not been saving it, so past months have none unless 511's archive includes it (unchecked).

### Round 3 confirmation: passed (run once, Nov 1-14, 954,904 predictions; confirm3.py)
Version 2 + H1 + M1 + M3 + M4, trained Sep 17 - Oct 31, against version 2 and Cubic on the same predictions. Intervals are 95%, by day.
- Mean error: Cubic 194.5 s, version 2 160.4, new 157.1. New minus version 2: -3.25 [-4.17, -2.32], better 13/14 days.
- In the contract window, aimed: 77.7%, 83.3%, 84.0%. New minus version 2: +0.66 [+0.43, +0.90], better 13/14 days.
- Moving buses 84.55 -> 85.21%; not started 82.54 -> 83.23%.
- It expected 84.6% and got 84.0%. Its 5-95% range held 87.0% of arrivals (version 2: 87.4%), not the intended 90%: ranges are slightly too narrow.
- Not shipped. The live model is still version 2. December remains the final test, for this model and for R2.
