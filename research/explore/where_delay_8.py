import sys; sys.path[:0]=["rs/live","rs/research"]
from common import *; from window import spread,aim
from scipy import stats
db=duckdb.connect(); db.execute("SET threads=2; SET memory_limit='3GB'"); db.execute(f"attach '{D}base.duckdb' as b (read_only)")
d=db.execute(f"select day,poll_ts,d,trip_id,veh,seq,h,err from '{D}feat_days/*.parquet' where day between '20261101' and '20261114' and hash(trip_id, poll_ts, seq, 11) % 100 < 60").df()
s=pd.read_parquet(D+"sc_v2_oct.parquet"); assert (d.h.values==s.h.values).all() and (d.err.values==s.err.values).all()
import time; t0=time.time()
db.execute("create temp table a0 as select trip_id,d,veh,seq,stop_id,o,run from b.ts where d between '20261031' and '20261114'")
db.execute("create temp table e as select t.trip_id,t.d,t.veh,t.seq,t.o,t.o-t.run po,s.lat,s.lon from (select * from a0 qualify seq=max(seq) over(partition by trip_id,d,veh)) t join b.stops s using(stop_id) where t.run between 0 and 5400"); print("trips",db.execute("select count(*) from e").fetchone(),round(time.time()-t0),flush=True)
E=db.execute("select * from e").df(); V=db.execute(f"select vehicle_id veh,vehicle_ts vt,any_value(lat) lat,any_value(lon) lon from '{D}research-2026-11/vp-2026-11.parquet' where poll_ts<1794729600 and vehicle_ts is not null group by 1,2 order by 1,2").df(); print("fixes",len(V),round(time.time()-t0),flush=True)
G=dict(tuple(V.groupby("veh"))); out=np.full(len(E),np.nan)
for vh,ix in E.groupby("veh").indices.items():
    z=G.get(vh)
    if z is None: continue
    t=z.vt.to_numpy(); la=z.lat.to_numpy(); lo=z.lon.to_numpy()
    for k,a_,b_,y,x in zip(ix,E.po.to_numpy()[ix],E.o.to_numpy()[ix],E.lat.to_numpy()[ix],E.lon.to_numpy()[ix]):
        i0,i1=np.searchsorted(t,[a_,b_-120]); w=np.flatnonzero(np.hypot((la[i0:i1]-y)*111000,(lo[i0:i1]-x)*88000)<100)
        if len(w): out[k]=t[i0+w[0]]
E["g"]=out; c=E[["trip_id","d","veh","seq","o","g"]]; print("matched",round(time.time()-t0),flush=True)
d=d.merge(c,on=["trip_id","d","veh","seq"],how="left"); last=d.o.notna().to_numpy(); h=d.h.to_numpy(float); e=d.err.to_numpy(float); fix=np.where(d.g.notna(),d.g-d.o,0.); bad=(h+e+fix)<0
a=spread(h,s[[f"q{i}" for i in range(9)]].to_numpy()); m=aim(a)[0]*60; print("last-stop rows",last.mean().round(4),"of those corrected",(fix[last]<0).mean().round(3),"dropped (already arrived)",bad.mean().round(4))
for nm,i in (("last stop",last&~bad),("all",~bad)):
    for w,o in (("as logged",h+e),("GPS corrected",h+e+fix)): print(f"{nm:10s}{w:14s} Cubic {100*okay(h,o-h)[i].mean():.2f} ours {100*okay(m,o-m)[i].mean():.2f} | MAE Cubic {abs(o-h)[i].mean():.1f} ours {abs(o-a[:,4])[i].mean():.1f} n {i.sum()}")
