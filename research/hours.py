"""Extra travel time by hour, Cubic and our model on the same November trips. Usage: hours.py story.json (updated in place)

Weekday buses already moving, stops 5+ away. Travel time runs from the bus's predicted time at its next stop, so both are
judged from the same starting point. Each half of November uses a model trained only on earlier days.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, HERE + "/../live"]
from common import *
from scipy import stats
from window import spread
db = duckdb.connect(); db.execute("SET threads=6"); P = []
for lo, hi, f in (("20261101", "20261114", "sc_v2_oct"), ("20261115", "20261130", "sc_v2_nov14")):
    d = db.execute(f"select day,h,err,prt,undep,stops_away,hod,wk from '{D}feat_days/*.parquet' where day between '{lo}' and '{hi}' and hash(trip_id, poll_ts, seq, 11) % 100 < 60").df()
    s = pd.read_parquet(D + f + ".parquet"); assert len(d) == len(s) and (d.h.values == s.h.values).all() and (d.err.values == s.err.values).all()
    d["med"] = spread(d.h, s[[f"q{i}" for i in range(9)]].to_numpy())[:, 4]; P.append(d)
d = pd.concat(P); d = d[(d.undep == 0) & (d.stops_away >= 5) & (d.wk == 0) & (d.err.abs() < 1800) & d.hod.between(5, 22.999)].copy()
d["hr"] = d.hod.astype(int); d["cub"] = d.prt; d["our"] = d.med - (d.h - d.prt); d["act"] = d.prt + d.err
g = d.groupby("hr")[["cub", "our", "act"]].sum(); c, u = 100 * (g.act / g.cub - 1), 100 * (g.act / g.our - 1)
q = d.groupby(["hr", "day"])[["cub", "our", "act"]].sum().reset_index(); q["c"], q["u"] = 100 * (q.act / q.cub - 1), 100 * (q.act / q.our - 1)
for x in g.index:
    z = q[q.hr == x]; w = stats.ttest_1samp(z.u, 0).confidence_interval(); print(x, round(c[x], 1), round(u[x], 1), "ours day CI", np.round(w, 1), "mean abs err", round(d[d.hr == x].err.abs().mean()), round((d.act - d.our)[d.hr == x].abs().mean()), "median err", round(d.err[d.hr == x].median()), round((d.act - d.our)[d.hr == x].median()))
S = json.load(open(sys.argv[1])); S["hours"] = [[int(x), round(float(c[x]), 1), round(float(u[x]), 1), round(float(d.err[d.hr == x].abs().mean())), round(float((d.act - d.our)[d.hr == x].abs().mean()))] for x in g.index]
S["hours_all"] = [round(float(100 * (g.act.sum() / g[k].sum() - 1)), 1) for k in ("cub", "our")]; print(S["hours_all"], d.day.nunique(), len(d)); json.dump(S, open(sys.argv[1], "w"), indent=1, ensure_ascii=False)
