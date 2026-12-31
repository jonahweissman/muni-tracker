import duckdb, numpy as np, pandas as pd
D = "/Users/jonah/code/muni-tracker/data/research/"
EARLY = "CASE WHEN m<=5 THEN 60 WHEN m<=10 THEN 90 WHEN m<=45 THEN 120 ELSE 180 END"
LATE = "CASE WHEN m<=5 THEN 120 WHEN m<=10 THEN 150 WHEN m<=15 THEN 180 WHEN m<=20 THEN 240 WHEN m<=30 THEN 300 WHEN m<=45 THEN 360 ELSE 420 END"
OK = f"(err + h - 60*m BETWEEN -({EARLY}) AND ({LATE}))::INT"
def okay(h, err):
    """Contract accuracy for prediction h seconds ahead and err = observed - predicted."""
    h = np.asarray(h, float); m = np.floor(h / 60); e = np.asarray(err) + h - 60 * m
    early = np.select([m <= 5, m <= 10, m <= 45], [60, 90, 120], 180)
    late = np.select([m <= 5, m <= 10, m <= 15, m <= 20, m <= 30, m <= 45], [120, 150, 180, 240, 300, 360], 420)
    return (e >= -early) & (e <= late)
def con():
    db = duckdb.connect(); db.execute("SET TimeZone='America/Los_Angeles'")
    for n in ("train", "val"):  # the final test is deliberately not exposed here
        db.execute(f"CREATE VIEW {n} AS SELECT *, {OK} AS ok, CASE WHEN m<=5 THEN '00-05' WHEN m<=10 THEN '06-10' WHEN m<=15 THEN '11-15' WHEN m<=20 THEN '16-20' WHEN m<=30 THEN '21-30' WHEN m<=45 THEN '31-45' ELSE '46-60' END AS hz FROM '{D}{n}.parquet'")
    return db
