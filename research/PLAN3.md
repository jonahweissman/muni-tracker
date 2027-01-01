# Round 3: can our own model get better? (written before any result, Dec 31, 2026)

Starting point: version 2's features and settings. Each idea is added to it alone.

## Ideas
Signals, from bus positions saved every 5 minutes (available live too):
- S1 movement: distance covered over the last 5 and 10 minutes, stops passed, minutes since the bus last moved.
- S2 terminal arrival: distance to the trip's first stop now and 5, 10, 15 minutes ago (has it pulled in, or pulled out?).
- S3 live travel times, same route: how slow the latest buses were on the exact stretch between this bus and the stop.
- S4 live travel times, any route on that stretch.
- S5 spacing: gap to the bus ahead and the bus behind by position, and how fast the bus ahead is moving.
- S6 terminal crowd: how many buses of this route are at the first stop now.
Habits, learned out of fold from training days:
- H1 this exact scheduled trip. H2 this stop, by route and time of day. H3 this terminal, by turnaround time and time of day.
- H4 half-hour of day by route; day of the week.
Modeling:
- M1 separate models for trips started and not started. M2 predict error relative to how far away the bus is.
- M3 twice the training rows. M4 average of three differently seeded models. M5 recent days count more.
Placebos, which must fail: P1 pure noise columns. P2 S1's columns shuffled between buses in the same snapshot.

## Rules
1. **Screen:** train Sep 17 - Oct 17, check Oct 18-31. Measure: mean absolute error, compared day by day (14 days).
   Pass: Holm-adjusted p < .05 across all ideas including placebos, AND at least 0.5 s better.
2. **Combine:** put the passing ideas together, still on Oct 18-31; drop any whose removal costs under 0.2 s.
3. **Confirm once:** train Sep 17 - Oct 31, check Nov 1-14, combined model against version 2. Report mean error and
   contract accuracy whatever they are. No changes after looking. (Version 2 was itself chosen on Nov 1-14, which
   favors version 2, not the new model.)
4. Nov 15-30 is not used at all. **December decides**, scored once when 511 publishes it.
5. Ideas not on this list may be explored but are labeled exploratory and need December to count.

Known flaw: the usual-travel-time table uses Sep 15 - Oct 31, so it overlaps the screening days. It is the same for
every model compared there, and does not overlap the confirmation days.

# Second batch (written Dec 31, after the first screen and the delay tracing, before testing these)
The ideas came from looking at Sep 17 - Nov 14, which includes the screening days, so passing here is weaker evidence.
- R1 stall ahead: from 5-minute positions, the largest and number of 2.5+ minute hold-ups other buses had in the last 40 minutes on the stretch this bus must still cover, and minutes since.
- R2 departure habit: how late this scheduled trip usually is at stop 6, and how often 3+ minutes late, from other training days.
- RP placebo: R1 shuffled between buses in the same snapshot.
Same screen and pass mark, added to version 2 + H1 + M1. Holm across all 20 tests so far. These do NOT enter the Nov 1-14
confirmation, which was frozen before them. Only December can confirm them.
