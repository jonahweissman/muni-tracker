"""Accuracy by route, Cubic and our model on the same predictions, Nov 15-30. Usage: routes.py story.json (updated in place)"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE + "/../live", HERE]
from common import *
from scipy import stats
from window import spread, aim
db = duckdb.connect(); db.execute("SET threads=3; SET memory_limit='4GB'")
d = db.execute(f"select day,route,h,err from '{D}feat_days/*.parquet' where day between '20261115' and '20261130' and hash(trip_id, poll_ts, seq, 11) % 100 < 60").df()
s = pd.read_parquet(D + "sc_v2_nov14.parquet"); assert len(d) == len(s) and (d.h.values == s.h.values).all() and (d.err.values == s.err.values).all()
h = d.h.to_numpy(float); o = h + d.err.to_numpy(float); m = aim(spread(h, s[[f"q{i}" for i in range(9)]].to_numpy()))[0] * 60
d["c"], d["u"] = 100. * okay(h, o - h), 100. * okay(m, o - m); print("all", round(d.c.mean(), 2), round(d.u.mean(), 2))
g = d.groupby("route").agg(n=("c", "size"), days=("day", "nunique"), c=("c", "mean"), u=("u", "mean")); g = g[(g.n >= 3000) & (g.days >= 8)]; g["gain"] = g.u - g.c; g["cut"] = 100 * g.gain / (100 - g.c)
t = d.groupby(["route", "day"])[["c", "u"]].mean(); t = (t.u - t.c).unstack(0)[g.index]; g["p"] = [stats.ttest_1samp(t[r].dropna(), 0).pvalue for r in g.index]; k = g.p.rank(method="first"); g["ph"] = (g.p * (len(g) - k + 1)).clip(upper=1)
print(g.sort_values("c").round(3).to_string()); print("better on", (g.gain > 0).sum(), "of", len(g), "| Holm significant", ((g.ph < .05) & (g.gain > 0)).sum()); w = g.sort_values("c")
for q, x in (("worst 10", w[:10]), ("middle", w[10:-10]), ("best 10", w[-10:])): print(q, "mean accuracy", x.c.mean().round(1), x.u.mean().round(1), "gain", x.gain.mean().round(1), "share of misses removed", x.cut.mean().round(0), "median", x.cut.median().round(0))
cc = w.index.isin(["CA", "PH", "PM"]); print("corr with Cubic accuracy: gain", np.corrcoef(w.c, w.gain)[0, 1].round(2), "cut", np.corrcoef(w.c, w.cut)[0, 1].round(2), "| no cable cars", np.corrcoef(w.c[~cc], w.gain[~cc])[0, 1].round(2), np.corrcoef(w.c[~cc], w.cut[~cc])[0, 1].round(2))
S = json.load(open(sys.argv[1])); S["routes"] = {r: [int(x.n), round(float(x.c), 2), round(float(x.u), 2)] for r, x in g.iterrows()}; S["route_sum"] = dict(better=int((g.gain > 0).sum()), n=len(g), worst10=round(float(w[:10].gain.mean()), 1), best10=round(float(w[-10:].gain.mean()), 1), cut_worst=round(float(w[:10].cut.mean())), cut_best=round(float(w[-10:].cut.mean())))
json.dump(S, open(sys.argv[1], "w"), indent=1, ensure_ascii=False)
