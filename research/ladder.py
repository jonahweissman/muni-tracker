"""Add-one and leave-one-out tests: how much does each hypothesis's information
improve the official prediction on held-out days? Writes ladder.csv."""
import sys, time; sys.path.insert(0, "/Users/jonah/code/muni-tracker/research")
from common import *
from scipy import stats
from sklearn.ensemble import HistGradientBoostingRegressor as GB
T0 = time.time(); db = con(); rng = np.random.default_rng(0)
COLS = """day, veh, block, route, dir, h, err, m, undep, chain, stops_away, seq, pos, prt, srt, urt, cur_delay, pred_delay, dep_dev, to_sdep,
 slack, pslack, o_ns_err, lead_res, lead_rt, lead_age, lead_late, pgap, sgap, slow30, rslow, o_slow, hod, dow, lat, lon, rain, temp, gust, poll_ts, trip_id"""
def load(v, n): return db.execute(f"SELECT {COLS} FROM {v} WHERE hash(poll_ts, trip_id, seq, 7) % 1000 < {n}").df()
def ages(d):  # H9: age of the vehicle's last report
    g = db.execute(f"""SELECT d.poll_ts, d.veh, min(v.poll_ts - v.vehicle_ts) age FROM (SELECT DISTINCT poll_ts, veh FROM d) d
        JOIN read_parquet('{D}research-*/vp-*.parquet') v ON v.vehicle_id = d.veh AND v.poll_ts = d.poll_ts GROUP BY 1, 2""").df()
    return d.merge(g, on=["poll_ts", "veh"], how="left")
tr, va = ages(load("train", 260)), ages(load("val", 1000))
print(len(tr), len(va), "loaded", round(time.time() - T0), flush=True)
for d in (tr, va):
    d["rd"] = d.route + "_" + d.dir.astype(str); d["block"] = d.block.fillna("?")
    d["wk"] = d.dow.isin([0, 6]).astype(int); d["bk"] = d.block + "_" + d.wk.astype(str)
    d["rh"] = d.rd + "_" + (d.hod // 3).astype(int).astype(str) + "_" + d.wk.astype(str)
    d["prt_srt"] = d.prt - d.srt; d["prt_urt"] = d.prt - d.urt; d["gapr"] = d.pgap / d.sgap.clip(lower=60)
    d["dep_o"] = np.where(d.undep == 1, d.o_ns_err, 0.0); d["y"] = d.err.clip(-1800, 1800)
# Encodings from train days only; out-of-fold by day inside train.
def te(keys, resid=None):
    name = "te_" + keys; base = tr.y - (tr[resid] if resid else 0); g = base.mean(); K = 300
    def enc(k, b): a = b.groupby(k).agg(["sum", "count"]); return (a["sum"] + K * g) / (a["count"] + K)
    fold = tr.day.astype(int).rank(method="dense").astype(int) % 5; out = pd.Series(g, index=tr.index, dtype=float)
    for f in range(5):
        i = fold == f; out[i] = tr.loc[i, keys].map(enc(tr.loc[~i, keys], base[~i])).fillna(g)
    tr[name] = out; va[name] = va[keys].map(enc(tr[keys], base)).fillna(g)
te("rd"); te("rh", "te_rd"); te("veh", "te_rd"); te("bk", "te_rd")
BASE = ["h", "undep", "chain"]
G = {"H1a traffic, actual (oracle)": ["o_slow"], "H1b traffic, last 30 min": ["slow30", "rslow"], "H2 weather": ["rain", "temp", "gust"],
     "H3 departure error (oracle)": ["dep_o"], "H4/5 schedule": ["pred_delay", "cur_delay", "dep_dev", "to_sdep", "prt_srt"], "H6 place": ["lat", "lon"],
     "H7a route/hour bias": ["te_rd", "te_rh", "hod", "wk"], "H7b vehicle bias": ["te_veh"], "H7c run (driver proxy)": ["te_bk"],
     "H8 incoming bus": ["slack", "pslack"], "H9 stale GPS": ["age"], "H10 bunching": ["gapr", "pgap", "sgap"],
     "X1 last bus's running time": ["lead_res", "lead_age", "lead_late"], "X2 usual running time": ["prt_urt", "urt", "stops_away", "pos"]}
def fit(cols, it=150):
    return GB(loss="absolute_error", max_iter=it, learning_rate=0.12, max_leaf_nodes=63, min_samples_leaf=400, l2_regularization=1, early_stopping=False, random_state=0).fit(tr[cols].to_numpy(np.float32), tr.y)
off = lambda m: np.select([m <= 10, m <= 15, m <= 20, m <= 30, m <= 45], [30, 30, 60, 90, 120], 120)  # window centre
h, e, day = va.h.to_numpy(), va.err.to_numpy(), va.day.to_numpy()
def score(c):
    mae = np.abs(e - c); h2 = np.maximum(h + c, 0); a1 = okay(h2, h + e - h2)
    h3 = np.maximum(h2 - off(h2 // 60) + 30, 0); a2 = okay(h3, h + e - h3)
    return pd.DataFrame(dict(day=day, mae=mae, acc=a1 * 100., tuned=a2 * 100.)).groupby("day").mean()
res = {}
raw = score(np.zeros(len(e))); res["official"] = raw
raw["tuned"] = raw["acc"]
def run(name, cols):
    res[name] = score(fit(cols).predict(va[cols].to_numpy(np.float32))); r = res[name].mean(); print(f"{time.time()-T0:5.0f}s {name:34s} mae {r.mae:6.1f} acc {r.acc:5.2f} tuned {r.tuned:5.2f}", flush=True)
print("official", raw.mean().round(2).to_dict())
if __name__ == "__main__":
    run("base", BASE)
    for k, c in G.items(): run(k, BASE + c)
    know = [k for k in G if "oracle" not in k]; full = BASE + [c for k in know for c in G[k]]
    run("FULL knowable", full)
    run("FULL + oracles", full + ["o_slow", "dep_o"])
    rows = []
    for k in G:
        for met, s in (("mae", 1), ("tuned", -1)):
            d = s * (res["base"][met] - res[k][met]); t = stats.ttest_1samp(d, 0); rows.append((k, met, d.mean(), *t.confidence_interval(), (d > 0).sum(), t.pvalue))
    r = pd.DataFrame(rows, columns=["h", "metric", "gain", "lo", "hi", "days_better", "p"])
    for met in ("mae", "tuned"):  # Holm within metric; MAE is the primary
        i = r.index[r.metric == met]; o = r.loc[i].sort_values("p").index; r.loc[o, "p_holm"] = np.minimum(1, np.maximum.accumulate(r.loc[o, "p"].to_numpy() * np.arange(len(o), 0, -1)))
    print(r.sort_values(["metric", "gain"], ascending=[True, False]).round(4).to_string(index=False)); r.to_csv(D + "ladder.csv", index=False)
