"""Muni on the rule Boston and Washington publish, plus a timetable-only floor. Usage: peers.py mbta.csv story.json (updated in place)

mbta.csv: https://www.arcgis.com/sharing/rest/content/items/155ab68df00145cabddfb90377201b0e/data
WMATA: FY2025 annual and FY2026 Q2 Service Excellence Reports; same windows in its May 2026 measure definitions.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, HERE + "/../live"]
from common import *
from scipy import stats
from window import spread, cdf
E, L = np.array([60, 90, 150, 240]), np.array([60, 120, 210, 360])
def city(p, o, by=None):
    """% accurate within 30 minutes; bins by predicted time (MBTA's definition) unless given actual times."""
    k = np.digitize(p if by is None else by, [180, 360, 720, 1800]); q = np.minimum(k, 3); return 100 * ((o - p >= -E[q]) & (o - p <= L[q]))[k < 4].mean()
db = duckdb.connect(); db.execute("SET threads=6"); S = json.load(open(sys.argv[2])); r = {}
c = db.execute(f"select h,err,seq from read_parquet(['{D}train.parquet','{D}val.parquet','{D}TEST_LOCKED.parquet']) where day between '20260918' and '20261105'").df(); h, e = c.h.to_numpy(float), c.err.to_numpy(float); late = (c.seq > 6).to_numpy()
r["muni"], r["muni_stop7"] = city(h, h + e), city(h[late], (h + e)[late]); r["contract_under30"] = 100 * okay(h[h < 1800], e[h < 1800]).mean()
b = pd.read_csv(sys.argv[1]); b = b[(b["mode"] == "bus") & (b.weekly >= "2026-09-25") & (b.weekly <= "2026-11-06")]; r["boston"] = 100 * b.num_accurate_predictions.sum() / b.num_predictions.sum()
r["washington"], r["washington_latest"] = 89.8, 88.0
d = db.execute(f"select day,h,err,pred_delay from '{D}feat_days/*.parquet' where day between '20261115' and '20261130' and hash(trip_id, poll_ts, seq, 11) % 100 < 60").df()
s = pd.read_parquet(D + "sc_v2_nov14.parquet"); assert (d.h.values == s.h.values).all() and (d.err.values == s.err.values).all()
arr = spread(d.h, s[[f"q{i}" for i in range(9)]].to_numpy()); h = d.h.to_numpy(float); o = h + d.err.to_numpy(float); u = arr[:, 4]
r["nov"] = dict(cubic=city(h, o), ours=city(u, o), cubic_actual=city(h, o, o), ours_actual=city(u, o, o))
g = np.array([city(u[i], o[i]) - city(h[i], o[i]) for i in ((d.day == x).to_numpy() for x in sorted(d.day.unique()))]); ci = stats.ttest_1samp(g, 0).confidence_interval(); r["gain"] = [g.mean(), ci[0], ci[1]]
# ETA Accuracy Benchmark (github.com/TransitApp/ETA-Accuracy-Benchmark): bins by actual time, mean of four bins
BE, BL = np.array([30, 60, 60, 90]), np.array([90, 150, 210, 270]); ka = np.digitize(o, [180, 360, 600, 900]); bench = lambda p: 100 * np.mean([((o - p >= -BE[i]) & (o - p <= BL[i]))[ka == i].mean() for i in range(4)])
best, val = u.copy(), np.full(len(u), -1.)
for x in range(-300, 121, 15):
    p = np.maximum(u + x, 0); k = np.minimum(np.digitize(p, [180, 360, 600]), 3); v = cdf(arr, p + BL[k]) - cdf(arr, p - BE[k]); w = v > val; best[w], val[w] = p[w], v[w]
r["bench"] = dict(cubic=bench(h), ours=bench(u), ours_aimed=bench(best))
t = np.maximum(h - d.pred_delay.to_numpy(float), 0)  # a time already past counts as "now"
S["ladder"]["timetable"] = round(float(100 * okay(t, o - t).mean()), 2)
rnd = lambda v: {k: rnd(x) for k, x in v.items()} if isinstance(v, dict) else [rnd(x) for x in v] if isinstance(v, list) else round(float(v), 2)
S["peers"] = rnd(r); json.dump(S, open(sys.argv[2], "w"), indent=1); print(S["peers"], S["ladder"])
