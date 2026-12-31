"""Does correcting by our own errors over the last hour help? selfcorrect.py dump NAME LO HI | test NAME"""
import sys, pickle; import select3 as S; from select3 import *; from window import *
S.OPEN = True; name = sys.argv[2]; F = D + f"sc_{name}.parquet"
if sys.argv[1] == "dump":
    M = pickle.load(open(D + name + ".pkl", "rb")); va = load(*sys.argv[3:5], 60)
    for k, _ in TE: s, g = M["enc"][k]; va["te_" + k] = va[k].map(s).fillna(g)
    A = np.column_stack([M["models"][q].predict(va[ALL].to_numpy(np.float32)) for q in QS]); o = va[["day", "poll_ts", "h", "err", "undep", "route", "dir"]].copy()
    for i in range(9): o[f"q{i}"] = A[:, i]
    o.to_parquet(F); sys.exit()
d = pd.read_parquet(F).reset_index(drop=True); h = d.h.to_numpy(float); Q = np.sort(d[[f"q{i}" for i in range(9)]].to_numpy(float), axis=1); o = h + d.err.to_numpy(float); med = np.maximum(h + Q[:, 4], 0)
# from predictions made 30-75 min ago whose bus was due by now: how far off, per second of horizon. "Due by now" is judged
# by our own prediction, not the outcome; a bus still missing counts as late so far, so nothing from the future is used.
polls = np.sort(d.poll_ts.unique()); r = {}
P = d.poll_ts.to_numpy(); by = {p: np.flatnonzero(P == p) for p in polls}
for p in polls:
    past = [by[x] for x in polls[(polls >= p - 4500) & (polls <= p - 1700)]]
    if not past: r[p] = 0.; continue
    i = np.concatenate(past); el = p - P[i]; i, el = i[(med[i] < el - 300) & (med[i] > 300)], el[(med[i] < el - 300) & (med[i] > 300)]
    e = np.minimum(o[i], el) - med[i]; r[p] = float(np.clip(np.median(e / med[i]), -.3, .3)) if len(i) > 150 else 0.
R = d.poll_ts.map(r).to_numpy(); base = None; hol = d.day.isin(["20261126", "20261127", "20261128", "20261129"]).to_numpy()
for k in (0, .25, .5, .75, 1):
    arr = np.maximum(h[:, None] + Q + (k * R * med)[:, None], 0); m, p = aim(arr); f = pd.DataFrame(dict(day=d.day, acc=100. * okay(m * 60 + 1, o - m * 60 - 1), mae=np.abs(o - arr[:, 4]), off=100. * okay(h, d.err.to_numpy(float))))
    g = f.groupby("day").mean(); base = g if k == 0 else base; x = g.acc - base.acc
    print(f"{name} strength {k:4}: accuracy {f.acc.mean():.2f} mae {f.mae.mean():.1f}" + (f" | change {x.mean():+.2f} pts, better {(x>0).sum()}/{len(x)} days" if k else f" (official {f.off.mean():.2f})") + (f" | Nov 26-29 {f.acc[hol].mean():.2f}" if hol.any() else ""), flush=True)
