"""final3.py fit NAME LO HI PCT | final3.py eval NAME LO HI"""
import sys, time, pickle, sklearn; import select3 as S; from select3 import *; from window import *
S.OPEN = True; t0 = time.time(); w, name, lo, hi = sys.argv[1:5]
if w == "fit":
    tr = load(lo, hi, int(sys.argv[5])); enc = encode(tr); X = tr[ALL].to_numpy(np.float32); print(X.shape, flush=True); ms = {}
    for q in QS:
        ms[q] = GB(loss="quantile", quantile=q, max_iter=400, learning_rate=.1, max_leaf_nodes=127, min_samples_leaf=300, l2_regularization=1, early_stopping=False, random_state=0).fit(X, tr.y); print(q, round(time.time() - t0), flush=True)
    pickle.dump(dict(models=ms, enc=enc, features=ALL, qs=QS, trained=[lo, hi], sklearn=sklearn.__version__), open(D + name + ".pkl", "wb"))
else:
    M = pickle.load(open(D + name + ".pkl", "rb")); va = load(lo, hi, 60)
    for k, _ in TE: s, g = M["enc"][k]; va["te_" + k] = va[k].map(s).fillna(g)
    X = va[ALL].to_numpy(np.float32); arr = spread(va.h, np.column_stack([M["models"][q].predict(X) for q in QS])); mn, pr = aim(arr); o = (va.h + va.err).to_numpy(float); h = va.h.to_numpy(float); med = arr[:, 4]
    f = pd.DataFrame(dict(day=va.day, official=okay(h, o - h), best_guess=okay(med, o - med), aimed=okay(mn * 60 + 1, o - mn * 60 - 1), p=pr, mae0=np.abs(o - h), mae1=np.abs(o - med), in70=(o >= arr[:, 1]) & (o <= arr[:, 7]), in90=(o >= arr[:, 0]) & (o <= arr[:, 8])))
    def line(n, f):
        d = f.groupby("day").mean(); g = 100 * (d.aimed - d.official); c = stats.ttest_1samp(g, 0).confidence_interval()
        print(f"{n:14s} official {100*f.official.mean():.1f}  best guess {100*f.best_guess.mean():.1f}  aimed {100*f.aimed.mean():.1f}  gain {g.mean():.2f} [{c[0]:.2f},{c[1]:.2f}] {(g>0).sum()}/{len(g)} days  mae {f.mae0.mean():.0f}->{f.mae1.mean():.0f}  claimed chance {100*f.p.mean():.1f}  70% range holds {100*f.in70.mean():.0f}%  90% range {100*f.in90.mean():.0f}%", flush=True)
    line(name, f); st = np.where(va.undep == 0, "en route", np.where(va.chain == 0, "terminal", "prev trip"))
    for s in np.unique(st): line("  " + s, f[st == s])
