"""Round 3 signals from 5-minute bus positions, for every row of feat_days. Usage: signals3.py DAY..."""
import os, sys, time
import duckdb
from concurrent.futures import ProcessPoolExecutor
D = "/Users/jonah/code/muni-tracker/data/research/"; STALL = os.environ.get("STALL") == "1"; OUT = D + ("sig3b/" if STALL else "sig3/")
def dist(a, b): return f"sqrt(pow(({a}.lat-{b}.lat)*111000,2)+pow(({a}.lon-{b}.lon)*88000,2))"
def day(d):
    out = f"{OUT}{d}.parquet"
    if os.path.exists(out): return d, 0, 0
    t0 = time.time(); m = f"{d[:4]}-{d[4:6]}"; db = duckdb.connect(); q = db.execute
    q(f"SET TimeZone='America/Los_Angeles'; SET memory_limit='3GB'; SET threads=3; SET temp_directory='{D}tmp'; ATTACH '{D}ref.duckdb' AS r (READ_ONLY)")
    lo = q(f"select epoch(strptime('{d}','%Y%m%d')::TIMESTAMP AT TIME ZONE 'America/Los_Angeles')::BIGINT").fetchone()[0]
    q(f"CREATE TEMP TABLE f AS SELECT *, seq - stops_away AS ns FROM '{D}feat_days/{d}.parquet'")
    q(f"""CREATE TEMP TABLE v AS SELECT poll_ts, vehicle_id AS veh, any_value(trip_id) AS trip_id, any_value(route_id) AS route, any_value(seq)::INT AS s, any_value(lat) AS lat, any_value(lon) AS lon
      FROM '{D}research-{m}/vp-{m}.parquet' WHERE poll_ts >= {lo} AND poll_ts < {lo} + 90000 GROUP BY 1, 2""")
    q("CREATE TEMP TABLE p AS SELECT poll_ts, row_number() OVER (ORDER BY poll_ts) AS k FROM (SELECT DISTINCT poll_ts FROM v)")
    # S1, S2: same bus 5, 10, 15 min earlier, and time since it last moved more than 50 m between snapshots
    q(f"""CREATE TEMP TABLE w AS WITH a AS (SELECT v.*, lag(poll_ts) OVER w AS t1, lag(lat) OVER w AS la1, lag(lon) OVER w AS lo1, lag(poll_ts,2) OVER w AS t2, lag(lat,2) OVER w AS la2, lag(lon,2) OVER w AS lo2,
        lag(poll_ts,3) OVER w AS t3, lag(lat,3) OVER w AS la3, lag(lon,3) OVER w AS lo3, lag(s) OVER w AS s1, lag(trip_id) OVER w AS tr1, lag(s,2) OVER w AS s2, lag(trip_id,2) OVER w AS tr2
        FROM v WINDOW w AS (PARTITION BY veh ORDER BY poll_ts)),
      b AS (SELECT *, CASE WHEN poll_ts-t1<=420 THEN sqrt(pow((lat-la1)*111000,2)+pow((lon-lo1)*88000,2)) END AS m5, CASE WHEN poll_ts-t2<=780 THEN sqrt(pow((lat-la2)*111000,2)+pow((lon-lo2)*88000,2)) END AS m10,
        CASE WHEN tr1=trip_id AND poll_ts-t1<=420 THEN s-s1 END AS n5, CASE WHEN tr2=trip_id AND poll_ts-t2<=780 THEN s-s2 END AS n10 FROM a)
      SELECT *, poll_ts - max(CASE WHEN m5>50 OR m5 IS NULL THEN poll_ts END) OVER (PARTITION BY veh ORDER BY poll_ts ROWS UNBOUNDED PRECEDING) AS still FROM b""")
    q("CREATE TEMP TABLE s1 AS SELECT t.trip_id, t.stop_id, s.lat, s.lon FROM r.st t JOIN r.stops s USING (stop_id) WHERE t.seq = 1")
    q("""CREATE TEMP TABLE tv AS SELECT DISTINCT poll_ts, veh, trip_id, d, route, dir, undep, chain, ns FROM f""")
    q("CREATE TEMP TABLE at1 AS SELECT x.poll_ts, x.route, x.stop_id, count(DISTINCT v.veh) AS crowd FROM (SELECT DISTINCT tv.poll_ts, tv.route, s1.stop_id, s1.lat, s1.lon FROM tv JOIN s1 USING (trip_id)) x JOIN v ON v.poll_ts=x.poll_ts AND (v.route=x.route) AND " + dist("v", "x") + " < 200 GROUP BY 1,2,3")
    # usual cumulative travel time along each trip
    q(f"""CREATE TEMP TABLE sc AS WITH a AS (SELECT st.trip_id, tr.route, tr.dir, st.seq, st.stop_id, st.sec, lag(st.stop_id) OVER w AS pstop, st.sec-lag(st.sec) OVER w AS srun
        FROM r.st st JOIN r.tr tr USING (trip_id) WHERE st.trip_id IN (SELECT trip_id FROM v UNION SELECT trip_id FROM f) WINDOW w AS (PARTITION BY st.trip_id ORDER BY st.seq))
      SELECT a.*, CASE WHEN seq>2 THEN coalesce(us.u, ua.u, srun, 0) ELSE 0 END AS u FROM a
      LEFT JOIN r.usual us ON us.route=a.route AND us.dir=a.dir AND us.pstop=a.pstop AND us.stop_id=a.stop_id AND us.wk=(dayofweek(strptime('{d}','%Y%m%d')) IN (0,6))::INT AND us.hb=(a.sec//3600 % 24)//2
      LEFT JOIN r.usual_all ua ON ua.route=a.route AND ua.dir=a.dir AND ua.pstop=a.pstop AND ua.stop_id=a.stop_id""")
    q("CREATE TEMP TABLE cu AS SELECT trip_id, route, dir, seq, stop_id, pstop, u, sum(u) OVER (PARTITION BY trip_id ORDER BY seq) AS c FROM sc")
    # each 5-min hop of a bus: time used over usual time, credited to the stops it covered
    q("""CREATE TEMP TABLE hop AS SELECT w.veh, w.trip_id, w.poll_ts, w.poll_ts-w.t1 AS dt, a.c-b.c AS du, w.s, w.s1 FROM w JOIN cu a ON a.trip_id=w.trip_id AND a.seq=w.s JOIN cu b ON b.trip_id=w.trip_id AND b.seq=w.s1
      WHERE w.tr1=w.trip_id AND w.poll_ts-w.t1<=420 AND w.s1>=2 AND w.s>=w.s1""")
    # pool 15 min of one bus's hops, so a stalled bus counts and single-stop rounding does not dominate
    q("""CREATE TEMP TABLE h3 AS SELECT veh, trip_id, poll_ts, s, first_value(s1) OVER w AS a, sum(dt) OVER w AS dt, sum(du) OVER w AS du FROM hop WINDOW w AS (PARTITION BY veh, trip_id ORDER BY poll_ts RANGE BETWEEN 660 PRECEDING AND CURRENT ROW)""")
    if STALL:  # R1: hold-ups of other buses on the stretch ahead, last 40 min
        q("CREATE TEMP TABLE sl AS SELECT h.poll_ts, h.veh, c.route, c.dir, c.pstop, c.stop_id, h.dt-h.du AS ex FROM h3 h JOIN cu c ON c.trip_id=h.trip_id AND c.seq>h.a AND c.seq<=greatest(h.s,h.a+1) WHERE h.dt-h.du>=150")
        q("""COPY (WITH pth AS (SELECT t.poll_ts, t.trip_id, t.veh, t.d, c.seq, c.route, c.dir, c.pstop, c.stop_id FROM tv t JOIN cu c ON c.trip_id=t.trip_id AND c.seq>t.ns),
          x AS (SELECT p.poll_ts, p.trip_id, p.veh, p.d, p.seq, max(z.ex) AS ex, count(DISTINCT z.veh) AS n, max(z.poll_ts) AS lt FROM pth p JOIN sl z ON z.pstop=p.pstop AND z.stop_id=p.stop_id AND z.route=p.route AND z.dir=p.dir AND z.veh<>p.veh AND z.poll_ts<=p.poll_ts AND z.poll_ts>p.poll_ts-2400 GROUP BY ALL),
          y AS (SELECT p.poll_ts, p.trip_id, p.veh, p.d, p.seq, max(x.ex) OVER w AS st_max, max(x.n) OVER w AS st_n, p.poll_ts-max(x.lt) OVER w AS st_ago FROM pth p LEFT JOIN x USING (poll_ts,trip_id,veh,d,seq) WINDOW w AS (PARTITION BY p.poll_ts,p.trip_id,p.veh,p.d ORDER BY p.seq))
          SELECT f.poll_ts, f.trip_id, f.veh, f.d, f.seq, coalesce(st_max,0)::FLOAT AS st_max, coalesce(st_n,0)::FLOAT AS st_n, st_ago::FLOAT AS st_ago FROM f LEFT JOIN y USING (poll_ts,trip_id,veh,d,seq)) TO '%s' (COMPRESSION zstd)""" % out)
        a, b = q(f"select count(*), count(distinct (poll_ts,trip_id,veh,d,seq)) from '{out}'").fetchone(); assert a == b == q("select count(*) from f").fetchone()[0]; return d, a, round(time.time() - t0, 1)
    q("""CREATE TEMP TABLE sp AS SELECT h.poll_ts, h.veh, c.route, c.dir, c.pstop, c.stop_id, least(greatest(h.dt/greatest(h.du,60),.3),4) AS ratio FROM h3 h JOIN cu c ON c.trip_id=h.trip_id AND c.seq>h.a AND c.seq<=greatest(h.s,h.a+1) WHERE h.dt>=500""")
    q("CREATE TEMP TABLE op AS SELECT DISTINCT poll_ts FROM f")
    for n, k in (("lr", "route, dir, pstop, stop_id"), ("la", "pstop, stop_id")):
        kk = ", ".join("z." + x for x in k.split(", "))
        q(f"CREATE TEMP TABLE {n} AS SELECT op.poll_ts, {kk}, sum(z.ratio*exp((z.poll_ts-op.poll_ts)/900.0))/sum(exp((z.poll_ts-op.poll_ts)/900.0)) AS ratio FROM op JOIN sp z ON z.poll_ts<=op.poll_ts AND z.poll_ts>op.poll_ts-2700 GROUP BY ALL")
    q("""CREATE TEMP TABLE path AS SELECT t.poll_ts, t.trip_id, t.veh, t.d, c.seq, c.seq>t.ns AS on_, c.u, c.u*(lr.ratio-1) AS xr, c.u*(la.ratio-1) AS xa, lr.ratio IS NOT NULL AS hr, la.ratio IS NOT NULL AS ha
      FROM tv t JOIN cu c ON c.trip_id=t.trip_id AND c.seq>t.ns LEFT JOIN lr ON lr.poll_ts=t.poll_ts AND lr.route=c.route AND lr.dir=c.dir AND lr.pstop=c.pstop AND lr.stop_id=c.stop_id
      LEFT JOIN la ON la.poll_ts=t.poll_ts AND la.pstop=c.pstop AND la.stop_id=c.stop_id""")
    q("""CREATE TEMP TABLE pc AS SELECT poll_ts, trip_id, veh, d, seq, sum(coalesce(xr,0)) OVER w AS live_r, sum(CASE WHEN hr THEN u ELSE 0 END) OVER w/greatest(sum(u) OVER w,1) AS cov_r,
      sum(coalesce(xa,0)) OVER w AS live_a, sum(CASE WHEN ha THEN u ELSE 0 END) OVER w/greatest(sum(u) OVER w,1) AS cov_a FROM path WINDOW w AS (PARTITION BY poll_ts,trip_id,veh,d ORDER BY seq)""")
    # S5: order buses under way by usual time from their first stop
    q("""CREATE TEMP TABLE g AS SELECT x.*, lead(c) OVER w - c AS ahead, c - lag(c) OVER w AS behind, lead(r) OVER w AS r_ahead, lead(c,2) OVER w - lead(c) OVER w AS ahead2
      FROM (SELECT w.poll_ts, w.veh, cu.route, cu.dir, cu.c, h3.dt/greatest(h3.du,60) AS r FROM w JOIN cu ON cu.trip_id=w.trip_id AND cu.seq=w.s LEFT JOIN h3 ON h3.veh=w.veh AND h3.trip_id=w.trip_id AND h3.poll_ts=w.poll_ts WHERE w.s>1) x WINDOW w AS (PARTITION BY poll_ts,route,dir ORDER BY c,veh)""")
    q("CREATE TEMP TABLE last_ AS SELECT poll_ts, route, dir, arg_min(c, c) AS newest, arg_min(r, c) AS r_newest FROM g GROUP BY 1,2,3")
    q("""CREATE TEMP TABLE big AS SELECT f.poll_ts, f.trip_id, f.veh, f.d, f.seq, w.m5, w.m10, w.n5, w.n10, w.still,
        sqrt(pow((w.la1-s1.lat)*111000,2)+pow((w.lo1-s1.lon)*88000,2)) AS d1_5, sqrt(pow((w.la2-s1.lat)*111000,2)+pow((w.lo2-s1.lon)*88000,2)) AS d1_10, sqrt(pow((w.la3-s1.lat)*111000,2)+pow((w.lo3-s1.lon)*88000,2)) AS d1_15,
        pc.live_r, pc.cov_r, pc.live_a, pc.cov_a, CASE WHEN f.undep=0 THEN g.ahead ELSE l.newest END AS ahead, g.behind, CASE WHEN f.undep=0 THEN g.r_ahead ELSE l.r_newest END AS r_ahead, g.ahead2, coalesce(at1.crowd,0) AS crowd
      FROM f LEFT JOIN w ON w.poll_ts=f.poll_ts AND w.veh=f.veh LEFT JOIN s1 ON s1.trip_id=f.trip_id LEFT JOIN pc ON pc.poll_ts=f.poll_ts AND pc.trip_id=f.trip_id AND pc.veh=f.veh AND pc.d=f.d AND pc.seq=f.seq
      LEFT JOIN g ON g.poll_ts=f.poll_ts AND g.veh=f.veh AND g.route=f.route AND g.dir=f.dir::VARCHAR LEFT JOIN last_ l ON l.poll_ts=f.poll_ts AND l.route=f.route AND l.dir=f.dir::VARCHAR
      LEFT JOIN at1 ON at1.poll_ts=f.poll_ts AND at1.route=f.route AND at1.stop_id=s1.stop_id""")
    n, u = q("select count(*), count(distinct (poll_ts,trip_id,veh,d,seq)) from big").fetchone(); nf = q("select count(*) from f").fetchone()[0]; assert n == u == nf, (n, u, nf)
    fl = ", ".join(f"{c}::FLOAT AS {c}" for c in "m5 m10 n5 n10 still d1_5 d1_10 d1_15 live_r cov_r live_a cov_a ahead behind r_ahead ahead2 crowd".split())
    q(f"COPY (SELECT poll_ts, trip_id, veh, d, seq, {fl} FROM big) TO '{out}' (COMPRESSION zstd)"); return d, n, round(time.time() - t0, 1)
if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    with ProcessPoolExecutor(3) as ex:
        for r in ex.map(day, sys.argv[1:]): print(*r, flush=True)
