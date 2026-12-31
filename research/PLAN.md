# Where does Muni prediction error come from? Analysis plan

Committed before the research data was extracted or opened. Known beforehand:
the dashboard results (accuracy by day, route, horizon, tenth of trip, Aug-Nov
2026) and that short predictions are worst near the start of a route.
Departures from this plan get logged at the bottom.

## Data split (by Pacific service day, never by row)
- Explore/train: Sep 17 - Oct 31. All looking around happens here.
- Validate: Nov 1 - 14. Hypothesis tests and model selection.
- Final test: Nov 15 - 30. Opened once, for the frozen model and frozen claims.
  Thanksgiving week is in it; report with and without Nov 26-29.
- December (archive not yet published when written): a second, prospective test.

## Outcomes
- `ok`: accurate under the contract window (whole minutes, floor).
- `err` = observed - predicted arrival in seconds, exact. MAE and median bias.
The contract window is asymmetric, so shifting every prediction can raise `ok`
without better information. Always report MAE beside `ok`, and compare models
with a baseline that only shifts.

## Hypotheses and how each is measured
| | Hypothesis | Measure | Knowable when predicting? |
|---|---|---|---|
| H1 | Traffic | Network slowness: running time / usual for same segment and hour, over other trips. (a) during the predicted interval, (b) in the 30 min before | a no, b yes |
| H2 | Weather | Hourly rain, heat, gusts (Open-Meteo) | roughly |
| H3 | Terminal departures | Not yet departed when predicted; error in predicted departure. Counterfactual: accuracy if the departure had been known | state yes, error no |
| H4 | Ignores the schedule | Weight on the schedule when regressing observed on predicted + scheduled is > 0 | yes |
| H5 | Follows the schedule too closely | That weight is < 0; share of undeparted predictions equal to schedule | yes |
| H6 | Unpredictable places | Stop-cell and segment effects learned in train, tested in validate | yes |
| H7a | Bias by route/direction/hour | Median bias in train predicts bias in validate | yes |
| H7b | Bias by vehicle | Same, within route | yes |
| H7c | Bias by driver | No driver IDs are public. Proxy: block x weekday type (roughly a run). Weak: runs change hands | yes |
| H8 | Incoming bus late | Lateness of the same vehicle's previous trip, for undeparted trips | yes |
| H9 | Stale location | Age of the vehicle's last GPS report | yes |
| H10 | Bunching | Gap to the bus ahead / scheduled gap | yes |

## Inference
- Rows are massively dependent. The unit for uncertainty is the service day:
  day-clustered bootstrap or day-level paired tests.
- One primary test per hypothesis on the validation days, Holm-adjusted over the
  whole family, two-sided 0.05. With 330M rows everything is "significant", so
  effect size decides: points of accuracy and share of misses explained.
- Everything else is labelled exploratory.
- Associations are not causes; where a counterfactual is computed, say what it assumes.

## Better predictions
Correct the official prediction using only features knowable at prediction time.
Ladder: official -> constant shift -> shift by horizon x state -> gradient
boosting. Select on validate; report the final test once, with day-level
paired intervals. Aggregates (usual running times etc.) come from train days only,
and no model may use an arrival that had not happened when the prediction was made.

## Log (written before opening the final test)
- Unit of analysis: a 10% random sample of predictions from every third snapshot.
- Dropped trip-stops with two archive records for the same trip, date and stop.
- H3's "departure error" is the error at stop 2; first-stop times often echo the schedule.
- H1's citywide slowness showed ~nothing. A local version (other buses, same segments,
  +-20 min) was added afterwards: exploratory.
- H9, H2, H7b, H1a: no detectable gain. H1b: significant after Holm on MAE, but trivially small.
- X1 and X2 (last bus's running time, usual running time) were added as exploratory groups.
- Frozen for the test: full model, feed-only model (primary: this is the publishable one),
  rules.py, claims.py. Success = feed-only beats official on contract accuracy, day-level 95% CI above 0.
- Frozen model hashes: full cc6ab1f0a8249bb5, feed-only fca1c069dd34602b

## Version 2 (same day, after the final test had been opened)
- New signals computed only from the feed and timetable (live/features.py), chosen on Sep 17 - Nov 14.
- Nov 15-30 is no longer a clean test. Used once for v2 (83.7% vs 78.4% official) and to choose the
  half-strength self-correction (83.9%). Late November is spent; do not select on it again.
- Rule fixed now: December and the live files decide, scored by live/score.py. The shipped model trains
  on Sep 17 - Nov 30, so December is unseen.
