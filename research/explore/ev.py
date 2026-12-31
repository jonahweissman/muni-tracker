import sys; sys.path.insert(0,'../../research'); from common import *
from scipy import stats
f=sys.argv[1]; T='_feed' if len(sys.argv)>3 else ''; d=pd.read_parquet('pred_'+f+T+'.parquet')
# simple benchmarks fitted on train: horizon x state constant shift; route x hour running-time bias
db=con()
g=db.execute(f"select day,100*avg(ok) from train group by 1").df()
def line(n,x):
    dd=x.groupby('day').agg(a0=('a0','mean'),a1=('a1','mean'),am=('a_med','mean'),m0=('e0',lambda s:s.abs().mean()),m1=('e1',lambda s:s.abs().mean()))
    g=100*(dd.a1-dd.a0); t=stats.ttest_1samp(g,0).confidence_interval() if len(g)>2 else (np.nan,np.nan)
    print(f"{n:18s} n={len(x):8d} acc {100*x.a0.mean():.1f} -> {100*x.a1.mean():.1f} (gain {g.mean():.2f} [{t[0]:.2f},{t[1]:.2f}], {int((g>0).sum())}/{len(g)} days) mae {x.e0.abs().mean():.0f} -> {x.e1.abs().mean():.0f}; median err {x.e0.median():.0f} -> {x.e1.median():.0f}")
line('all',d)
d['hz']=pd.cut(d.h//60,[-1,5,10,15,20,30,45,60]); d['st']=np.where(d.undep==0,'en route',np.where(d.chain==0,'at terminal','prev trip'))
for k,x in d.groupby('hz',observed=True): line(str(k),x)
for k,x in d.groupby('st'): line(k,x)
if len(sys.argv)>2: line('excl Nov 26-29',d[~d.day.isin(['20261126','20261127','20261128','20261129'])])
r=d.groupby('route').agg(a0=('a0','mean'),a1=('a1','mean'),n=('h','size')); r['g']=100*(r.a1-r.a0); print('routes improved',(r.g>0).sum(),'of',len(r)); print(r.sort_values('g').round(3).iloc[[0,1,2,3,-5,-4,-3,-2,-1]].to_string())
d['dec']=pd.qcut(d.pwin,10); print('calibration of predicted chance:',d.groupby('dec',observed=True).agg(p=('pwin','mean'),a=('a1','mean')).round(3).values.tolist())

x=d.groupby('day').agg(a0=('a0','mean'),a1=('a1','mean')).mul(100).round(1); x['g']=(x.a1-x.a0).round(1); print(x.T.to_string())
e=pd.DataFrame(dict(k=[('trip '+t+'|'+p) for t,p in zip(d.trip_id,d.poll_ts.astype(str))],a0=d.a0,a1=d.a1)); print('fixed',round(100*(~d.a0&d.a1).mean(),1),'broken',round(100*(d.a0&~d.a1).mean(),1))