# Live arrival predictions

Every 30 minutes `live-predictions.yml` reads the recorder's newest snapshot and
commits our own prediction for every Muni arrival due in the next hour to
`predictions/YYYY-MM-DD/HHMMSSZ.csv.gz` (UTC), before the buses arrive. Files are never
rewritten, so the commit history shows what we said and when. An experiment, not
affiliated with SFMTA, and not something to catch a bus by.

First line of each file: `snapshot` (when the feed was recorded), `made` (when we
predicted), `running_late` (see below). Then one row per arrival:

| Column | Meaning |
|---|---|
| `trip_id, start_date, vehicle_id, stop_sequence` | which arrival |
| `official_s` | the official prediction, seconds after the snapshot |
| `minutes` | **our committed prediction**: the minute most likely to land in the SFMTA contract's accuracy window |
| `chance_pct` | our estimate of that chance |
| `median_s, p05_s, p95_s` | our plain best guess and 90% range, seconds after the snapshot |

## How it works
Gradient-boosted trees predict nine quantiles of (actual arrival - official prediction) from the
official prediction, the timetable, past running times, and what the feed shows now: each bus's
progress over the last 15 minutes, its earlier departures today, its position, the bus ahead,
and how fast its route is moving. `running_late` then shifts everything by half of how
wrong our own predictions from 30-75 minutes ago are turning out, for holidays and odd days.
`features.py` is shared by training and live use; `test_parity.py` checks they agree.

## Scoring, fixed on 2026-12-31 before any live arrival could be scored
- `score.py`, against 511's observed arrivals, once each month's archive is out.
- Contract accuracy (Appendix F, Table F-1) of `minutes` against the official prediction,
  same arrivals, same moments, skipping arrivals before our file was made.
- Success: the average daily gain is above zero, 95% interval over days.
- Report mean absolute error of `median_s` too: part of the contract gain comes from aiming
  at the window, which is wider on the late side.

## Results so far (offline)
| Days | Official | Ours | Mean error |
|---|---|---|---|
| Nov 1-14, used to choose the model | 77.7% | 83.3% | 194 s to 160 s |
| Nov 15-30, trained through Nov 14; days seen once before | 78.4% | 83.9% | 183 s to 157 s |

The second row includes the half-strength shift, whose strength was chosen partly on those days
(83.7% without it). Our 90% ranges have held about 87% of the time. December, and these live files, are the clean tests.

Weak spots: holidays, and any timetable change that is not yet in SFMTA's public GTFS.
