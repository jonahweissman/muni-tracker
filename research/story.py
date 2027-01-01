"""Numbers for the dashboard's "What goes wrong" section. Usage: story.py OUT.json

Cubic's rules are inferred from its public predictions. Everything compared with our
model is scored on the same predictions, Nov 15-30. See FINDINGS.md for the caveats.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, HERE + "/../live"]
from common import *
from scipy import stats
from window import aim, spread
db = duckdb.connect(); db.execute("SET threads=6; SET memory_limit='6GB'")
db.execute(f"CREATE VIEW x AS SELECT * FROM read_parquet(['{D}train.parquet','{D}val.parquet','{D}TEST_LOCKED.parquet'])")
one = lambda s: db.execute(s).fetchone(); out = {}

# 1. the departure rule: later of the timetable and the incoming bus plus two minutes
db.execute("CREATE TABLE t AS SELECT poll_ts, trip_id, veh, max(chain) AS ch, any_value(dep_dev) AS dd, any_value(slack) AS slack FROM x WHERE undep=1 GROUP BY 1,2,3")
out["rule_n"], out["rule_fit"] = one("SELECT count(*), 100*avg((abs(dd-greatest(0,120-slack))<=5)::INT) FROM t WHERE ch>0 AND slack IS NOT NULL")
# 2. the running-time table: day-to-day spread for the same trip and stop, predicted and actual
out["sd_pred"], out["sd_act"] = one("""WITH a AS (SELECT trip_id, seq, day, median(prt) p, median(o_rt) o, any_value(srt) s FROM x WHERE undep=1 AND srt BETWEEN 600 AND 1800 AND abs(o_rt-srt)<1800 GROUP BY 1,2,3),
  b AS (SELECT stddev(p/s) sp, stddev(o/s) so FROM a GROUP BY trip_id, seq HAVING count(*)>=10) SELECT 100*median(sp), 100*median(so) FROM b""")
# 3. rebuild Cubic's numbers on Nov 15-30 from tables made before then
db.execute("CREATE TABLE a2 AS SELECT trip_id, seq, median(prt) T FROM x WHERE undep=1 AND seq-stops_away=2 AND day<'20261115' GROUP BY 1,2")
db.execute("CREATE TABLE d2 AS SELECT trip_id, median((h-prt)-(dep_dev+to_sdep)) D2 FROM x WHERE undep=1 AND seq-stops_away=2 AND day<'20261115' GROUP BY 1")
r = one("""SELECT 100*avg((abs(rec-h)<=60)::INT), median(abs(rec-h)), 100*avg((rec IS NOT NULL)::INT), 100*avg((abs(err)<=60)::INT) FILTER (rec IS NOT NULL) FROM (
  SELECT h, err, CASE WHEN undep=0 THEN (h-prt)+b.T-coalesce(a.T,0) WHEN chain>0 THEN to_sdep+greatest(0,120-slack)+D2+b.T ELSE greatest(to_sdep,0)+D2+b.T END rec
  FROM x LEFT JOIN a2 b USING (trip_id,seq) LEFT JOIN a2 a ON a.trip_id=x.trip_id AND a.seq=x.seq-x.stops_away LEFT JOIN d2 ON d2.trip_id=x.trip_id WHERE x.day>='20261115' AND x.stops_away>0)""")
out["copy_in60"], out["copy_med"], out["copy_cover"], out["cubic_in60"] = r
# 4. extra travel time by hour, moving buses, weekdays
out["hours"] = [[int(h), round(v, 1)] for h, v in db.execute("""SELECT floor(hod)::INT, 100*(sum(o_rt)/sum(prt)-1) FROM x WHERE undep=0 AND stops_away>=5 AND abs(o_rt-prt)<1800 AND dow BETWEEN 1 AND 5 AND hod>=5 AND hod<23 GROUP BY 1 ORDER BY 1""").fetchall()]
out["late_slower"] = db.execute("SELECT 100*(sum(o_rt)/sum(prt)-1) FROM x WHERE undep=0 AND stops_away>=5 AND abs(o_rt-prt)<1800 AND cur_delay IS NOT NULL GROUP BY cur_delay>=300 ORDER BY cur_delay>=300").fetchall()
out["late_slower"] = [v[0] for v in out["late_slower"]]

# what if: trips not started, stops 14+. 511's times for the first stops are partly Cubic's own
# predictions (see FINDINGS.md), so "got going" is judged at stop 6, not at departure.
db.execute("CREATE TABLE t6 AS SELECT trip_id, median(prt) T6 FROM x WHERE undep=1 AND seq-stops_away=2 AND seq=6 GROUP BY 1")
db.execute(f"CREATE TABLE o6 AS SELECT trip_id, service_date, vehicle_id AS veh, max(obs_arr) o6 FROM read_parquet('{D}research-2026-*/obs-2026-*.parquet') WHERE seq=6 GROUP BY 1,2,3")
E0, L0 = EARLY.replace("m<", "floor(h/60)<"), LATE.replace("m<", "floor(h/60)<"); w = lambda e: f"100*avg(({e}+h-60*floor(h/60) BETWEEN -({E0}) AND ({L0}))::INT)"
out["whatif"] = list(one(f"SELECT {w('err')}, {w('err-e6')}, {w('e6')} FROM (SELECT err, h, o6-(poll_ts+h-prt+T6) e6 FROM x JOIN o6 USING (trip_id,service_date,veh) JOIN t6 USING (trip_id) WHERE undep=1 AND seq>=14 AND seq-stops_away=2) WHERE abs(e6)<7200"))

# 5. Cubic, simple fixes and our model on identical rows
K = ["poll_ts", "trip_id", "veh", "seq"]
d = db.execute(f"select day,poll_ts,trip_id,veh,seq,h,err from '{D}feat_days/*.parquet' where day between '20261115' and '20261130' and hash(trip_id, poll_ts, seq, 11) % 100 < 60").df()
s = pd.read_parquet(D + "sc_v2_nov14.parquet"); assert (d.h.values == s.h.values).all() and (d.err.values == s.err.values).all()
arr = spread(d.h, s[[f"q{i}" for i in range(9)]].to_numpy()); d["best"] = arr[:, 4]; d["aim"] = aim(arr)[0] * 60
C = "poll_ts,trip_id,veh,seq,day,route,dir,h,err,m,undep,least(chain,1) c1,prt,slack,to_sdep,o_ns_err,hod::int hr,(dow in (0,6))::int wk"
va = db.execute(f"select {C} from '{D}TEST_LOCKED.parquet'").df().merge(d[K + ["h", "err", "best", "aim"]].rename(columns=dict(h="h2", err="err2")), on=K)
va = va[(va.h == va.h2) & (va.err == va.err2)].reset_index(drop=True); print(len(d), "scored,", len(va), "matched")
tr = db.execute(f"select {C} from read_parquet(['{D}train.parquet','{D}val.parquet']) where hash(poll_ts,trip_id,seq,3)%2=0").df()
for q in (tr, va): q["rt"] = np.maximum(q.prt, 0); q["sb"] = pd.cut(q.slack.fillna(9e9) / 60, [-1e9, -10, -5, 0, 3, 6, 12, 1e12], labels=False); q["ob"] = pd.cut(q.to_sdep / 60, [-1e9, -10, -5, -2, 0, 5, 10, 1e9], labels=False)
G = ["route", "dir", "hr", "wk"]; t = tr[(tr.rt > 240) & tr.o_ns_err.notna()].copy(); t["r"] = ((t.err - t.o_ns_err) / t.rt).clip(-1, 2)
rr = t.groupby(G).r.agg(["median", "count"]); rr["v"] = rr["median"] * rr["count"] / (rr["count"] + 200)
run = va.merge(rr["v"].reset_index(), on=G, how="left").v.fillna(0).to_numpy() * va.rt.to_numpy()
u = tr[(tr.undep == 1) & tr.o_ns_err.notna()]; kk = ["c1", "sb", "ob"]; sm = u.groupby(kk).o_ns_err.median().rename("s")
dep = np.where(va.undep == 1, va.merge(sm.reset_index(), on=kk, how="left").s.fillna(0), 0)
def early(h): m = h // 60; return np.maximum(h - np.select([m <= 15, m <= 20, m <= 30], [30, 60, 90], 120) + 30, 0)
h = va.h.to_numpy(float); o = h + va.err.to_numpy(float); ok = lambda p: 100. * okay(p, o - p)
va["a_cubic"], va["a_shift"], va["a_run"], va["a_dep"] = ok(h), ok(early(h)), ok(early(np.maximum(h + run, 0))), ok(early(np.maximum(h + run + dep, 0)))
va["a_best"], va["a_ours"] = ok(va.best.to_numpy()), ok(va.aim.to_numpy())
cols = ["cubic", "shift", "run", "dep", "best", "ours"]; out["ladder"] = {c: va["a_" + c].mean() for c in cols}
g = va.groupby("day")[["a_cubic", "a_ours"]].mean(); x = g.a_ours - g.a_cubic; ci = stats.ttest_1samp(x, 0).confidence_interval()
out["gain"] = dict(mean=x.mean(), lo=ci[0], hi=ci[1], better=int((x > 0).sum()), days=len(x)); out["mae"] = [va.err.abs().mean(), np.abs(o - va.best).mean()]
sl = va.slack.astype(float); sit = np.select([va.undep == 0, va.c1 == 0, sl.isna(), sl < 120, sl < 300], ["moving", "waiting", "unknown", "under2", "2to5"], "over5"); miss = 100 - va.a_cubic
out["situations"] = {k: dict(pred=100 * (sit == k).mean(), miss=100 * miss[sit == k].sum() / miss.sum(), cubic=va.a_cubic[sit == k].mean(), ours=va.a_ours[sit == k].mean(), n=int((sit == k).sum())) for k in np.unique(sit)}
out["n"] = len(va)
rnd = lambda v: {k: rnd(w) for k, w in v.items()} if isinstance(v, dict) else [rnd(w) for w in v] if isinstance(v, list) else v if isinstance(v, int) else round(float(v), 2)
json.dump(rnd(out), open(sys.argv[1], "w"), indent=1); print(json.dumps(rnd(out)))
