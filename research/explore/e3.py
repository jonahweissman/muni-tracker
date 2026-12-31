# local traffic oracle: other trips' slowness on the SAME stop-to-stop segments during +-20 min of when our bus crosses them
import sys; sys.path.insert(0,'../../research'); from common import *
db=duckdb.connect(); db.execute(f"ATTACH '{D}base.duckdb' AS b (READ_ONLY); SET TimeZone='America/Los_Angeles'")
db.execute(f"""create temp table t as select trip_id,d,veh,route,dir,seq,stop_id,o,run,u, lag(stop_id) over (partition by trip_id,d,veh order by seq) ps from b.ts where d between '20261018' and '20261031'""")
db.execute("create temp table sg as select *, least(run-u,600) x from t where seq>2 and ps is not null and run>=0 and u>0")
# other buses (any route) on same physical segment within 20 min
db.execute("""create temp table loc as select a.trip_id,a.d,a.veh,a.seq,avg(c.x) ox,count(*) n from sg a join sg c on a.ps=c.ps and a.stop_id=c.stop_id and c.o between a.o-1200 and a.o+1200 and not(c.trip_id=a.trip_id and c.d=a.d) group by 1,2,3,4""")
print(db.execute("""select count(*) n, corr(a.x,l.ox) r_segment from sg a join loc l using(trip_id,d,veh,seq)""").fetchall())
db.execute("""create temp table cum as select sg.trip_id,sg.d,sg.veh,sg.seq,sum(coalesce(l.ox,0)) over w co, sum(sg.x) over w cx from sg left join loc l using(trip_id,d,veh,seq) window w as (partition by sg.trip_id,sg.d,sg.veh order by sg.seq)""")
r=db.execute(f"""with p as (select * from '{D}train.parquet' where day between '20261018' and '20261031' and stops_away>=3)
 select p.undep, least(greatest(o_rt-prt,-1200),1200)::double y, (urt-prt)::double u, (c.co-c0.co)::double loc, prt::double prt from p join cum c on c.trip_id=p.trip_id and c.d=p.service_date and c.veh=p.veh and c.seq=p.seq join cum c0 on c0.trip_id=p.trip_id and c0.d=p.service_date and c0.veh=p.veh and c0.seq=p.seq-p.stops_away""").df().dropna()
for k,g in r.groupby('undep'):
    y=g.y-g.y.mean(); 
    def r2(c): X=np.column_stack([np.ones(len(g))]+[g[i].clip(-1200,1200) for i in c]); b=np.linalg.lstsq(X,g.y,rcond=None)[0]; return round(1-((g.y-X@b)**2).sum()/(y**2).sum(),3),b.round(2)
    print('undep',k,'n',len(g),'R2 of running-time error: usual',r2(['u']),'local traffic',r2(['loc']),'both',r2(['u','loc']))
