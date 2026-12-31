"""Model selection on Sep 17 - Nov 14 only. Usage: select3.py features|size|fresh"""
import sys, time; sys.path[:0] = ["/Users/jonah/code/muni-tracker/live", "/Users/jonah/code/muni-tracker/research"]
from common import *
from features import FEATURES
from scipy import stats
from sklearn.ensemble import HistGradientBoostingRegressor as GB
def load(lo, hi, pct):
    assert hi <= "20261114" or OPEN, "late November is off limits for model selection"
    db = duckdb.connect(); db.execute("SET memory_limit='4GB'; SET threads=4")
    d = db.execute(f"select * exclude (d, p, stop_id) from '{D}feat_days/*.parquet' where day between '{lo}' and '{hi}' and hash(trip_id, poll_ts, seq, 11) % 100 < {pct}").df()
    d["rd"] = d.route + "_" + d.dir.astype(str); d["rh"] = d.rd + "_" + d.hod.astype(int).astype(str) + "_" + d.wk.astype(str); d["bk"] = d.block.fillna("?") + "_" + d.wk.astype(str)
    d["y"] = d.err.clip(-1800, 2400).astype(float); return d
OPEN = False
TE = [("rd", None), ("rh", "te_rd"), ("bk", "te_rd")]
def encode(tr, *others):
    fold = pd.factorize(tr.day)[0] % 5; enc = {}
    for k, r in TE:
        b = tr.y - (tr[r] if r else 0); g = b.mean()
        def f(i): x = b[i].groupby(tr.loc[i, k]); return (x.sum() + 300 * g) / (x.count() + 300)
        out = pd.Series(g, index=tr.index)
        for q in range(5): out[fold == q] = tr.loc[fold == q, k].map(f(fold != q)).fillna(g)
        tr["te_" + k] = out; enc[k] = (f(fold >= 0), g)
        for o in others: o["te_" + k] = o[k].map(enc[k][0]).fillna(g)
    return enc
ALL = FEATURES + ["te_rd", "te_rh", "te_bk"]
NEW = {"last 15 min of this bus": ["slip_t", "slip_n", "own_slow", "moved"], "speed on route and city now": ["rspeed", "rspeed_n", "cspeed"], "recent departures": ["last_dep_late", "day_dep_late", "day_deps", "l1", "since_dep"],
       "bus ahead": ["fgap", "fsgap", "gapr", "lead_delay", "rlate"], "where it is": ["dist_ns", "dist_1", "dist_t", "notrip", "age"], "incoming trip": ["veh_delay", "inc_undep"]}
def fit(tr, c, it=250, lr=.1, lv=63, msl=200):
    return GB(loss="absolute_error", max_iter=it, learning_rate=lr, max_leaf_nodes=lv, min_samples_leaf=msl, l2_regularization=1, early_stopping=False, random_state=0).fit(tr[c].to_numpy(np.float32), tr.y)
def rep(n, va, e, ref=None):
    b = pd.Series(e).groupby(va.day.values).mean(); s = f"{n:44s} mae {e.mean():6.1f}"
    if ref is not None: g = ref - b; s += f"  better by {g.mean():5.2f}s on {(g>0).sum()}/{len(g)} days p {stats.ttest_1samp(g,0).pvalue:.1e}"
    print(s, flush=True); return b
if __name__ == "__main__":
    t = time.time(); w = sys.argv[1]
    if w == "fresh":
        va = load("20261108", "20261114", 60); old = load("20260917", "20261031", 22); new = load("20260924", "20261107", 22); y = va.err.to_numpy(float); rep("official", va, np.abs(y))
        encode(old, va); r = rep("trained to Oct 31", va, np.abs(y - fit(old, ALL).predict(va[ALL].to_numpy(np.float32)))); encode(new, va); rep("trained to Nov 7, same number of days", va, np.abs(y - fit(new, ALL).predict(va[ALL].to_numpy(np.float32))), r)
    else:
        tr = load("20260917", "20261031", 20 if w == "features" else 45); va = load("20261101", "20261114", 35); encode(tr, va); y = va.err.to_numpy(float); print(len(tr), len(va), round(time.time() - t)); rep("official", va, np.abs(y))
        E = lambda c, **k: np.abs(y - fit(tr, c, **k).predict(va[c].to_numpy(np.float32)))
        if w == "features":
            r = rep("everything", va, E(ALL)); nn = [f for f in ALL if f not in sum(NEW.values(), [])]; rep("none of the new signals", va, E(nn), r)
            for k, v in NEW.items(): rep("without: " + k, va, E([f for f in ALL if f not in v]), r)
        else:
            r = rep("250 trees x 63 leaves", va, E(ALL)); rep("400 x 127", va, E(ALL, it=400, lv=127), r); rep("400 x 255, slower", va, E(ALL, it=400, lv=255, lr=.06, msl=300), r)
    print(round(time.time() - t), "s")
