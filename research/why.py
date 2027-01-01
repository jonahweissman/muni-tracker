"""Account for every Cubic miss on Nov 15-30, and ask whether what's left is shared between buses. Usage: why.py story.json (updated in place)"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, HERE + "/../live"]
from common import *
from scipy import stats
from window import spread, aim
db = duckdb.connect(); db.execute("SET threads=6")
d = db.execute(f"select day,poll_ts,trip_id,veh,stops_away,route,dir,undep,h,err from '{D}feat_days/*.parquet' where day between '20261115' and '20261130' and hash(trip_id, poll_ts, seq, 11) % 100 < 60").df()
s = pd.read_parquet(D + "sc_v2_nov14.parquet"); assert (d.h.values == s.h.values).all() and (d.err.values == s.err.values).all()
arr = spread(d.h, s[[f"q{i}" for i in range(9)]].to_numpy()); h = d.h.to_numpy(float); o = h + d.err.to_numpy(float)
for c, p in (("cubic", h), ("best", arr[:, 4]), ("aimed", aim(arr)[0] * 60)): d[c] = 100. * ~okay(p, o - p)
d["r"] = o - arr[:, 4]; m = d[["cubic", "best", "aimed"]].mean(); g = d.groupby("day")[["cubic", "best", "aimed"]].mean()
ci = lambda x: [float(v) for v in stats.ttest_1samp(x, 0).confidence_interval()]
W = dict(misses=m.cubic, known=m.cubic - m.best, odds=m.best - m.aimed, left=m.aimed, known_ci=ci(g.cubic - g.best), odds_ci=ci(g.best - g.aimed),
         left_not_started=100 * d.aimed[d.undep == 1].sum() / d.aimed.sum())
# shared error: covariance between different buses in the same snapshot, over the variance; one value per trip and snapshot
K = ["poll_ts", "trip_id", "veh"]
def pairs(t, k): a = t.groupby(k).x.agg(["sum", "count"]); q = t.assign(q=t.x ** 2).groupby(k).q.sum(); return (a["sum"] ** 2 - q).sum(), (a["count"] * (a["count"] - 1.)).sum()
def shared(f, c):
    t = d[f].assign(x=d[c].clip(-1800, 1800)).groupby(K + ["route", "dir", "day"]).x.mean().reset_index(); t["x"] -= t.x.mean(); v = (t.x ** 2).mean()
    a, b, z = pairs(t, ["poll_ts", "route", "dir"]), pairs(t, ["poll_ts"]), pairs(t, ["poll_ts", "route"]); return [100 * a[0] / a[1] / v, 100 * (b[0] - z[0]) / (b[1] - z[1]) / v]
mv, ns = (d.undep == 0) & d.stops_away.between(8, 20), (d.undep == 1) & d.stops_away.between(0, 12)
W["shared"] = {n: dict(cubic=shared(f, "err"), ours=shared(f, "r")) for n, f in (("moving", mv), ("not_started", ns))}
# seconds of average error removed by each factor alone, of 191 s (Nov 1-14, ladder.csv; FINDINGS.md)
W["factors"] = [[n, 100 * v / 191] for n, v in (("How long that trip usually takes", 10.2), ("How close the prediction sticks to the timetable", 9.9), ("Buses bunching up", 5.3), ("Which part of the city the stop is in", 4.1), ("The bus’s previous trip running late", 3.1), ("The driver’s shift", 1.4), ("Traffic on the route in the last 30 minutes", 1.1), ("Citywide traffic", 0.4), ("The particular vehicle", 0), ("Old location reports", 0), ("Weather", 0))]
rnd = lambda v: {k: rnd(x) for k, x in v.items()} if isinstance(v, dict) else [rnd(x) for x in v] if isinstance(v, (list, tuple)) else v if isinstance(v, str) else round(float(v), 2)
S = json.load(open(sys.argv[1])); S["why"] = rnd(W); json.dump(S, open(sys.argv[1], "w"), indent=1, ensure_ascii=False); print(S["why"])
