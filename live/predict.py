"""Make our predictions from the recorder's snapshots.

    python live/predict.py --snapshots DIR... --timetable gtfs.zip --model model.pkl --out DIR [--at EPOCH ...]

Uses only what had been recorded by the snapshot being predicted from. Writes one
gzipped CSV per snapshot and never rewrites an existing one. Columns ending in _s are
seconds from the snapshot to the arrival; `minutes` is what we would put on the sign.
"""
import argparse, glob, gzip, json, os, pickle, sys, time, zipfile
import duckdb
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from features import build
from window import aim, spread
HERE = os.path.dirname(os.path.abspath(__file__))


def timetable(db, path):
    """Load SFMTA's public GTFS. The live feed adds a service suffix (12104405_M31) to its trip ids."""
    with zipfile.ZipFile(path) as z:
        t = {n: pd.read_csv(z.open(n + ".txt"), dtype=str, skipinitialspace=True) for n in ("trips", "stop_times", "stops")}
    for n, d in t.items():
        d.columns = d.columns.str.strip("\ufeff ")
        if "stop_id" in d: d["stop_id"] = "1" + d.stop_id.str.zfill(4)  # the feed calls stop 6497 "16497"
        db.register("g_" + n, d)
    db.execute("""CREATE TEMP TABLE g_st AS SELECT split_part(trip_id, '_', 1) AS k, stop_sequence::INT AS seq, any_value(stop_id) AS stop_id,
        any_value(split_part(arrival_time, ':', 1)::INT * 3600 + split_part(arrival_time, ':', 2)::INT * 60 + split_part(arrival_time, ':', 3)::INT) AS sec
        FROM g_stop_times GROUP BY 1, 2""")
    db.execute("CREATE TEMP TABLE g_tr AS SELECT split_part(trip_id, '_', 1) AS k, any_value(route_id) AS route, any_value(direction_id) AS dir, any_value(block_id) AS block FROM g_trips GROUP BY 1")
    db.execute("CREATE TEMP TABLE stops AS SELECT stop_id, any_value(stop_lat)::FLOAT AS lat, any_value(stop_lon)::FLOAT AS lon FROM g_stops GROUP BY 1")


def load(db, folders, day_start):
    pred = sorted(f for d in folders for f in glob.glob(f"{d}/*Z.csv.gz")); vp = sorted(f for d in folders for f in glob.glob(f"{d}/*Z-vp.csv.gz"))
    db.execute(f"""CREATE OR REPLACE TEMP TABLE pred_all AS SELECT poll_ts::INT AS poll_ts, trip_id, start_date AS d, vehicle_id AS veh, stop_sequence::INT AS seq,
        any_value(stop_id) AS stop_id, any_value(try_cast(pred_arrival_ts AS INT)) AS p, any_value(try_cast(pred_departure_ts AS INT)) AS pdep
        FROM read_csv({pred}, header=true, all_varchar=true) WHERE poll_ts::INT >= {day_start} GROUP BY ALL""")
    db.execute(f"""CREATE OR REPLACE TEMP TABLE vp_all AS SELECT poll_ts::INT AS poll_ts, vehicle_id AS veh, try_cast(lat AS FLOAT) AS lat, try_cast(lon AS FLOAT) AS lon, trip_id AS vt
        FROM read_csv({vp}, header=true, all_varchar=true) WHERE poll_ts::INT >= {day_start}""")
    db.execute("CREATE OR REPLACE TEMP TABLE st AS SELECT t.trip_id, s.seq, s.stop_id, s.sec FROM (SELECT DISTINCT trip_id FROM pred_all) t JOIN g_st s ON s.k = split_part(t.trip_id, '_', 1)")
    db.execute("CREATE OR REPLACE TEMP TABLE tr AS SELECT t.trip_id, r.route, r.dir, r.block FROM (SELECT DISTINCT trip_id FROM pred_all) t JOIN g_tr r ON r.k = split_part(t.trip_id, '_', 1)")


def connect(timetable_path):
    db = duckdb.connect(); db.execute("SET TimeZone='America/Los_Angeles'"); timetable(db, timetable_path)
    for t in ("usual", "usual_all"): db.execute(f"CREATE TEMP TABLE {t} AS SELECT * FROM '{HERE}/{t}.parquet'")
    return db


def day_start(ts):
    return int(pd.Timestamp(ts, unit="s", tz="America/Los_Angeles").normalize().timestamp())


def features_at(db, ts):
    """Features for snapshot ts, using nothing recorded after it."""
    db.execute(f"CREATE OR REPLACE TEMP TABLE out_polls AS SELECT {ts} AS poll_ts")
    # the model learned from snapshots 15 minutes apart, so step back from this one in 15s
    db.execute(f"CREATE OR REPLACE TEMP TABLE pred AS SELECT * FROM pred_all WHERE poll_ts <= {ts} AND round(({ts} - poll_ts) / 300)::INT % 3 = 0")
    db.execute(f"CREATE OR REPLACE TEMP TABLE vp AS SELECT * FROM vp_all WHERE poll_ts <= {ts}")
    build(db); return db.execute("SELECT * FROM feat ORDER BY trip_id, veh, seq").df()


def quantiles(f, M, qs):
    """Predicted quantiles of (arrival - official prediction), seconds."""
    f = f.copy(); wk = f.wk.astype(int).astype(str); f["rd"] = f.route + "_" + f.dir.astype(str)
    f["rh"] = f.rd + "_" + f.hod.astype(int).astype(str) + "_" + wk; f["bk"] = f.block.fillna("?") + "_" + wk
    for k, (s, g) in M["enc"].items(): f["te_" + k] = f[k].map(s).fillna(g)
    X = f[M["features"]].to_numpy(np.float32); return np.column_stack([M["models"][q].predict(X) for q in qs])


def running_late(db, ts, M):
    """How our own predictions from 30-75 minutes ago are turning out, per second of
    horizon. Catches holidays and other unusual days. A bus is judged once our prediction
    says it was due; one still on its way counts as late so far."""
    r = []
    for back in (1800, 2700, 3600, 4500):
        w = db.execute(f"SELECT arg_min(poll_ts, abs(poll_ts - {ts - back})) FROM pred_all WHERE abs(poll_ts - {ts - back}) < 200").fetchone()[0]
        if w is None: continue
        f = features_at(db, w)
        if f.empty: continue
        f = f.iloc[::5].copy(); f["med"] = np.maximum(f.h + quantiles(f, M, [.5])[:, 0], 0); f["el"] = ts - w; f = f[(f.med > 300) & (f.med < f.el - 300)]
        db.register("due", f[["trip_id", "d", "veh", "seq"]])
        o = db.execute(f"SELECT x.trip_id, x.d, x.veh, x.seq, max_by(a.p, a.poll_ts) - {w} AS o FROM due x JOIN pred_all a USING (trip_id, d, veh, seq) WHERE a.poll_ts <= {ts} AND a.p IS NOT NULL GROUP BY ALL").df()
        f = f.merge(o, on=["trip_id", "d", "veh", "seq"]); r.append((np.minimum(f.o, f.el) - f.med) / f.med)
    r = pd.concat(r) if r else pd.Series(dtype=float)
    return float(np.clip(r.median(), -.3, .3)) if len(r) > 300 else 0.


def score(f, M, late=0.):
    Q = np.sort(quantiles(f, M, M["qs"]), axis=1); med = np.maximum(f.h.to_numpy(float) + Q[:, 4], 0)
    arr = spread(f.h, Q + (.5 * late * med)[:, None]); show, chance = aim(arr)
    return pd.DataFrame(dict(trip_id=f.trip_id, start_date=f.d, vehicle_id=f.veh, stop_sequence=f.seq, official_s=f.h.astype(int),
        minutes=show.astype(int), chance_pct=(100 * chance).round().astype(int), median_s=arr[:, 4].round().astype(int),
        p05_s=arr[:, 0].round().astype(int), p95_s=arr[:, 8].round().astype(int)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--snapshots", nargs="+", required=True); ap.add_argument("--timetable", required=True); ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True); ap.add_argument("--at", nargs="*", type=int, default=[]); a = ap.parse_args(); t0 = time.time()
    M = pickle.load(open(a.model, "rb")); db = connect(a.timetable); newest = 0
    for f in glob.glob(f"{a.snapshots[-1]}/*Z.csv.gz") or glob.glob(f"{a.snapshots[0]}/*Z.csv.gz"):
        newest = max(newest, int(pd.Timestamp(os.path.basename(os.path.dirname(f)) + " " + os.path.basename(f)[:6], tz="UTC").timestamp()))
    load(db, a.snapshots, day_start(newest)); polls = a.at or [db.execute("SELECT max(poll_ts) FROM pred_all").fetchone()[0]]
    for ts in polls:
        utc = pd.Timestamp(ts, unit="s", tz="UTC"); out = f"{a.out}/{utc:%Y-%m-%d}/{utc:%H%M%S}Z.csv.gz"
        if os.path.exists(out): print("already made", out); continue
        late = running_late(db, ts, M); f = features_at(db, ts)
        due = db.execute(f"SELECT count(*) FROM pred_all WHERE poll_ts = {ts} AND seq > 1 AND p > {ts} AND p < {ts} + 3660").fetchone()[0]
        if len(f) < .8 * due: print(f"::warning::only {len(f)} of {due} predictions matched the timetable")
        if f.empty: continue
        os.makedirs(os.path.dirname(out), exist_ok=True); r = score(f, M, late)
        with gzip.open(out + ".tmp", "wt") as g: g.write(f"# {json.dumps(dict(snapshot=ts, made=int(time.time()), model=M.get('name', ''), matched=len(f), due=due, running_late=round(late, 3)))}\n"); r.to_csv(g, index=False)
        os.replace(out + ".tmp", out); print(out, len(r), "of", due, "running late", round(late, 3), "mean chance", r.chance_pct.mean().round(1), f"{time.time()-t0:.0f}s", flush=True)
