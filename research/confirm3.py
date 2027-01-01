"""The one confirmation from PLAN3.md: version 2 plus H1, M1, M3, M4, trained Sep 17 - Oct 31, checked on Nov 1-14.
Version 2's settings (400 trees, 127 leaves). Usage: confirm3.py fit PCT OUTDIR [trees] | eval OUTDIR"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE + "/../live", HERE]
from common import *
from features import FEATURES
from window import QS, spread, aim
from scipy import stats
from sklearn.ensemble import HistGradientBoostingRegressor as GB
HR = "floor(hod)::INT"; RD = "route||'_'||dir"
KEYS = dict(rd=RD, rh=f"{RD}||'_'||{HR}||'_'||wk", bk="coalesce(block,'?')||'_'||wk", trip="trip_id", trip3="trip_id||'_'||floor(pos*2.999)::INT||'_'||undep")
TE = [("te_rd", "rd", None, 300), ("te_rh", "rh", "te_rd", 300), ("te_bk", "bk", "te_rd", 300), ("t_trip", "trip", "te_rh", 100), ("t_trip3", "trip3", "te_rh", 100)]
COLS = FEATURES + [x[0] for x in TE]
def load(lo, hi, pct):
    assert hi <= "20261114"; db = duckdb.connect(); db.execute("SET memory_limit='4GB'; SET threads=6")
    f = ", ".join(f"{c}::FLOAT AS {c}" for c in FEATURES); k = ", ".join(f"(hash({v}) >> 1)::BIGINT AS k_{n}" for n, v in KEYS.items())
    return db.execute(f"select {f}, {k}, day::INT AS day, err::FLOAT AS err, poll_ts from '{D}feat_days/*.parquet' where day between '{lo}' and '{hi}' and hash(trip_id, poll_ts, seq, 11) % 100 < {pct}").fetchnumpy()
def encode(tr, va):
    days = np.unique(tr["day"]); fold = np.searchsorted(days, tr["day"]) % 5; y = np.clip(tr["err"], -1800, 2400).astype(float)
    for n, k, r, w in TE:
        b = y - (tr[r] if r else 0); g = b.mean(); u, c = np.unique(tr["k_" + k], return_inverse=True); m = len(u); out = np.empty(len(y))
        S, N = np.bincount(c, b, m), np.bincount(c, minlength=m)
        for q in range(5):
            i = fold == q; s, z = S - np.bincount(c[i], b[i], m), N - np.bincount(c[i], minlength=m); t = np.where(z > 0, (s + w * g) / (z + w), g); out[i] = t[c[i]]
        j = np.searchsorted(u, va["k_" + k]).clip(max=m - 1); tr[n] = out; va[n] = np.where(u[j] == va["k_" + k], ((S + w * g) / (N + w))[j], g)
    return y
mat = lambda d: np.column_stack([np.asarray(np.ma.filled(d[c].astype(np.float32), np.nan), np.float32) for c in COLS])
if sys.argv[1] == "fit":
    pct, out = int(sys.argv[2]), sys.argv[3]; it = int(sys.argv[4]) if len(sys.argv) > 4 else 400; os.makedirs(out, exist_ok=True); t = time.time()
    tr, va = load("20260917", "20261031", pct), load("20261101", "20261114", 60); y = encode(tr, va); X, V = mat(tr), mat(va); ut, uv = np.asarray(tr["undep"]) == 1, np.asarray(va["undep"]) == 1
    np.savez(out + "/va.npz", day=va["day"], h=np.asarray(va["h"]), err=va["err"], undep=uv, poll=va["poll_ts"]); del tr, va; print(X.shape, V.shape, round(time.time() - t), "s", flush=True)
    for u in (False, True):
        Xu, yu, Vu = X[ut == u], y[ut == u], V[uv == u]
        for q in (.5, .35, .65, .25, .75, .15, .85, .05, .95):
            f = f"{out}/{int(u)}_{q}.npy"
            if os.path.exists(f): continue
            np.save(f, np.mean([GB(loss="quantile", quantile=q, max_iter=it, learning_rate=.1, max_leaf_nodes=127, min_samples_leaf=300, l2_regularization=1, max_features=.5, early_stopping=False, random_state=r).fit(Xu, yu).predict(Vu) for r in range(3)], axis=0)); print(u, q, round(time.time() - t), "s", flush=True)
else:
    o_ = sys.argv[2]; v = np.load(o_ + "/va.npz"); s = pd.read_parquet(D + "sc_v2_oct.parquet"); h, e, day = v["h"].astype(float), v["err"].astype(float), v["day"]
    assert len(s) == len(h) and (s.h.values == h).all() and (s.err.values == e).all() and (s.poll_ts.values == v["poll"]).all(); Q = np.empty((len(h), 9))
    for u in (0, 1):
        for i, q in enumerate(QS): Q[v["undep"] == bool(u), i] = np.load(f"{o_}/{u}_{q}.npy")
    o = h + e; A = {"version 2": spread(h, s[[f"q{i}" for i in range(9)]].to_numpy()), "new": spread(h, Q)}; ok = lambda p: 100. * okay(p, o - p); r = {"Cubic": pd.DataFrame(dict(mae=abs(e), aimed=ok(h), best=ok(h)))}
    for n, a in A.items(): m, p = aim(a); r[n] = pd.DataFrame(dict(mae=abs(o - a[:, 4]), aimed=ok(m * 60), best=ok(a[:, 4]), claimed=100 * p, in90=100. * ((o >= a[:, 0]) & (o <= a[:, 8]))))
    for n, f in r.items(): print(f"{n:10s}", f.mean().round(2).to_dict())
    for c in ("mae", "aimed", "best"):
        g = (r["new"][c] - r["version 2"][c]).groupby(day).mean(); ci = stats.ttest_1samp(g, 0).confidence_interval(); print(f"new minus version 2, {c}: {g.mean():+.2f} [{ci[0]:+.2f}, {ci[1]:+.2f}] better {((g < 0) if c == 'mae' else (g > 0)).sum()}/{len(g)} days")
    for u, n in ((False, "moving"), (True, "not started")): i = v["undep"] == u; print(n, {k: f[i][["mae", "aimed"]].mean().round(2).to_dict() for k, f in r.items()})
