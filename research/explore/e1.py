import sys; sys.path.insert(0,'../../research'); from common import *
db=con()
def q(t,s): print('##',t); print(db.execute(s).df().round(3).to_string(index=False),'\n')
A="count(*)/1e6 n_M,100*avg(ok) acc,avg(abs(err)) mae,median(err) med,quantile_cont(err,.1) p10,quantile_cont(err,.9) p90"
q('all',f"select {A} from train")
q('hz',f"select hz,{A} from train group by 1 order by 1")
q('state: 0=en route; undep chain0 = at terminal w/out earlier trip; chain>=1 = still on earlier trip',f"select undep,least(chain,2) AS ch,{A}, 100*count(*)/sum(count(*)) over() AS pct_rows, 100*sum(1-ok)/sum(sum(1-ok)) over() AS pct_misses from train group by 1,2 order by 1,2")
q('state x hz acc',"pivot (select hz, case when undep=0 then 'enroute' when chain=0 then 'terminal' else 'prevtrip' end st, 100*avg(ok) a from train group by 1,2) on st using first(a) order by hz")
q('H3 counterfactual: shift undeparted preds by actual error at stop 2',f"""with x as (select *,err-o_ns_err e2 from train where undep=1 and stops_away>0 and o_ns_err is not null)
select least(chain,1) ch, 100*avg(ok) acc, 100*avg((e2+h-60*m between -({EARLY}) and ({LATE}))::int) acc_known_dep, avg(abs(err)) mae, avg(abs(e2)) mae_known, corr(err,o_ns_err) r, avg(abs(o_ns_err)) dep_mae, median(o_ns_err) dep_med from x group by 1""")
q('H5 predicted departure vs schedule',"select least(chain,1) ch, avg((abs(dep_dev)<=5)::int) eq, avg((abs(dep_dev)<=60)::int) w1m, quantile_cont(dep_dev,[.05,.25,.5,.75,.95]) qs, avg((to_sdep<0)::int) sched_passed from train where undep=1 group by 1")
q('pred rt vs sched rt vs usual, en route',"select undep, corr(prt,srt) c_ps, corr(prt,urt) c_pu, corr(o_rt,prt) c_op, corr(o_rt,srt) c_os, corr(o_rt,urt) c_ou, avg((abs(prt-srt)<=2)::int) eq_sched, avg(abs(o_rt-prt)) mae_p,avg(abs(o_rt-srt)) mae_s,avg(abs(o_rt-urt)) mae_u, median(o_rt-prt) mp, median(o_rt-urt) mu from train where stops_away>0 group by 1")
