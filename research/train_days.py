"""Run live/features.py over each past day and attach outcomes. Usage: train_days.py ref | days"""
import sys, os, time, glob; sys.path.insert(0, "/Users/jonah/code/muni-tracker/live")
import duckdb, features
from concurrent.futures import ProcessPoolExecutor
D = "/Users/jonah/code/muni-tracker/data/research/"; REF = D + "ref.duckdb"; MONTHS = ["2026-09", "2026-10", "2026-11"]
def ref():
    db = duckdb.connect(REF); db.execute(f"SET TimeZone='America/Los_Angeles'; SET memory_limit='6GB'; ATTACH '{D}base.duckdb' AS b (READ_ONLY)")
    obs = [f"{D}research-{m}/obs-{m}.parquet" for m in MONTHS]
    db.execute(f"CREATE OR REPLACE TABLE st AS SELECT trip_id, seq::INT AS seq, mode(stop_id) AS stop_id, mode(sched_arr - {features.midnight('service_date')}) AS sec FROM read_parquet({obs}) WHERE sched_arr IS NOT NULL GROUP BY 1, 2")
    db.execute(f"CREATE OR REPLACE TABLE tr AS SELECT o.trip_id, o.route, o.dir, b.block FROM (SELECT trip_id, any_value(route_id) AS route, any_value(direction_id) AS dir FROM read_parquet({obs}) GROUP BY 1) o LEFT JOIN b.block b USING (trip_id)")
    db.execute("CREATE OR REPLACE TABLE stops AS SELECT * FROM b.stops")
    db.execute("CREATE OR REPLACE TABLE usual AS SELECT route, dir, pstop, stop_id, wkend AS wk, hb, u FROM b.usual"); db.execute("CREATE OR REPLACE TABLE usual_all AS SELECT * FROM b.usual_all")
    print([db.execute(f"select count(*) from {t}").fetchone()[0] for t in ("st", "tr", "stops", "usual")])
def day(d):
    out = f"{D}feat_days/{d}.parquet"
    if os.path.exists(out): return d, 0, 0
    t = time.time(); m = f"{d[:4]}-{d[4:6]}"; db = duckdb.connect()
    db.execute(f"SET TimeZone='America/Los_Angeles'; SET memory_limit='3GB'; SET threads=3; SET temp_directory='{D}tmp'; ATTACH '{REF}' AS r (READ_ONLY)")
    for x in ("st", "tr", "stops", "usual", "usual_all"): db.execute(f"CREATE TEMP VIEW {x} AS SELECT * FROM r.{x}")
    lo = db.execute(f"select epoch(strptime('{d}','%Y%m%d')::TIMESTAMP AT TIME ZONE 'America/Los_Angeles')::BIGINT, epoch((strptime('{d}','%Y%m%d') + INTERVAL 1 DAY)::TIMESTAMP AT TIME ZONE 'America/Los_Angeles')::BIGINT").fetchone()
    db.execute(f"CREATE TEMP TABLE pred AS SELECT poll_ts, trip_id, start_date AS d, vehicle_id AS veh, seq::INT AS seq, any_value(stop_id) AS stop_id, any_value(pred_arr) AS p, any_value(pred_dep) AS pdep FROM '{D}research-{m}/pred-{m}.parquet' WHERE poll_ts >= {lo[0]} AND poll_ts < {lo[1]} GROUP BY ALL")
    db.execute(f"CREATE TEMP TABLE vp AS SELECT poll_ts, vehicle_id AS veh, lat, lon, trip_id AS vt FROM '{D}research-{m}/vp-{m}.parquet' WHERE poll_ts >= {lo[0]} AND poll_ts < {lo[1]}")
    db.execute("CREATE TEMP TABLE out_polls AS SELECT DISTINCT poll_ts FROM pred"); features.build(db, sample=10)
    db.execute(f"""COPY (SELECT '{d}' AS day, f.*, o.o - f.p AS err FROM feat f JOIN (SELECT trip_id, service_date AS d, vehicle_id AS veh, seq, max(obs_arr) AS o
      FROM '{D}research-{m}/obs-{m}.parquet' GROUP BY 1, 2, 3, 4 HAVING count(*) = 1) o USING (trip_id, d, veh, seq) WHERE abs(o.o - f.p) < 21600) TO '{out}' (COMPRESSION zstd)""")
    return d, db.execute("select count(*) from feat").fetchone()[0], round(time.time() - t, 1)
if __name__ == "__main__":
    if sys.argv[1] == "ref": ref(); sys.exit()
    os.makedirs(D + "feat_days", exist_ok=True); ds = sys.argv[2:]
    with ProcessPoolExecutor(3) as ex:
        for r in ex.map(day, ds): print(*r, flush=True)
