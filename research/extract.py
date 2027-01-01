# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.0"]
# ///
"""Pack one month of snapshots + the 511 archive into small parquet files for
offline research. Usage: uv run research/extract.py plan|pack YYYY-MM

Predictions: one snapshot in three (every 15 min), with the offset rotating by
day so samples never lock onto a 15-minute headway. Vehicle positions: all.
"""
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
step, month = sys.argv[1:]
first = date.fromisoformat(month + "-01")
days, d = [], first
while d.strftime("%Y-%m") == month:
    days.append(d)
    d += timedelta(days=1)
days.append(d)  # last Pacific evening


def keep(day: date, name: str) -> bool:
    if name.endswith("-vp.csv.gz"):
        return True
    slot = (int(name[:2]) * 60 + int(name[2:4])) // 5
    return (slot + day.toordinal()) % 3 == 0


if step == "plan":
    for day in days:
        out = subprocess.run(["git", "ls-tree", "--name-only", "HEAD", f"snapshots/{day}/"],
                             capture_output=True, text=True, check=True, cwd=ROOT).stdout
        for f in out.split():
            if keep(day, f.rsplit("/", 1)[1]):
                print("/" + f)
    sys.exit()

import duckdb

so = ROOT / "data" / "historic" / f"SF-{month}-so"
out = ROOT / "out"
out.mkdir(exist_ok=True)
db = duckdb.connect(str(ROOT / "tmp.duckdb"))
db.execute("SET preserve_insertion_order=false; SET TimeZone='America/Los_Angeles'")


def ts(col):  # GTFS time -> epoch, counted from noon minus 12 h
    return f"""CASE WHEN coalesce({col}, '') <> '' THEN
        epoch((strptime(service_date, '%Y%m%d')::TIMESTAMP + INTERVAL 12 HOUR)
              AT TIME ZONE 'America/Los_Angeles')::BIGINT - 43200
        + split_part({col}, ':', 1)::INT * 3600 + split_part({col}, ':', 2)::INT * 60
        + split_part({col}, ':', 3)::INT END"""


head = (so / "stop_observations.txt").open().readline().strip()
print("archive columns:", head)
db.execute(f"""COPY (
    SELECT split_part(trip_id, ':', 2) AS trip_id, service_date, route_id[4:] AS route_id,
           stop_sequence::SMALLINT AS seq, to_stop_id AS stop_id, vehicle_id, direction_id,
           schedule_relationship, try_cast(uncertainty AS INT) AS uncertainty,
           try_cast(dwell_time_secs AS INT) AS dwell_s,
           {ts('scheduled_arrival_time')} AS sched_arr, {ts('scheduled_departure_time')} AS sched_dep,
           {ts('observed_arrival_time')} AS obs_arr, {ts('observed_departure_time')} AS obs_dep
    FROM read_csv('{so}/stop_observations.txt', header=true, all_varchar=true)
    WHERE route_id LIKE 'SF:%' ORDER BY service_date, trip_id, seq
) TO '{out}/obs-{month}.parquet' (COMPRESSION zstd)""")
for name in ("trips", "stops", "shapes", "routes", "calendar_dates", "calendar"):
    p = so / f"{name}.txt"
    if p.exists():
        cols = p.open().readline()
        where = "WHERE trip_id LIKE 'SF:%'" if name == "trips" else ("WHERE route_id LIKE 'SF:%'" if name == "routes" else "")
        db.execute(f"COPY (SELECT * FROM read_csv('{p}', header=true, all_varchar=true) {where}) TO '{out}/{name}-{month}.parquet' (COMPRESSION zstd)")

files = sorted((ROOT / "snapshots").glob("*/*.csv.gz"))
pred = [str(f) for f in files if not f.name.endswith("-vp.csv.gz")]
vp = [str(f) for f in files if f.name.endswith("-vp.csv.gz")]
print(len(pred), "prediction snapshots;", len(vp), "position snapshots")
db.execute("""CREATE TABLE pred (poll_ts INT, trip_id VARCHAR, start_date VARCHAR, route_id VARCHAR,
    vehicle_id VARCHAR, seq SMALLINT, stop_id VARCHAR, pred_arr INT, pred_dep INT)""")
for i in range(0, len(pred), 150):
    db.execute(f"""INSERT INTO pred SELECT poll_ts, trip_id, start_date, route_id, vehicle_id,
        stop_sequence, stop_id, nullif(pred_arrival_ts, ''), nullif(pred_departure_ts, '')
        FROM read_csv({pred[i:i+150]}, header=true, all_varchar=true)""")
db.execute(f"COPY (SELECT * FROM pred ORDER BY poll_ts, trip_id, seq) TO '{out}/pred-{month}.parquet' (COMPRESSION zstd)")
db.execute("""CREATE TABLE vp (poll_ts INT, trip_id VARCHAR, start_date VARCHAR, route_id VARCHAR, vehicle_id VARCHAR,
    lat FLOAT, lon FLOAT, stop_id VARCHAR, seq SMALLINT, status TINYINT, vehicle_ts INT,
    occupancy TINYINT, speed FLOAT, bearing SMALLINT)""")
# occupancy is saved from 2027-01-01 02:15 UTC, speed and bearing from shortly after; older files read as null
db.execute("CREATE TABLE vcols AS SELECT ''::VARCHAR AS occupancy_status, ''::VARCHAR AS speed, ''::VARCHAR AS bearing LIMIT 0")
for i in range(0, len(vp), 500):
    db.execute(f"""INSERT INTO vp SELECT poll_ts, trip_id, start_date, route_id, vehicle_id,
        nullif(lat,''), nullif(lon,''), stop_id, nullif(current_stop_sequence,''), nullif(current_status,''), nullif(vehicle_ts,''),
        nullif(occupancy_status,''), nullif(speed,''), nullif(bearing,'')
        FROM (SELECT * FROM vcols UNION ALL BY NAME SELECT * FROM read_csv({vp[i:i+500]}, header=true, all_varchar=true, union_by_name=true))""")
db.execute(f"COPY (SELECT * FROM vp ORDER BY vehicle_id, poll_ts) TO '{out}/vp-{month}.parquet' (COMPRESSION zstd)")
for f in sorted(out.iterdir()):
    n = db.execute(f"SELECT count(*) FROM '{f}'").fetchone()[0]
    print(f"{f.name}: {n:,} rows, {f.stat().st_size / 1e6:.1f} MB")
