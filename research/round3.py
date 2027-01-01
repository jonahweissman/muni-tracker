"""Round 3 screen, combine and confirm (rules in PLAN3.md). Usage: round3.py screen|combine|confirm [names]"""
import sys, os, time, json
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE + "/../live", HERE]  # live/features.py, not research/features.py
from common import *
from features import FEATURES
from scipy import stats
from sklearn.ensemble import HistGradientBoostingRegressor as GB
SIG = dict(S1="m5 m10 n5 n10 still".split(), S2="d1_5 d1_10 d1_15".split(), S3=["live_r", "cov_r"], S4=["live_a", "cov_a"], S5="ahead behind r_ahead ahead2".split(), S6=["crowd"])
HAB = dict(H1=["t_trip", "t_trip3"], H2=["t_stop"], H3=["t_term"], H4=["t_half", "dow"]); PL = dict(P1=["n1", "n2", "n3", "n4", "n5x"], P2=["z_" + c for c in SIG["S1"]])
COLS = {**SIG, **HAB, **PL}; MOD = ["M1", "M2", "M3", "M4", "M5"]
def load(lo, hi, pct, salt=11):
    assert hi <= "20261114", "late November and December are off limits"
    db = duckdb.connect(); db.execute("SET memory_limit='5GB'; SET threads=6"); sc = ", ".join("s." + c for v in SIG.values() for c in v)
    d = db.execute(f"""select f.* exclude (p), {sc} from '{D}feat_days/*.parquet' f join '{D}sig3/*.parquet' s using (poll_ts, trip_id, veh, d, seq)
      where f.day between '{lo}' and '{hi}' and hash(f.trip_id, f.poll_ts, f.seq, {salt}) % 100 < {pct} order by f.day, f.poll_ts, f.trip_id, f.veh, f.seq""").df()
    hr = d.hod.astype(int); wk = d.wk.astype(str); d["rd"] = d.route + "_" + d.dir.astype(str); d["rh"] = d.rd + "_" + hr.astype(str) + "_" + wk; d["bk"] = d.block.fillna("?") + "_" + wk
    d["trip"] = d.trip_id; d["trip3"] = d.trip_id + "_" + (d.pos * 2.999).astype(int).astype(str) + "_" + d.undep.astype(str); d["stop"] = d.rd + "_" + d.stop_id + "_" + (hr // 3).astype(str) + "_" + wk
    sb = pd.cut(d.slack.fillna(1e9) / 60, [-1e9, -10, -5, 0, 2, 4, 8, 15, 1e12], labels=False).astype(str); d["term"] = d.rd + "_" + d.undep.astype(str) + "_" + sb + "_" + (hr // 3).astype(str)
    d["half"] = d.rd + "_" + (d.hod * 2).astype(int).astype(str) + "_" + wk; d["dow"] = pd.to_datetime(d.day).dt.dayofweek
    g = np.random.default_rng(5)
    for c in PL["P1"]: d[c] = g.normal(size=len(d))
    k = d[["poll_ts", "veh"]].drop_duplicates(); k["j"] = g.random(len(k)); k = k.sort_values(["poll_ts", "veh"]); o = k.sort_values(["poll_ts", "j"]).veh.to_numpy(); k["other"] = o
    f = d.drop_duplicates(["poll_ts", "veh"]).set_index(["poll_ts", "veh"])[SIG["S1"]]; z = f.loc[pd.MultiIndex.from_arrays([k.poll_ts, k.other])].to_numpy(); m = pd.DataFrame(z, columns=PL["P2"]); m["poll_ts"], m["veh"] = k.poll_ts.to_numpy(), k.veh.to_numpy()
    d = d.merge(m, on=["poll_ts", "veh"], how="left"); d["y"] = d.err.clip(-1800, 2400).astype(float); return d
TE = [("te_rd", "rd", None, 300), ("te_rh", "rh", "te_rd", 300), ("te_bk", "bk", "te_rd", 300), ("t_trip", "trip", "te_rh", 100), ("t_trip3", "trip3", "te_rh", 100), ("t_stop", "stop", "te_rd", 100), ("t_term", "term", "te_rd", 100), ("t_half", "half", "te_rh", 100)]
def encode(tr, va):
    fold = pd.factorize(tr.day)[0] % 5; E = {}
    for n, k, r, w in TE:
        b = tr.y - (tr[r] if r else 0); g = b.mean()
        def f(i): x = b[i].groupby(tr.loc[i, k]); return (x.sum() + w * g) / (x.count() + w)
        out = pd.Series(g, index=tr.index)
        for q in range(5): out[fold == q] = tr.loc[fold == q, k].map(f(fold != q)).fillna(g)
        tr[n] = out; va[n] = va[k].map(f(fold >= 0)).fillna(g)
BASE = FEATURES + ["te_rd", "te_rh", "te_bk"]
def fit(tr, c, loss="absolute_error", y=None, w=None, **k):
    p = dict(max_iter=250, learning_rate=.1, max_leaf_nodes=63, min_samples_leaf=200, l2_regularization=1, early_stopping=False, random_state=0); p.update(k)
    return GB(loss=loss, **p).fit(tr[c].to_numpy(np.float32), tr.y if y is None else y, sample_weight=w)
def pred(tr, va, c, mods=(), k={}):
    Xv = va[c].to_numpy(np.float32); y = tr.y; w = None; s = sv = 1.
    if "M2" in mods: s, sv = tr.h.to_numpy() + 120., va.h.to_numpy() + 120.; y = tr.y / s; w = s.copy()
    if "M5" in mods: a = np.exp(-(pd.to_datetime(tr.day).max() - pd.to_datetime(tr.day)).dt.days.to_numpy() / 20.); w = a if w is None else w * a
    def one(**z):
        if "M1" not in mods: return fit(tr, c, y=y, w=w, **{**k, **z}).predict(Xv)
        out = np.zeros(len(va))
        for u in (0, 1): i, j = (tr.undep == u).to_numpy(), (va.undep == u).to_numpy(); out[j] = fit(tr[i], c, y=y[i], w=None if w is None else w[i], **{**k, **z}).predict(Xv[j])
        return out
    return (np.mean([one(max_features=.5, random_state=r) for r in range(3)], axis=0) if "M4" in mods else one()) * sv
def compare(e, e0, va, mask=None):
    i = np.ones(len(va), bool) if mask is None else mask; g = pd.Series(e0[i] - e[i]).groupby(va.day.to_numpy()[i]).mean(); return g.mean(), (g > 0).sum(), len(g), stats.ttest_1samp(g, 0).pvalue
def holm(p): o = np.argsort(p); q = np.maximum.accumulate(np.array(p)[o] * (len(p) - np.arange(len(p)))).clip(max=1); r = np.empty(len(p)); r[o] = q; return r
if __name__ == "__main__" and sys.argv[1] == "screen":
    t = time.time(); tr = load("20260917", "20261017", 25); va = load("20261018", "20261031", 35); encode(tr, va); y = va.err.to_numpy(float); print(len(tr), len(va), round(time.time() - t), "s loaded", flush=True)
    e0 = np.abs(y - pred(tr, va, BASE)); print("official", np.abs(y).mean().round(1), "version 2 features", e0.mean().round(2), round(time.time() - t), flush=True); R = []
    ids = list(COLS) + MOD; ids = [x for x in ids if x in sys.argv[3:]] or ids
    for n in ids:
        if n == "M3": tb = load("20260917", "20261017", 50); vb = va.copy(); encode(tb, vb); e = np.abs(y - pred(tb, vb, BASE)); del tb, vb
        else: e = np.abs(y - (pred(tr, va, BASE + COLS[n]) if n in COLS else pred(tr, va, BASE, [n])))
        r = compare(e, e0, va); mv = compare(e, e0, va, (va.undep == 0).to_numpy()); ns = compare(e, e0, va, (va.undep == 1).to_numpy()); R.append((n, *r)); print(f"{n} gain {r[0]:+.2f}s days {r[1]}/{r[2]} p {r[3]:.1e} | moving {mv[0]:+.2f} not started {ns[0]:+.2f} | {round(time.time()-t)}s", flush=True)
    json.dump([[a, float(b), int(c), int(d_), float(p)] for a, b, c, d_, p in R], open(sys.argv[2], "w"))
if __name__ == "__main__" and sys.argv[1] == "holm":
    R = sum((json.load(open(f)) for f in sys.argv[2:]), []); h = holm([x[4] for x in R]); print(len(R), "tests")
    for x, q in sorted(zip(R, h), key=lambda z: -z[0][1]): print(f"{x[0]} {x[1]:+.2f}s {x[2]}/{x[3]} days p_holm {q:.1e} {'PASS' if q < .05 and x[1] >= .5 else '-'}")
if __name__ == "__main__" and sys.argv[1] == "combine":  # Oct 18-31 only; X is exploratory and cannot enter the confirmed model
    t = time.time(); va = load("20261018", "20261031", 35); y = va.err.to_numpy(float); R = {}
    sets = {25: {"version 2": ([], ()), "without M3": (["H1"], ("M1", "M4"))}, 50: {"all four": (["H1"], ("M1", "M4")), "without H1": ([], ("M1", "M4")), "without M1": (["H1"], ("M4",)), "without M4": (["H1"], ("M1",)), "X all four + S1 S2 S3 S4 H3 H4": (["H1", "S1", "S2", "S3", "S4", "H3", "H4"], ("M1", "M4"))}}
    for pct, s in sets.items():
        tr = load("20260917", "20261017", pct); encode(tr, va)
        for n, (c, m) in s.items():
            R[n] = np.abs(y - pred(tr, va, BASE + sum((COLS[x] for x in c), []), m)); r = compare(R[n], R["version 2"], va); print(f"{n}: {R[n].mean():.2f}s, gain on version 2 {r[0]:+.2f}s {r[1]}/{r[2]} days, {round(time.time()-t)}s", flush=True)
        del tr
    for n in R:
        if n.startswith(("without", "X")): r = compare(R["all four"], R[n], va); print(f"all four vs {n}: {r[0]:+.2f}s ({r[1]}/{r[2]} days)")
