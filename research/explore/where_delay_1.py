import sys,time; sys.path[:0]=["rs/live","rs/research"]
from common import *; from window import spread,aim,limits
t=time.time(); db=duckdb.connect(); db.execute("SET threads=3; SET memory_limit='3GB'; SET TimeZone='America/Los_Angeles'"); db.execute(f"attach '{D}base.duckdb' as b (read_only)")
q=lambda s:print(db.execute(s).df().round(3).to_string(),"\n")
d=db.execute(f"select day,poll_ts,d,trip_id,veh,seq,stops_away,undep,route,dir,h,err from '{D}feat_days/*.parquet' where day between '20261101' and '20261114' and hash(trip_id, poll_ts, seq, 11) % 100 < 60").df()
s=pd.read_parquet(D+"sc_v2_oct.parquet"); assert (d.h.values==s.h.values).all() and (d.err.values==s.err.values).all()
a=spread(d.h,s[[f"q{i}" for i in range(9)]].to_numpy()); o=(d.h+d.err).to_numpy(float); am=aim(a)[0]; e,l=limits(am); x=o-am*60; d["r"]=o-a[:,4]; d["late"]=(x>l).astype(int); d["early"]=(x<-e).astype(int); d["over"]=x-l; d["ns"]=d.seq-d.stops_away; d["id"]=np.arange(len(d))
m=d[(d.undep==0)&(d.stops_away>=4)].copy(); print("moving rows",len(m),"late miss",m.late.mean().round(3),"early miss",m.early.mean().round(3))
db.register("m",m)
db.execute("create table sg as select trip_id,d,veh,seq,route,dir,stop_id,run,u,run-u as x,o,s,o-s as sl from b.ts where okseg and run is not null and run between 0 and 3600 and d between '20261031' and '20261114'")
db.execute("create table ps as select m.id,sg.seq,sg.x,sg.u,sg.run,sg.stop_id,sg.route,sg.dir from m join sg using(trip_id,d,veh) where sg.seq>m.ns and sg.seq<=m.seq")
db.execute("create table p as select id,count(*) n,sum(x) sx,max(x) mx,sum(greatest(x,0)) pos,sum(u) u,min(x) mn from ps group by 1")
r=m.merge(db.execute("select * from p").df(),on="id"); r=r[r.n==r.stops_away]; print("complete paths",len(r),"corr leftover with path excess",np.corrcoef(r.r.clip(-1800,1800),r.sx.clip(-1800,1800))[0,1].round(3))
L=r[r.late==1]; print("LATE MISSES",len(L),"median delay past our estimate",L.r.median(),"median worst-segment excess",L.mx.median(),"over limit by",L.over.median())
print("fixed if worst segment had been typical:",(L.over<=L.mx).mean().round(3)," worst segment >=60s",(L.mx>=60).mean().round(3),">=120s",(L.mx>=120).mean().round(3),">=300s",(L.mx>=300).mean().round(3)); H=r[(r.late==0)&(r.early==0)]; print("hits: worst seg median",H.mx.median(),">=120",(H.mx>=120).mean().round(3),">=300",(H.mx>=300).mean().round(3))
# null: same segment variances but gaussian & independent
v=db.execute("select route,dir,stop_id,avg(x) mu,stddev(x) sd,count(*) n from sg group by 1,2,3").df(); print("segments",len(v))
# variance decomposition of path excess
q("with s as(select *,x-avg(x) over(partition by route,dir,stop_id) c from sg), t as(select trip_id,d,veh,sum(c) tot,sum(c*c) ss,count(*) n from s group by 1,2,3 having count(*)>=15) select avg(tot*tot) var_trip,avg(ss) indep_part,avg(ss)/avg(tot*tot) share_independent,avg(n) from t")
q("select case when x<-60 then 'a <-60' when x<-20 then 'b -60..-20' when x<20 then 'c ~0' when x<60 then 'd 20-60' when x<120 then 'e 60-120' when x<300 then 'f 2-5min' else 'g 5+min' end b,count(*)/sum(count(*)) over() shr,sum(x*x)/sum(sum(x*x)) over() sq,sum(greatest(x,0))/sum(sum(greatest(x,0))) over() delay from sg group by 1 order by 1")
print("where: concentration of big stalls (x>=120)"); v=db.execute("select route,dir,stop_id,count(*) n,sum((x>=120)::int) big,sum(case when x>=120 then x else 0 end) bx,sum(x*x) sq from sg group by 1,2,3").df().sort_values("bx",ascending=False); print("segments",len(v),"top 1% hold",(v.bx.head(len(v)//100).sum()/v.bx.sum()).round(3),"top5%",(v.bx.head(len(v)//20).sum()/v.bx.sum()).round(3),"top 10%",(v.bx.head(len(v)//10).sum()/v.bx.sum()).round(3))
r.to_parquet("an/d1.parquet"); print(round(time.time()-t))
