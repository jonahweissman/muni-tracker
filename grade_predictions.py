# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.0"]
# ///
"""Grade our GTFS-RT prediction snapshots against 511 observed arrivals, using
the SFMTA-Cubic contract's accuracy metrics (Appendix F, Table F-1):

  1.3 General Prediction Accuracy Rate   (>= 90% final requirement)
  1.6 Overestimated Prediction Rate      (<= 1.75%)

Usage: uv run grade_predictions.py 2026-08 [2026-09 ...]
Reads  snapshots/YYYY-MM-DD/HHMMSSZ.csv.gz (UTC) and
       data/historic/SF-<month>-so/stop_observations.txt
Writes docs/data/grades-<month>.csv: counts per Pacific day x route x horizon.
       docs/data/positions-<month>.csv: the same counts per route x horizon x tenth
       of the trip (0 = first tenth of its stops, 9 = last), matched predictions only
Counts, not rates, so any grouping can be pooled the way the contract does it
(accurate predictions / all predictions).

A prediction is a whole number of minutes M and is accurate if the vehicle
arrives between M*60 - early and M*60 + late seconds after the prediction was
generated, bounds inclusive (Appendix A, def. 6). We take M = floor(seconds
ahead / 60), an assumed display convention, and poll_ts as generation time.

Join: archive trip_id = 'SF:' || live trip_id || ':' || service_date. Owl trips
get a different service_date in the archive than the feed's start_date, so join
on trip_id + stop_sequence and keep the observation within 12 h. First-stop
observations are partly schedule echoes, so stop_sequence 1 is excluded (which
is also why metric 1.4, terminal departures, can't be graded from this data).
"""
import sys
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb

HERE = Path(__file__).parent
OUT = HERE / "docs" / "data"
TZ = ZoneInfo("America/Los_Angeles")
# (last whole minute in bucket, early s, late s)
WINDOWS = [(5, 60, 120), (10, 90, 150), (15, 120, 180), (20, 120, 240),
           (30, 120, 300), (45, 120, 360), (60, 180, 420)]
# (first minute, last minute, seconds early beyond which it is "overestimated")
OVERESTIMATED = [(10, 15, 420), (16, 20, 600), (21, 30, 720),
                 (31, 45, 900), (46, 60, 1080)]


def window_case(pick) -> str:
    s, lo = "CASE ", 0
    for hi, early, late in WINDOWS:
        s += f"WHEN pred_min BETWEEN {lo} AND {hi} THEN {pick(lo, hi, early, late)} "
        lo = hi + 1
    return s + "END"


HORIZON = window_case(lambda lo, hi, e, l: f"'{lo:02d}-{hi:02d}'")
EARLY = window_case(lambda lo, hi, e, l: e)
LATE = window_case(lambda lo, hi, e, l: l)
OVER = "CASE " + " ".join(
    f"WHEN pred_min BETWEEN {a} AND {b} THEN err_s < -{t}" for a, b, t in OVERESTIMATED
) + " ELSE false END"


def month_days(month: str) -> list[date]:
    d = date.fromisoformat(month + "-01")
    days = []
    while d.strftime("%Y-%m") == month:
        days.append(d)
        d += timedelta(days=1)
    return days


def snapshots_for(day: date) -> tuple[list[str], int, int]:
    """Prediction snapshots polled during one Pacific day, plus its bounds."""
    lo = int(datetime.combine(day, time(), TZ).timestamp())
    hi = int(datetime.combine(day + timedelta(days=1), time(), TZ).timestamp())
    files = []
    for utc_day in (day, day + timedelta(days=1)):
        for p in sorted((HERE / "snapshots" / utc_day.isoformat()).glob("*Z.csv.gz")):
            stamp = datetime.strptime(f"{utc_day} {p.name[:6]} +0000", "%Y-%m-%d %H%M%S %z")
            if lo <= stamp.timestamp() < hi:
                files.append(str(p))
    return files, lo, hi


def load_observations(db, path: Path) -> None:
    db.execute(f"""
        CREATE OR REPLACE TABLE obs AS
        SELECT DISTINCT split_part(trip_id, ':', 2) AS trip_id,
               stop_sequence::BIGINT AS stop_sequence,
               -- GTFS times count from noon minus 12 h, not midnight; the two
               -- differ by an hour on the days the clocks change
               epoch((strptime(service_date, '%Y%m%d')::TIMESTAMP + INTERVAL 12 HOUR)
                     AT TIME ZONE 'America/Los_Angeles')::BIGINT - 43200
                 + split_part(observed_arrival_time, ':', 1)::INT * 3600
                 + split_part(observed_arrival_time, ':', 2)::INT * 60
                 + split_part(observed_arrival_time, ':', 3)::INT AS obs_ts
        FROM read_csv('{path}', header=true, all_varchar=true)
        WHERE route_id LIKE 'SF:%' AND stop_sequence::BIGINT > 1
          AND coalesce(observed_arrival_time, '') <> ''
    """)
    # Trip length in stops, from every archive row, observed or not.
    db.execute(f"""
        CREATE OR REPLACE TABLE trips AS
        SELECT split_part(trip_id, ':', 2) AS trip_id, max(stop_sequence::BIGINT) AS last_seq
        FROM read_csv('{path}', header=true, all_varchar=true)
        WHERE route_id LIKE 'SF:%' GROUP BY 1
    """)
    if not db.execute("SELECT count(*) FROM obs").fetchone()[0]:
        sys.exit(f"{path}: no Muni observations found")


def grade_day(db, day: date) -> int:
    files, lo, hi = snapshots_for(day)
    if not files:
        return 0
    db.execute(f"""
        CREATE OR REPLACE TEMP TABLE pred AS
        SELECT row_number() OVER () AS id, poll_ts::BIGINT AS poll_ts, trip_id, route_id,
               stop_sequence::BIGINT AS stop_sequence,
               pred_arrival_ts::BIGINT AS pred_arrival_ts,
               (pred_arrival_ts::BIGINT - poll_ts::BIGINT) // 60 AS pred_min
        FROM read_csv({files}, header=true, all_varchar=true)
        WHERE coalesce(pred_arrival_ts, '') <> '' AND stop_sequence::BIGINT > 1
          AND pred_arrival_ts::BIGINT > poll_ts::BIGINT
          AND (pred_arrival_ts::BIGINT - poll_ts::BIGINT) // 60 <= 60
    """)
    db.execute(f"""
        CREATE OR REPLACE TEMP TABLE graded AS
        WITH near AS (
            SELECT * FROM obs WHERE obs_ts BETWEEN {lo - 43200} AND {hi + 50400}
        ), matched AS (
            SELECT p.id, arg_min(o.obs_ts, abs(o.obs_ts - p.pred_arrival_ts)) AS obs_ts
            FROM pred p JOIN near o USING (trip_id, stop_sequence)
            WHERE abs(o.obs_ts - p.pred_arrival_ts) < 43200
            GROUP BY p.id
        )
        SELECT p.route_id, p.pred_min, m.obs_ts IS NOT NULL AS ok,
               m.obs_ts - (p.poll_ts + 60 * p.pred_min) AS err_s,
               least(9, 10 * (p.stop_sequence - 1) // (t.last_seq - 1)) AS tenth
        FROM pred p LEFT JOIN matched m USING (id) LEFT JOIN trips t USING (trip_id)
    """)
    db.execute(f"""
        INSERT INTO grades
        SELECT '{day}', {len(files)}, route_id, {HORIZON}, count(*),
               count(*) FILTER (ok),
               count(*) FILTER (err_s BETWEEN -({EARLY}) AND ({LATE})),
               count(*) FILTER (err_s < -({EARLY})),
               count(*) FILTER (err_s > ({LATE})),
               count(*) FILTER ({OVER})
        FROM graded GROUP BY ALL
    """)
    db.execute(f"""
        INSERT INTO positions
        SELECT route_id, {HORIZON}, tenth, count(*),
               count(*) FILTER (err_s BETWEEN -({EARLY}) AND ({LATE})),
               count(*) FILTER (err_s < -({EARLY})),
               count(*) FILTER (err_s > ({LATE}))
        FROM graded WHERE ok GROUP BY ALL
    """)
    return len(files)


def grade_month(month: str) -> None:
    obs = HERE / "data" / "historic" / f"SF-{month}-so" / "stop_observations.txt"
    if not obs.exists():
        sys.exit(f"{month}: {obs} not found; run fetch_historic.py {month} first")
    with tempfile.TemporaryDirectory() as tmp:  # on disk so it can spill past RAM
        db = duckdb.connect(str(Path(tmp) / "grade.duckdb"))
        db.execute("SET TimeZone='America/Los_Angeles'")
        db.execute("SET preserve_insertion_order=false")
        db.execute("""CREATE TABLE grades (day VARCHAR, snapshots INT, route VARCHAR,
            horizon VARCHAR, predictions BIGINT, matched BIGINT, accurate BIGINT,
            early BIGINT, late BIGINT, overestimated BIGINT)""")
        db.execute("""CREATE TABLE positions (route VARCHAR, horizon VARCHAR, tenth INT,
            matched BIGINT, accurate BIGINT, early BIGINT, late BIGINT)""")
        load_observations(db, obs)
        for day in month_days(month):
            print(f"{day}: {grade_day(db, day)} snapshots", flush=True)
        n, matched, accurate, over = db.execute(
            "SELECT sum(predictions), sum(matched), sum(accurate), sum(overestimated) FROM grades"
        ).fetchone()
        if not n:
            sys.exit(f"{month}: no snapshots found")
        # A broken join must not be published as a score. Normal is 97-99%.
        if matched / n < 0.9:
            sys.exit(f"{month}: only {matched / n:.1%} of predictions matched an arrival; not writing")
        OUT.mkdir(parents=True, exist_ok=True)
        out = OUT / f"grades-{month}.csv"
        db.execute(f"COPY (SELECT * FROM grades ORDER BY day, route, horizon) TO '{out}' (HEADER)")
        db.execute(f"""COPY (
            SELECT route, horizon, tenth, sum(matched)::BIGINT AS matched,
                   sum(accurate)::BIGINT AS accurate, sum(early)::BIGINT AS early,
                   sum(late)::BIGINT AS late
            FROM positions GROUP BY ALL ORDER BY ALL
        ) TO '{OUT / f"positions-{month}.csv"}' (HEADER)""")
        print(f"{month}: {n:,} predictions, {matched / n:.1%} matched, "
              f"{accurate / matched:.1%} accurate, {over / matched:.2%} overestimated -> {out}")


if __name__ == "__main__":
    for m in sys.argv[1:] or sys.exit("usage: grade_predictions.py YYYY-MM ..."):
        grade_month(m)
