"""Do live features equal the training features for the same moments? Usage: test_parity.py SNAPSHOT_DIR TRAIN_PARQUET GTFS_ZIP"""
import sys; import numpy as np; import predict as P; from features import FEATURES
sd, tp, z = sys.argv[1:]; db = P.connect(z); tr = db.execute(f"SELECT * FROM '{tp}'").df(); polls = np.sort(tr.poll_ts.unique()); P.load(db, [sd], P.day_start(int(polls[len(polls) // 2])))
last = db.execute("SELECT max(poll_ts) FROM pred_all").fetchone()[0]; polls = [int(p) for p in polls if p <= last]; polls = polls[len(polls) // 3::9][:5]; bad = 0
for ts in polls:
    f = P.features_at(db, ts); t = tr[tr.poll_ts == ts]; k = ["trip_id", "d", "veh", "seq"]; m = t.merge(f, on=k, suffixes=("", "_l")); print(ts, "train rows", len(t), "matched live", len(m), "route/dir/block equal", (m.route == m.route_l).mean(), (m.dir == m.dir_l).mean(), (m.block == m.block_l).mean())
    for c in FEATURES:
        if c + "_l" not in m: continue
        a, b = m[c].astype(float), m[c + "_l"].astype(float); same = ((a - b).abs() < 1e-3 * (1 + a.abs())) | (a.isna() & b.isna())
        if same.mean() < .999: bad += 1; print(f"   {c:14s} equal {same.mean():.3f}  example train {a[~same].iloc[0]:.2f} live {b[~same].iloc[0]:.2f}")
print("PASS" if not bad else f"{bad} feature-snapshots differ")
