"""Train the improved predictor on train days. Usage: model.py fit | model.py eval val|TEST_LOCKED"""
import sys, time, pickle; sys.path.insert(0, "/Users/jonah/code/muni-tracker/research")
from common import *
from sklearn.ensemble import HistGradientBoostingRegressor as GB
QS = [.05, .15, .25, .35, .5, .65, .75, .85, .95]; T0 = time.time()
BASEC = "day,veh,block,route,dir,h,err,undep,chain,stops_away,seq,pos,prt,srt,urt,cur_delay,pred_delay,dep_dev,to_sdep,slack,pslack,lead_res,lead_age,lead_late,pgap,sgap,slow30,rslow,hod,dow,lat,lon,poll_ts,trip_id"
def load(f, mod):
    db = duckdb.connect(); db.execute(f"ATTACH '{D}base.duckdb' AS b (READ_ONLY)")
    db.execute(f"CREATE TEMP TABLE x AS SELECT {BASEC} FROM '{D}{f}.parquet' WHERE hash(poll_ts, trip_id, seq, 7) % 1000 < {mod}")
    # the last two departures on this route/direction known by now: how late, how long ago
    db.execute("CREATE TEMP TABLE dep AS SELECT route, dir::INT AS dir, o2, o2 - s2 AS l1, lag(o2 - s2) OVER (PARTITION BY route, dir ORDER BY o2) AS l2 FROM b.trip WHERE o2 IS NOT NULL")
    return db.execute("SELECT x.*, dep.l1, dep.l2, x.poll_ts - dep.o2 AS since_dep FROM x ASOF LEFT JOIN dep ON x.route = dep.route AND x.dir = dep.dir AND x.poll_ts - 60 >= dep.o2").df()
def prep(d):
    d["rd"] = d.route + "_" + d.dir.astype(str); d["wk"] = d.dow.isin([0, 6]).astype(int)
    d["rh"] = d.rd + "_" + d.hod.astype(int).astype(str) + "_" + d.wk.astype(str); d["bk"] = d.block.fillna("?") + "_" + d.wk.astype(str)
    d["prt_srt"] = d.prt - d.srt; d["prt_urt"] = d.prt - d.urt; d["gapr"] = d.pgap / d.sgap.clip(lower=60); d["y"] = d.err.clip(-1800, 2400)
    return d
TE = [("rd", None), ("rh", "te_rd"), ("bk", "te_rd")]
FE = ["h","undep","chain","stops_away","seq","pos","prt","srt","urt","prt_srt","prt_urt","cur_delay","pred_delay","dep_dev","to_sdep","slack","pslack","lead_res","lead_age","lead_late","pgap","sgap","gapr","slow30","rslow","hod","wk","lat","lon","l1","l2","since_dep","te_rd","te_rh","te_bk"]
import os
# FEED=1: only what someone outside SFMTA can compute from the live feed, the timetable and
# past months' archives (no live arrival records from other buses)
FEED = os.environ.get("FEED") == "1"; TAG = "_feed" if FEED else ""
if FEED: FE = [f for f in FE if f not in ("lead_res","lead_age","lead_late","pgap","sgap","gapr","slow30","rslow","l1","l2","since_dep")]
def window(h, qv):
    """Minute to show: maximise the predicted chance of landing in the contract window."""
    n = len(h); arr = np.maximum(h[:, None] + np.sort(qv, axis=1), 0); med = arr[:, QS.index(.5)]
    lo = np.concatenate([[0], QS, [1]]); span = arr[:, -1] - arr[:, 0] + 60
    A = np.column_stack([arr[:, 0] - span * .5, arr, arr[:, -1] + span * .5])
    def cdf(t):
        k = (A <= t[:, None]).sum(1).clip(1, A.shape[1] - 1); i = np.arange(n); a, b = A[i, k - 1], A[i, k]
        return lo[k - 1] + (lo[k] - lo[k - 1]) * np.clip((t - a) / np.maximum(b - a, 1), 0, 1)
    best, val = np.zeros(n), np.full(n, -1.); m0 = np.floor(med / 60)
    for s in range(-7, 4):
        m = np.maximum(m0 + s, 0); e = np.select([m <= 5, m <= 10, m <= 45], [60, 90, 120], 180); l = np.select([m <= 5, m <= 10, m <= 15, m <= 20, m <= 30, m <= 45], [120, 150, 180, 240, 300, 360], 420)
        p = cdf(m * 60 + l) - cdf(m * 60 - e); w = p > val; best[w], val[w] = m[w], p[w]
    return best * 60 + 1, med, val
if __name__ == "__main__":
    if sys.argv[1] == "fit":
        tr = prep(load("train", 420)); enc = {}; fold = tr.day.astype(int).rank(method="dense").astype(int) % 5
        for k, r in TE:
            b = tr.y - (tr[r] if r else 0); g = b.mean(); f = lambda i: ((b[i].groupby(tr.loc[i, k]).sum() + 300 * g) / (b[i].groupby(tr.loc[i, k]).count() + 300))
            out = pd.Series(g, index=tr.index)
            for q in range(5): out[fold == q] = tr.loc[fold == q, k].map(f(fold != q)).fillna(g)
            tr["te_" + k] = out; enc[k] = (f(fold >= 0), g)
        X = tr[FE].to_numpy(np.float32); print(X.shape, round(time.time() - T0), flush=True); ms = {}
        for q in QS:
            ms[q] = GB(loss="quantile", quantile=q, max_iter=220, learning_rate=.12, max_leaf_nodes=95, min_samples_leaf=300, early_stopping=False, random_state=0).fit(X, tr.y); print(q, round(time.time() - T0), flush=True)
            pickle.dump((ms, enc), open(D + f"model{TAG}.pkl", "wb"))
    else:
        ms, enc = pickle.load(open(D + f"model{TAG}.pkl", "rb")); va = prep(load(sys.argv[2], 1000))
        for k, _ in TE: s, g = enc[k]; va["te_" + k] = va[k].map(s).fillna(g)
        X = va[FE].to_numpy(np.float32); qv = np.column_stack([ms[q].predict(X) for q in QS]); h, e = va.h.to_numpy(float), va.err.to_numpy(float)
        show, med, pr = window(h, qv); out = va[["day", "poll_ts", "trip_id", "veh", "seq", "route", "dir", "undep", "chain", "pos", "h", "err"]].copy()
        out["med"], out["show"], out["pwin"] = med, show, pr; out["a0"] = okay(h, e); out["a_med"] = okay(med, h + e - med); out["a1"] = okay(show, h + e - show)
        out["e0"] = e; out["e1"] = h + e - med; out.to_parquet(D + f"pred_{sys.argv[2]}{TAG}.parquet"); print(out[["a0", "a_med", "a1", "pwin"]].mean().round(4).to_dict(), "mae", np.abs(out.e0).mean().round(1), np.abs(out.e1).mean().round(1), round(time.time() - T0))
