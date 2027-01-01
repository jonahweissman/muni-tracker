import sys,time; sys.path[:0]=["rs/live","rs/research"]
from common import *; from window import spread,aim,limits
pd.set_option("display.width",230); db=duckdb.connect(); db.execute("SET threads=2; SET memory_limit='3GB'; SET TimeZone='America/Los_Angeles'"); db.execute(f"attach '{D}base.duckdb' as b (read_only)")
q=lambda s:print(db.execute(s).df().round(3).to_string(),"\n")
d=db.execute(f"select day,poll_ts,d,trip_id,veh,seq,stops_away,undep,chain,route,dir,h,err from '{D}feat_days/*.parquet' where day between '20261101' and '20261114' and hash(trip_id, poll_ts, seq, 11) % 100 < 60").df()
s=pd.read_parquet(D+"sc_v2_oct.parquet"); assert (d.h.values==s.h.values).all() and (d.err.values==s.err.values).all()
a=spread(d.h,s[[f"q{i}" for i in range(9)]].to_numpy()); o=(d.h+d.err).to_numpy(float); am=aim(a)[0]; e,l=limits(am); x=o-am*60; d["r"]=o-a[:,4]; d["late"]=(x>l).astype(int); d["early"]=(x<-e).astype(int); d["over"]=x-l
n=d[(d.undep==1)&(d.seq>=10)].copy(); n["id"]=np.arange(len(n)); print("not-started rows, stop 10+",len(n),"late",n.late.mean().round(3),"early",n.early.mean().round(3)); db.register("n0",n); db.execute("create temp table n as select * from n0")
db.execute(f"create temp table v as select vehicle_id veh,vehicle_ts vt,lat,lon from '{D}research-2026-11/vp-2026-11.parquet'")
db.execute("create temp table k as select distinct trip_id,d,veh from n")
# per trip: timetable at stop 1, lateness at stop 6 after the usual run, and GPS presence at the first stop
db.execute("""create temp table t as with a as(select t.trip_id,t.d,t.veh,max(s) filter(seq=1) s1,max(s) filter(seq=6) s6,max(o) filter(seq=6) o6 from b.ts t join k using(trip_id,d,veh) group by 1,2,3),
 f as(select r.trip_id,st.lat,st.lon from (select trip_id,mode(stop_id) filter(seq=1) stop_id from b.ts where d between '20261101' and '20261114' group by 1) r join b.stops st using(stop_id)),
 g as(select a.trip_id,a.d,a.veh,min(v.vt) filter(m<200) arr,max(v.vt) filter(m<200) dep from a join f using(trip_id) join lateral(select vt,sqrt(pow((lat-f.lat)*111000,2)+pow((lon-f.lon)*88000,2)) m from v where v.veh=a.veh and v.vt between a.s1-2400 and a.o6) v on true group by 1,2,3)
 select a.*,g.arr,g.dep from a left join g using(trip_id,d,veh) where s1 is not null and o6 is not null""")
q("select count(*) trips,avg((arr is null)::int) no_gps_at_terminal,quantile_cont(o6-s6,[.1,.25,.5,.75,.9]) late6,quantile_cont(arr-s1,[.1,.5,.9]) arr,quantile_cont(dep-s1,[.1,.5,.9]) dep from t")
db.execute("""create temp table j as select n.*,t.s1,o6-s6 l6,arr-s1 a1,dep-s1 d1,(n.poll_ts+n.h+n.err)-(t.o6)-(z.s-t.s6) trav from n join t using(trip_id,d,veh) join b.ts z on z.trip_id=n.trip_id and z.d=n.d and z.veh=n.veh and z.seq=n.seq""")
case="""case when a1 is null then 'e no GPS at terminal' when a1>120 and l6>180 then 'a bus reached terminal late' when d1>180 and l6>180 then 'b at terminal, left late' when l6>180 then 'c left ~on time, late by stop 6' when l6<-60 then 'd ahead of timetable at stop 6' else 'f on time at stop 6' end"""
for w,c in (("late misses","late=1"),("early misses","early=1"),("hits","late=0 and early=0")): print(w); q(f"select {case} t,count(*)/sum(count(*)) over() shr,median(r) resid,median(l6) late6,median(trav) travel_after6,median(s1-poll_ts)/60 min_before_sched from j where {c} group by 1 order by 1")
print("miss rate by situation at stop 6"); q(f"select {case} t,count(*) n,avg(late) late,avg(early) early from j group by 1 order by 1")
print("split of residual variance (cap 20 min): departure vs travel, after removing route means"); q("with c as(select route,dir,least(greatest(l6,-1200),1200) l,least(greatest(trav,-1200),1200) t,least(greatest(r,-1200),1200) r from j), m as(select l-avg(l) over w l,t-avg(t) over w t,r-avg(r) over w r from c window w as(partition by route,dir)) select corr(r,l) c_dep,corr(r,t) c_trav,covar_pop(r,l)/var_pop(r) share_dep,covar_pop(r,t)/var_pop(r) share_trav from m")
db.execute("copy j to 'an/d6.parquet'")
