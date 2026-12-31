"""Transparent fixes, tables from train days only. Usage: rules.py val|TEST_LOCKED"""
import sys; sys.path.insert(0, "/Users/jonah/code/muni-tracker/research"); from common import *
db = duckdb.connect(); C = "poll_ts,trip_id,seq,day,route,dir,h,err,m,undep,least(chain,1) c1,stops_away,prt,urt,slack,to_sdep,dep_dev,o_ns_err,hod::int hr,(dow in (0,6))::int wk"
tr = db.execute(f"select {C} from '{D}train.parquet' where hash(poll_ts,trip_id,seq,3)%2=0").df(); va = db.execute(f"select {C} from '{D}{sys.argv[1]}.parquet'").df()
off = lambda m: np.select([m <= 15, m <= 20, m <= 30], [30, 60, 90], 120)
base = None
def rep(n, c):
    global base; h, e = va.h.to_numpy(), va.err.to_numpy(); h2 = np.maximum(h + c, 0); h3 = np.maximum(h2 - off(h2 // 60) + 30, 0)
    f = pd.DataFrame(dict(d=va.day, mae=np.abs(e - c), acc=100. * okay(h2, h + e - h2), aim=100. * okay(h3, h + e - h3))).groupby("d").mean()
    if base is None: base = f
    print(f"{n:58s} mae {np.abs(e-c).mean():6.1f}  acc {f.acc.mean():5.1f}  aimed {f.aim.mean():5.1f}  days better(mae) {(f.mae<base.mae).sum()}/{len(f)}")
rep("official", np.zeros(len(va)))
g = tr.err.median(); rep("+ one constant shift", np.full(len(va), g))
# running time: median actual/predicted minus one, by route, direction, hour, weekend, per predicted second
for d in (tr, va): d["rt"] = np.where(d.undep == 1, np.maximum(d.prt, 0), np.maximum(d.prt, 0)); d["sb"] = pd.cut(d.slack.fillna(9e9) / 60, [-1e9, -10, -5, 0, 3, 6, 12, 1e12], labels=False); d["ob"] = pd.cut(d.to_sdep / 60, [-1e9, -10, -5, -2, 0, 5, 10, 1e9], labels=False)
K = ["route", "dir", "hr", "wk"]; tr["rte"] = tr.err - tr.o_ns_err; t = tr[(tr.rt > 240) & tr.rte.notna()].copy(); t["r"] = (t.rte / t.rt).clip(-1, 2)
rr = t.groupby(K).r.agg(["median", "count"]); rr["v"] = rr["median"] * rr["count"] / (rr["count"] + 200)
run = va.merge(rr["v"].reset_index(), on=K, how="left").v.fillna(0).to_numpy() * va.rt.to_numpy(); rep("A: running times by route and hour", run)
# departures: median departure error by situation and route
u = tr[(tr.undep == 1) & tr.o_ns_err.notna()]; kk = ["c1", "sb", "ob"]; s = u.groupby(kk).o_ns_err.median().rename("s"); q = u.merge(s.reset_index(), on=kk); q["x"] = q.o_ns_err - q.s
rt = q.groupby(["route", "dir"]).x.agg(["median", "count"]); rt["w"] = rt["median"] * rt["count"] / (rt["count"] + 200)
dep = np.where(va.undep == 1, va.merge(s.reset_index(), on=kk, how="left").s.fillna(0) + va.merge(rt["w"].reset_index(), on=["route", "dir"], how="left").w.fillna(0), 0); rep("B: realistic departures from the terminal", dep)
rep("A + B", run + dep)
