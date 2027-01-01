import duckdb,pandas as pd,numpy as np; D="/Users/jonah/code/muni-tracker/data/research/"; pd.set_option("display.width",230)
db=duckdb.connect("an/d2.duckdb"); db.execute("SET threads=3; SET memory_limit='3GB'; SET TimeZone='America/Los_Angeles'"); db.execute(f"attach '{D}base.duckdb' as b (read_only)")
q=lambda s,n=None:print(db.execute(s).df().round(2).to_string(),"\n")
db.execute("""create or replace table g as select t.trip_id,t.d,t.veh,t.route,t.dir,t.seq,t.stop_id,t.run,t.u,t.run-t.u x,t.o,t.o-t.s sl,lag(t.stop_id) over w ps,lag(t.o-t.s) over w sl0,lead(t.run-t.u) over w x1,lag(t.run-t.u) over w x0,max(seq) over(partition by trip_id,d,veh) ls,bl.block
 from b.ts t left join b.block bl using(trip_id) where t.d between '20260917' and '20261114' window w as(partition by t.trip_id,t.d,t.veh order by t.seq)""")
db.execute(f"create or replace table nm as select stop_id,any_value(stop_name) nm from read_parquet('{D}research-*/stops-*.parquet',union_by_name=true) group by 1")
db.execute("delete from g where run is null or run<0 or run>5400 or seq<=2")
print("glitch check: big stall followed by offsetting fast segment"); q("select avg((x1<-.5*x)::int) offset_after,avg((x0<-.5*x)::int) offset_before,count(*) n from g where x>=120")
q("select avg((seq=ls)::int) last_stop,avg((seq>=ls-1)::int) last2,avg((seq=3)::int) s3,avg((seq<=5)::int) s5,sum(case when seq=ls then x end)/sum(x) sh_last,sum(case when seq=3 then x end)/sum(x) sh3 from g where x>=120")
db.execute("""create or replace table sp as select route,dir,ps,stop_id,count(*) n,avg((x>=120)::int) p,avg((x>=300)::int) p5,sum(case when x>=120 then x else 0 end) bx,sum(case when x>=120 and d<'20261015' then x else 0 end) b1,sum(case when x>=120 and d>='20261015' then x else 0 end) b2,median(case when x>=120 then x end) md,median(u) u,
 avg(seq*1.0/ls) pos,avg((x>=120)::int) filter(sl0<-60) pe,avg((x>=120)::int) filter(sl0>120) pl,min(seq) seq from g group by 1,2,3,4""")
q("""select sp.route r,sp.dir,a.nm frm,c.nm "to",n,round(100*p,1) pct,md,u,pos,round(100*pe) pct_if_early,round(100*pl) pct_if_late,round(100*bx/sum(bx) over(),2) sh from sp left join nm a on a.stop_id=ps left join nm c on c.stop_id=sp.stop_id order by bx desc limit 45""")
print("split half rank corr",db.execute("select corr(ln(1+b1),ln(1+b2)) from sp where n>200").fetchone()); print("top 1% chosen on first half hold in second half:",db.execute("select sum(b2) filter(k<=(select count(*)/100 from sp))/sum(b2) from (select *,row_number() over(order by b1 desc) k from sp)").fetchone())
