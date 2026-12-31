"""Key descriptive claims, recomputed on any split. Usage: claims.py train|val|TEST_LOCKED"""
import sys; sys.path.insert(0, "/Users/jonah/code/muni-tracker/research"); from common import *
db = duckdb.connect(); db.execute(f"create view x as select *,{OK} ok from '{D}{sys.argv[1]}.parquet'")
def ci(s, n):  # mean over days with a t interval
    v = db.execute(s).df().v.astype(float); h = 2.145 * v.std() / len(v) ** .5; print(f"{n:70s} {v.mean():7.3f} [{v.mean()-h:.3f}, {v.mean()+h:.3f}] {len(v)} days")
ci("select day,100*avg(undep) v from x group by 1", "% of predictions for trips not started")
ci("select day,100*avg((abs(dep_dev)<=5)::int) v from x where undep=1 group by 1", "% of those whose departure is exactly the timetable's")
cf = f"100*avg((err-o_ns_err+h-60*m between -({EARLY}) and ({LATE}))::int)"
for c, n in ((1, "still on previous trip"), (0, "at terminal")):
    ci(f"select day,100*avg(ok) v from x where undep=1 and least(chain,1)={c} and stops_away>0 and o_ns_err is not null group by 1", f"accuracy, {n}")
    ci(f"select day,{cf} v from x where undep=1 and least(chain,1)={c} and stops_away>0 and o_ns_err is not null group by 1", f"accuracy if departure known, {n}")
ci("select day,regr_slope(least(greatest(err,-900),900),least(greatest(-pred_delay,-900),900)) v from x where undep=1 group by 1", "weight on schedule, not started (<0 = too close)")
ci("select day,regr_slope(least(greatest(err,-900),900),least(greatest(-pred_delay,-900),900)) v from x where undep=0 group by 1", "weight on schedule, en route")
for a, b in ((7, 7), (10, 12), (14, 15), (16, 17), (19, 19), (22, 23)): ci(f"select day,100*(sum(o_rt)/sum(prt)-1) v from x where undep=0 and stops_away>=5 and abs(o_rt-prt)<1800 and dow between 1 and 5 and floor(hod) between {a} and {b} group by 1", f"trips take this % longer than predicted, weekdays {a}:00-{b}:59")
ci("select day,100*avg((slack<180)::int) v from x where undep=1 and chain>0 group by 1", "% of prev-trip predictions with <3 min turnaround"); ci("select day,100*avg(ok) v from x where undep=1 and chain>0 and slack<180 group by 1", "  their accuracy")
