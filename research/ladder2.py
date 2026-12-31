"""Do the bus's own recent behaviour features help? Train Sep 17-Oct 31, check Nov 1-14.
Test days (Nov 15-30) are filtered out at load. Usage: ladder2.py"""
import os, sys, time; os.environ["FEED"] = "1"; sys.path.insert(0, "/Users/jonah/code/muni-tracker/research")
from common import *
import model as M
from scipy import stats
from joblib import Parallel, delayed
from sklearn.ensemble import HistGradientBoostingRegressor as GB
NEW = "slip_t,slip_n,back,last_dep_late,day_dep_late,day_deps,notrip,moved,dist_ns,dist_t"
def load(lo, hi, mod):
    db = duckdb.connect(); db.execute("SET memory_limit='5GB'; SET threads=4")
    c = [x for x in M.BASEC.split(",")]
    have = {r[0] for r in db.execute(f"DESCRIBE SELECT * FROM '{D}f2-2026-10.parquet'").fetchall()}
    miss = [x for x in c if x not in have]; assert not miss, miss
    d = db.execute(f"SELECT {M.BASEC},{NEW} FROM read_parquet('{D}f2-2026-*.parquet') WHERE day::VARCHAR BETWEEN '{lo}' AND '{hi}' AND hash(poll_ts, trip_id, seq, 7) % 1000 < {mod}").df()
    return M.prep(d)
def encode(tr, va):
    fold = tr.day.astype(int).rank(method="dense").astype(int) % 5
    for k, r in M.TE:
        b = tr.y - (tr[r] if r else 0); g = b.mean()
        f = lambda i: (b[i].groupby(tr.loc[i, k]).sum() + 300 * g) / (b[i].groupby(tr.loc[i, k]).count() + 300)
        out = pd.Series(g, index=tr.index)
        for q in range(5): out[fold == q] = tr.loc[fold == q, k].map(f(fold != q)).fillna(g)
        tr["te_" + k] = out; va["te_" + k] = va[k].map(f(fold >= 0)).fillna(g)
G = {"slip (own last 15 min)": ["slip_t", "slip_n", "back"], "own earlier departures today": ["last_dep_late", "day_dep_late", "day_deps"],
     "gps position and movement": ["notrip", "moved", "dist_ns", "dist_t"]}
if __name__ == "__main__":
    t = time.time(); tr = load("20260917", "20261031", 150); va = load("20261101", "20261114", 350); encode(tr, va)
    print(len(tr), len(va), sorted(va.day.unique())[-1], "missing:", tr[NEW.split(",")].isna().mean().round(2).to_dict(), round(time.time() - t), flush=True)
    base = [f for f in M.FE]; sets = {"feed-only base": base, **{"+ " + k: base + v for k, v in G.items()}, "+ all three": base + NEW.split(",")}
    y = va.err.to_numpy(float)
    def run(n, c):
        m = GB(loss="absolute_error", max_iter=250, learning_rate=.1, max_leaf_nodes=63, min_samples_leaf=200, early_stopping=False, random_state=0).fit(tr[c].to_numpy(np.float32), tr.y)
        return n, np.abs(y - m.predict(va[c].to_numpy(np.float32)))
    R = dict(Parallel(n_jobs=2, prefer="threads")(delayed(run)(n, c) for n, c in sets.items()))
    b = pd.Series(R["feed-only base"]).groupby(va.day.values).mean(); print("official mae", np.abs(y).mean().round(1))
    st = np.where(va.undep == 0, "en route", np.where(va.chain == 0, "terminal", "prev trip")); ps = []
    for n, e in R.items():
        g = b - pd.Series(e).groupby(va.day.values).mean(); p = stats.ttest_1samp(g, 0).pvalue if n != "feed-only base" else np.nan
        print(f"{n:34s} mae {e.mean():6.1f} gain {g.mean():5.2f}s days {(g>0).sum()}/14 p {p:.1e} (Bonferroni x4 {min(1,4*p):.1e}) | " + "  ".join(f"{s} {e[st==s].mean():.1f}" for s in np.unique(st)), flush=True)
    print(round(time.time() - t), "s")
