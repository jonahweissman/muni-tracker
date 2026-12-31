"""Score committed predictions against the 511 archive once a month is out.

    python live/score.py --predictions DIR --observed obs-YYYY-MM.parquet

Same prediction moments, same arrivals, official and ours side by side. The
rules were fixed before any live arrivals could be scored:
  * contract window (Appendix F, Table F-1); "ours" is the published `minutes`
  * success = ours minus official above zero, 95% interval over days
  * arrivals before our file was made are dropped for both
"""
import argparse, glob, gzip, json
import duckdb, numpy as np, pandas as pd
from scipy import stats
from window import limits
a = argparse.ArgumentParser(); a.add_argument("--predictions", required=True); a.add_argument("--observed", required=True); a.add_argument("--ignore-made", action="store_true"); a = a.parse_args()
rows = []
for f in sorted(glob.glob(f"{a.predictions}/*/*.csv.gz")):
    with gzip.open(f, "rt") as g: m = json.loads(g.readline()[1:]); d = pd.read_csv(g, dtype={"trip_id": str, "start_date": str, "vehicle_id": str, "x": str})
    d["poll"], d["made"] = m["snapshot"], m["made"]
    for c in ("official", "median", "p05", "p95"): d[c + "_ts"] = d.poll + d[c + "_s"]
    rows.append(d)
p = pd.concat(rows); db = duckdb.connect(); db.register("p", p)
d = db.execute(f"""SELECT p.*, o.o FROM p JOIN (SELECT trip_id, service_date, vehicle_id, seq, max(obs_arr) AS o FROM '{a.observed}' GROUP BY 1, 2, 3, 4 HAVING count(*) = 1) o
  ON o.trip_id = p.trip_id AND o.service_date = p.start_date AND o.vehicle_id = p.vehicle_id AND o.seq = p.stop_sequence WHERE abs(o.o - p.official_ts) < 21600""").df()
n = len(d)
if not a.ignore_made: d = d[d.o > d.made]
print(f"{len(p):,} predictions, {n:,} with an observed arrival, {len(d):,} after our file was made")
def ok(show, o): m = np.maximum(np.floor(show / 60), 0); e, l = limits(m); x = o - m * 60; return (x >= -e) & (x <= l)
h, o = (d.official_ts - d.poll).to_numpy(float), (d.o - d.poll).to_numpy(float)
d["official"], d["ours"] = 100. * ok(h, o), 100. * ok(d.minutes.to_numpy(float) * 60, o); d["mae_official"], d["mae_ours"] = np.abs(d.o - d.official_ts), np.abs(d.o - d.median_ts)
d["in90"] = 100. * ((d.o >= d.p05_ts) & (d.o <= d.p95_ts)); d["day"] = pd.to_datetime(d.poll, unit="s", utc=True).dt.tz_convert("America/Los_Angeles").dt.date
c = ["official", "ours", "chance_pct", "mae_official", "mae_ours", "in90"]; print(d[c].mean().round(1).to_string()); g = d.groupby("day")[c].mean(); x = g.ours - g.official
if len(x) > 2: ci = stats.ttest_1samp(x, 0).confidence_interval(); print(f"gain {x.mean():.2f} points [{ci[0]:.2f}, {ci[1]:.2f}], better on {(x > 0).sum()} of {len(x)} days")
