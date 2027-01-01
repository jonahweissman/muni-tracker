"""Second batch of PLAN3.md. Usage: round3b.py OUT.json NAME..."""
import sys; A = sys.argv[1:]; sys.argv = sys.argv[:1] + ["-"]
from round3 import *
def extra(d):
    db = duckdb.connect(); db.execute("SET memory_limit='3GB'; SET threads=4"); db.register("k", d[["poll_ts", "trip_id", "veh", "d", "seq"]].assign(i=np.arange(len(d))))
    x = db.execute(f"select i, st_max, st_n, st_ago from k join '{D}sig3b/*.parquet' s using (poll_ts, trip_id, veh, d, seq) order by i").df(); assert len(x) == len(d)
    c = ["st_max", "st_n", "st_ago"]; d[c] = x[c].to_numpy(); g = np.random.default_rng(9); j = pd.Series(g.random(len(d))); o = np.lexsort((j, d.poll_ts)); s = np.argsort(d.poll_ts.to_numpy(), kind="stable")
    for a in c: z = np.empty(len(d)); z[s] = d[a].to_numpy()[o]; d["p_" + a] = z
def habit(tr, va):
    db = duckdb.connect(D + "base.duckdb", read_only=True); lo, hi = tr.day.min(), tr.day.max()
    t = db.execute(f"select trip_id, d, greatest(least(max(o - s), 1200), -600) l6 from ts where seq = 6 and d between '{lo}' and '{hi}' and s is not null group by 1, 2").df(); t["b"] = (t.l6 > 180) * 1.
    t["f"] = pd.factorize(t.d, sort=True)[0] % 5; fd = dict(zip(t.d, t.f))
    def f(x): g = x.groupby("trip_id"); n = g.size(); return pd.DataFrame(dict(dh=(g.l6.sum() + 5 * t.l6.mean()) / (n + 5), dr=(g.b.sum() + 5 * t.b.mean()) / (n + 5)))
    a = f(t); i = va.trip_id; va["dh"], va["dr"] = i.map(a.dh), i.map(a.dr); k = tr.day.map(fd).to_numpy(); tr["dh"] = tr["dr"] = np.nan
    for q in range(5): a = f(t[t.f != q]); m = k == q; tr.loc[m, "dh"], tr.loc[m, "dr"] = tr.trip_id[m].map(a.dh), tr.trip_id[m].map(a.dr)
if __name__ == "__main__":
    t = time.time(); tr = load("20260917", "20261017", 25); va = load("20261018", "20261031", 35); encode(tr, va); extra(tr); extra(va); habit(tr, va); y = va.err.to_numpy(float); B = BASE + COLS["H1"]
    S = dict(R1=["st_max", "st_n", "st_ago"], R2=["dh", "dr"], RP=["p_st_max", "p_st_n", "p_st_ago"]); print(tr[sum(S.values(), [])].describe().loc[["mean", "50%", "max"]].round(2).to_string(), round(time.time() - t), flush=True)
    e0 = np.abs(y - pred(tr, va, B, ["M1"])); print("base", e0.mean().round(2), round(time.time() - t), flush=True); R = []
    for n in A[1:]:
        e = np.abs(y - pred(tr, va, B + S[n], ["M1"])); r = compare(e, e0, va); mv, ns = (compare(e, e0, va, (va.undep == u).to_numpy())[0] for u in (0, 1)); R.append([n, float(r[0]), int(r[1]), int(r[2]), float(r[3])])
        st = compare(e, e0, va, (va.st_max > 0).to_numpy()); print(f"{n} gain {r[0]:+.2f}s days {r[1]}/{r[2]} p {r[3]:.1e} | moving {mv:+.2f} not started {ns:+.2f} | stall ahead {st[0]:+.2f} | {round(time.time()-t)}s", flush=True)
    json.dump(R, open(A[0], "w"))
