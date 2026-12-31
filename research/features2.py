"""Version 2 adds the bus's own recent behaviour. Build data/research/f2-<month>.parquet: a sample of predictions with outcome,
knowable-at-the-time features (k_ prefix free; oracle columns start with o_).
Usage: features.py base | features.py month YYYY-MM"""
import sys, time
import duckdb
D = "/Users/jonah/code/muni-tracker/data/research/"
MONTHS = ["2026-09", "2026-10", "2026-11"]
t0 = time.time()
def connect(p):
    db = duckdb.connect(p)
    db.execute(f"SET TimeZone='America/Los_Angeles'; SET memory_limit='{sys.argv[-1] if sys.argv[-1].endswith('GB') else '9GB'}'; SET preserve_insertion_order=false; SET temp_directory='{D}tmp'")
    return db
def step(db, name, sql):
    db.execute(sql); print(f"{time.time()-t0:6.0f}s {name}", flush=True)

if sys.argv[1] == "base":
    db = connect(D + "base.duckdb")
    files = [f"{D}research-{m}/obs-{m}.parquet" for m in MONTHS]
    step(db, "ts0", f"""CREATE OR REPLACE TABLE ts0 AS
      WITH a AS (SELECT trip_id, service_date AS d, vehicle_id AS veh, route_id AS route, direction_id AS dir,
                 seq, stop_id, sched_arr AS s, obs_arr AS o,
                 count(*) OVER (PARTITION BY trip_id, service_date, vehicle_id, seq) AS c
                 FROM read_parquet({files}) WHERE service_date >= '20260915')
      SELECT * EXCLUDE c FROM a WHERE c = 1""")
    step(db, "seg", """CREATE OR REPLACE TABLE seg AS
      WITH x AS (SELECT *, lag(o) OVER w AS po, lag(s) OVER w AS ps, lag(seq) OVER w AS pseq, lag(stop_id) OVER w AS pstop
                 FROM ts0 WINDOW w AS (PARTITION BY trip_id, d, veh ORDER BY seq))
      SELECT trip_id, d, veh, route, dir, seq, stop_id, pstop, o, o - po AS run, s - ps AS srun, pseq,
             hour(to_timestamp(s)) // 2 AS hb, (dayofweek(strptime(d, '%Y%m%d')) IN (0, 6))::INT AS wkend
      FROM x WHERE pseq = seq - 1""")
    # usual running time: train days only (through Oct 31)
    step(db, "usual", """CREATE OR REPLACE TABLE usual AS
      SELECT route, dir, pstop, stop_id, wkend, hb, median(run) AS u, count(*) AS n FROM seg
      WHERE seq > 2 AND d BETWEEN '20260915' AND '20261031' GROUP BY ALL HAVING count(*) >= 8""")
    step(db, "usual_all", """CREATE OR REPLACE TABLE usual_all AS
      SELECT route, dir, pstop, stop_id, median(run) AS u FROM seg
      WHERE seq > 2 AND d BETWEEN '20260915' AND '20261031' GROUP BY ALL HAVING count(*) >= 5""")
    step(db, "ts", """CREATE OR REPLACE TABLE ts AS
      SELECT t.*, g.run, g.seq > 2 AS okseg,
             coalesce(us.u, ua.u, g.srun, 0) AS u,
             sum(CASE WHEN t.seq > 2 THEN coalesce(us.u, ua.u, g.srun, 0) ELSE 0 END)
               OVER (PARTITION BY t.trip_id, t.d, t.veh ORDER BY t.seq) AS cu
      FROM ts0 t LEFT JOIN seg g USING (trip_id, d, veh, seq)
      LEFT JOIN usual us ON us.route = t.route AND us.dir = t.dir AND us.pstop = g.pstop AND us.stop_id = t.stop_id AND us.wkend = g.wkend AND us.hb = g.hb
      LEFT JOIN usual_all ua ON ua.route = t.route AND ua.dir = t.dir AND ua.pstop = g.pstop AND ua.stop_id = t.stop_id""")
    # slowness by 5-min bin: running time over usual, for segments that ended in the bin
    step(db, "slow", """CREATE OR REPLACE TABLE slow5 AS
      SELECT o // 300 AS b, sum(least(run, 6 * u + 120)) AS r, sum(u) AS u FROM ts
      WHERE okseg AND run >= 0 AND u > 0 GROUP BY 1""")
    step(db, "slowr", """CREATE OR REPLACE TABLE slowr AS
      SELECT route, dir, o // 300 AS b, sum(least(run, 6 * u + 120)) AS r, sum(u) AS u FROM ts
      WHERE okseg AND run >= 0 AND u > 0 GROUP BY ALL""")
    step(db, "trip", """CREATE OR REPLACE TABLE trip AS
      SELECT trip_id, d, veh, any_value(route) route, any_value(dir) dir, max(seq) AS last_seq,
             max(CASE WHEN seq = 1 THEN s END) AS s1, max(CASE WHEN seq = 2 THEN s END) AS s2, max(CASE WHEN seq = 2 THEN o END) AS o2
      FROM ts0 GROUP BY 1, 2, 3""")
    step(db, "stops", f"CREATE OR REPLACE TABLE stops AS SELECT stop_id, any_value(stop_lat)::FLOAT lat, any_value(stop_lon)::FLOAT lon FROM read_parquet('{D}research-*/stops-*.parquet', union_by_name=true) GROUP BY 1")
    step(db, "wx", f"""CREATE OR REPLACE TABLE wx AS SELECT unnest(hourly.time) t, unnest(hourly.precipitation) rain, unnest(hourly.temperature_2m) AS temp_c, unnest(hourly.wind_gusts_10m) gust FROM read_json('{D}weather.json')""")
    step(db, "block", f"""CREATE OR REPLACE TABLE block AS SELECT split_part(trip_id, ':', 2) AS trip_id, any_value(replace(block_id, 'SF:', '')) AS block FROM read_parquet('{D}research-*/trips-*.parquet', union_by_name=true) GROUP BY 1""")
    print(db.execute("select count(*), count(distinct d), max(d) from ts").fetchone(), db.execute("select count(*) , avg(n) from usual").fetchone())
    sys.exit()

m = sys.argv[2]
db = connect(f"{D}work-{m}.duckdb")
db.execute(f"ATTACH '{D}base.duckdb' AS b (READ_ONLY)")
P = f"read_parquet('{D}research-{m}/pred-{m}.parquet')"
start = 1789628400  # Sep 17 00:00 PDT
step(db, "tp", f"""CREATE OR REPLACE TABLE tp AS
  WITH a AS (SELECT poll_ts, trip_id, start_date AS d, vehicle_id AS veh, any_value(route_id) AS route, min(seq) AS ns,
        arg_min(pred_arr, seq) FILTER (seq > 1 AND pred_arr IS NOT NULL) AS p_ns, min(seq) FILTER (seq > 1 AND pred_arr IS NOT NULL) AS ns2,
        max(pred_dep) FILTER (seq = 1) AS pdep, arg_max(pred_arr, seq) AS p_end, max(seq) AS mx
        FROM {P} WHERE poll_ts >= {start} GROUP BY ALL)
  SELECT *, row_number() OVER w - 1 AS chain, lag(p_end) OVER w AS inc_end, lag(trip_id) OVER w AS inc_trip
  FROM a WINDOW w AS (PARTITION BY poll_ts, veh ORDER BY p_ns)""")
step(db, "smp", f"""CREATE OR REPLACE TABLE smp AS
  SELECT poll_ts, trip_id, start_date AS d, vehicle_id AS veh, route_id AS route, seq, stop_id, pred_arr AS p FROM {P}
  WHERE poll_ts >= {start} AND seq > 1 AND pred_arr > poll_ts AND pred_arr < poll_ts + 3660
    AND hash(poll_ts, trip_id, seq) % 10 = 0""")
step(db, "j1", """CREATE OR REPLACE TABLE j1 AS
  SELECT s.*, t.o, t.s, t.dir, t.cu, k.ns, k.ns2, k.p_ns, k.pdep, k.chain, k.inc_end, r.last_seq, r.s1, r.o2, r.s2,
         a.s AS s_ns, a.o AS o_ns, a.cu AS cu_ns, a.stop_id AS stop_ns, bl.block
  FROM smp s JOIN b.ts t USING (trip_id, d, veh, seq) JOIN tp k USING (poll_ts, trip_id, d, veh)
  JOIN b.trip r USING (trip_id, d, veh) LEFT JOIN b.block bl USING (trip_id)
  LEFT JOIN b.ts a ON a.trip_id = s.trip_id AND a.d = s.d AND a.veh = s.veh AND a.seq = k.ns2
  WHERE abs(t.o - s.p) < 21600""")
# the last bus on this route to reach the target stop at least a minute before the snapshot
step(db, "lead", """CREATE OR REPLACE TABLE lead AS
  WITH arr AS (SELECT route, dir, stop_id, o, s, cu, trip_id, d, veh FROM b.ts WHERE seq > 1),
  q AS (SELECT j.poll_ts, j.trip_id, j.seq, j.route, j.dir, j.stop_id, j.stop_ns, j.poll_ts - 60 AS cut FROM j1 j)
  SELECT q.poll_ts, q.trip_id, q.seq, x.o AS lo, x.s AS ls, x.cu AS lcu, y.o AS lo_ns, y.cu AS lcu_ns
  FROM q ASOF JOIN arr x ON q.route = x.route AND q.dir = x.dir AND q.stop_id = x.stop_id AND q.cut >= x.o
  LEFT JOIN b.ts y ON y.trip_id = x.trip_id AND y.d = x.d AND y.veh = x.veh AND y.stop_id = q.stop_ns""")
db.execute("""CREATE OR REPLACE TABLE lead AS SELECT poll_ts, trip_id, seq, any_value(lo) lo, any_value(ls) ls, any_value(lcu) lcu, any_value(lo_ns) lo_ns, any_value(lcu_ns) lcu_ns FROM lead GROUP BY 1,2,3""")
# this bus 15 minutes ago: what was predicted then for its current next stop and for the target
step(db, "slip", f"""CREATE OR REPLACE TABLE slip AS
  WITH g AS (SELECT poll_ts, lag(poll_ts) OVER (ORDER BY poll_ts) AS pv FROM (SELECT DISTINCT poll_ts FROM tp)),
  a AS (SELECT j.poll_ts, j.trip_id, j.d, j.veh, j.seq, j.ns2, g.pv FROM j1 j JOIN g USING (poll_ts) WHERE j.poll_ts - g.pv < 1500),
  o AS (SELECT poll_ts AS pv, trip_id, start_date AS d, vehicle_id AS veh, seq, pred_arr AS q FROM {P} WHERE pred_arr < poll_ts + 5400)
  SELECT a.poll_ts, a.trip_id, a.seq, any_value(o1.q) AS q_t, any_value(o2.q) AS q_n, any_value(a.poll_ts - a.pv) AS back
  FROM a LEFT JOIN o o1 ON o1.pv = a.pv AND o1.trip_id = a.trip_id AND o1.d = a.d AND o1.veh = a.veh AND o1.seq = a.seq
         LEFT JOIN o o2 ON o2.pv = a.pv AND o2.trip_id = a.trip_id AND o2.d = a.d AND o2.veh = a.veh AND o2.seq = a.ns2 GROUP BY 1, 2, 3""")
# this bus's previous departures today: how late against the timetable, known by now
step(db, "prevdep", """CREATE OR REPLACE TABLE pd AS
  WITH v AS (SELECT d, veh, o2, o2 - s2 AS late, avg(greatest(least(o2 - s2, 900), -300)) OVER (PARTITION BY d, veh ORDER BY o2) AS avg_late,
             count(*) OVER (PARTITION BY d, veh ORDER BY o2) AS k FROM b.trip WHERE o2 IS NOT NULL)
  SELECT j.poll_ts, j.veh, j.d, v.late, v.avg_late, v.k FROM (SELECT DISTINCT poll_ts, veh, d FROM j1) j
  ASOF JOIN v ON v.d = j.d AND v.veh = j.veh AND j.poll_ts - 60 >= v.o2""")
# where the vehicle really is, and whether it is moving
step(db, "gps", f"""CREATE OR REPLACE TABLE gps AS
  WITH v AS (SELECT poll_ts, vehicle_id AS veh, any_value(lat) lat, any_value(lon) lon, any_value(trip_id) AS vt FROM read_parquet('{D}research-{m}/vp-{m}.parquet') GROUP BY 1, 2),
  w AS (SELECT *, lag(lat) OVER z AS la, lag(lon) OVER z AS lo, lag(poll_ts) OVER z AS lt FROM v WINDOW z AS (PARTITION BY veh ORDER BY poll_ts))
  SELECT poll_ts, veh, lat AS vlat, lon AS vlon, (coalesce(vt, '') = '')::INT AS notrip,
    CASE WHEN poll_ts - lt < 700 THEN sqrt(pow((lat - la) * 111000, 2) + pow((lon - lo) * 88000, 2)) END AS moved FROM w""")
# rolling slowness, prefix sums over 5-min bins
db.execute("CREATE OR REPLACE TABLE cs AS SELECT b, sum(r) OVER (ORDER BY b) cr, sum(u) OVER (ORDER BY b) cu FROM b.slow5")
step(db, "rslow", """CREATE OR REPLACE TABLE rs AS
  SELECT j.poll_ts, j.route, j.dir, sum(w.r) / nullif(sum(w.u), 0) AS rslow FROM (SELECT DISTINCT poll_ts, route, dir FROM j1) j
  JOIN b.slowr w ON w.route = j.route AND w.dir = j.dir AND w.b BETWEEN j.poll_ts // 300 - 6 AND j.poll_ts // 300 - 1 GROUP BY 1,2,3""")
step(db, "feat", f"""COPY (
  SELECT j.poll_ts, j.d AS service_date, strftime(to_timestamp(j.poll_ts), '%Y%m%d') AS day, j.trip_id, j.veh, j.block, j.route, j.dir::INT AS dir,
    j.seq, j.stop_id, st.lat, st.lon, j.last_seq, (j.seq - 1) / (j.last_seq - 1) AS pos,
    j.p - j.poll_ts AS h, j.o - j.p AS err, (j.p - j.poll_ts) // 60 AS m,
    (j.ns = 1)::INT AS undep, j.chain, j.seq - j.ns2 AS stops_away,
    j.p - j.p_ns AS prt, j.s - j.s_ns AS srt, j.cu - j.cu_ns AS urt, j.o - j.o_ns AS o_rt,
    j.p_ns - j.s_ns AS cur_delay, j.p - j.s AS pred_delay, j.pdep - j.s1 AS dep_dev, j.s1 - j.poll_ts AS to_sdep,
    j.s1 - j.inc_end AS slack, j.pdep - j.inc_end AS pslack,
    j.o_ns - j.p_ns AS o_ns_err,
    l.lo - l.lo_ns - (l.lcu - l.lcu_ns) AS lead_res, l.lo - l.lo_ns AS lead_rt, j.poll_ts - l.lo AS lead_age, l.lo - l.ls AS lead_late, j.p - l.lo AS pgap, j.s - l.ls AS sgap,
    (c1.cr - c0.cr) / (c1.cu - c0.cu) AS slow30, rs.rslow,
    (d1.cr - c1.cr) / nullif(d1.cu - c1.cu, 0) AS o_slow,
    hour(to_timestamp(j.poll_ts)) + minute(to_timestamp(j.poll_ts)) / 60 AS hod, dayofweek(to_timestamp(j.poll_ts)) AS dow,
    wx.rain, wx.temp_c AS temp, wx.gust,
    j.p - sl.q_t AS slip_t, j.p_ns - sl.q_n AS slip_n, sl.back, pd.late AS last_dep_late, pd.avg_late AS day_dep_late, pd.k AS day_deps,
    gp.notrip, gp.moved, sqrt(pow((gp.vlat - sn.lat) * 111000, 2) + pow((gp.vlon - sn.lon) * 88000, 2)) AS dist_ns,
    sqrt(pow((gp.vlat - st.lat) * 111000, 2) + pow((gp.vlon - st.lon) * 88000, 2)) AS dist_t
  FROM j1 j LEFT JOIN lead l USING (poll_ts, trip_id, seq) LEFT JOIN rs USING (poll_ts, route, dir)
  LEFT JOIN slip sl USING (poll_ts, trip_id, seq) LEFT JOIN pd ON pd.poll_ts = j.poll_ts AND pd.veh = j.veh AND pd.d = j.d
  LEFT JOIN gps gp ON gp.poll_ts = j.poll_ts AND gp.veh = j.veh LEFT JOIN b.stops sn ON sn.stop_id = j.stop_ns
  LEFT JOIN b.stops st ON st.stop_id = j.stop_id LEFT JOIN b.wx ON wx.t = j.poll_ts // 3600 * 3600
  LEFT JOIN cs c1 ON c1.b = j.poll_ts // 300 - 1 LEFT JOIN cs c0 ON c0.b = j.poll_ts // 300 - 7
  LEFT JOIN cs d1 ON d1.b = greatest(j.poll_ts // 300, j.o // 300)
) TO '{D}f2-{m}.parquet' (COMPRESSION zstd)""")
print(db.execute(f"select count(*), count(distinct day), (select count(*) from smp) from '{D}f2-{m}.parquet'").fetchone())
