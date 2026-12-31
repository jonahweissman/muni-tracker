import sys; sys.path.insert(0,'../../research'); from common import *
db=con()
# does place matter beyond route & horizon? miss rate by ~500m cell of target stop, split-half by week
d=db.execute("select round(lat/0.0045) a, round(lon/0.0057) b, route, day, hz, undep, chain, 1-ok miss, least(greatest(err,-1200),1200) err from train").df()
d['exp']=d.groupby(['route','hz','undep'])['miss'].transform('mean'); d['r']=d.miss-d.exp; d['half']=d.day.astype(int)%2
g=d.groupby(['a','b','half']).r.agg(['mean','count']).unstack(); g=g[(g['count'].min(axis=1)>1500)]
print('cells',len(g),'split-half r of excess miss rate',round(np.corrcoef(g['mean'][0],g['mean'][1])[0,1],3),'sd of excess (pts)',round(100*g['mean'].mean(axis=1).std(),2))
for lab,key in (('route-dir',['route']),('veh',None)): pass
v=db.execute("select veh, route, day, least(greatest(err,-1200),1200) e from train where undep=0").df(); v['r']=v.e-v.groupby(['route'])['e'].transform('mean'); v['half']=v.day.astype(int)%2
gv=v.groupby(['veh','half']).r.agg(['mean','count']).unstack(); gv=gv[gv['count'].min(axis=1)>300]; print('vehicles',len(gv),'split-half r of bias',round(np.corrcoef(gv['mean'][0],gv['mean'][1])[0,1],3),'sd sec',round(gv['mean'].mean(axis=1).std(),1))
b=db.execute("select block||'_'||(case when dow in (0,6) then 'we' else 'wd' end) bk, route, day, least(greatest(o_ns_err,-900),900) e from train where undep=1 and block is not null and o_ns_err is not null").df(); b['r']=b.e-b.groupby('route')['e'].transform('mean'); b['half']=b.day.astype(int)%2
gb=b.groupby(['bk','half']).r.agg(['mean','count']).unstack(); gb=gb[gb['count'].min(axis=1)>100]; print('runs',len(gb),'split-half r of departure lateness',round(np.corrcoef(gb['mean'][0],gb['mean'][1])[0,1],3),'sd sec',round(gb['mean'].mean(axis=1).std(),1))
r=db.execute("select route,dir,median(err) med,avg(abs(err)) mae,100*avg(ok) acc,count(*) n from train group by 1,2 having count(*)>5000 order by med").df(); print(r.head(5).round(1).to_string(index=False)); print(r.tail(8).round(1).to_string(index=False))
print('share of route-dirs with positive median (bus later than predicted):',(r.med>0).mean().round(2))
c=b.dropna(); g2=c.groupby(['bk','half']).r.agg(['mean','count']).unstack(); g2=g2[g2['count'].min(axis=1)>100].dropna(); print('runs clean',len(g2),np.corrcoef(g2['mean'][0],g2['mean'][1])[0,1].round(3))
