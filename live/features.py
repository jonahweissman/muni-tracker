"""Features for the arrival model, computed only from saved snapshots and the timetable.
The same code runs in training (over past days) and live, so the two cannot drift apart.

build(db) expects these tables, for one Pacific day so far:
  pred(poll_ts, trip_id, d, veh, seq, stop_id, p, pdep)      every trip-stop in each snapshot
  vp(poll_ts, veh, lat, lon, vt)                             vehicle positions
  st(trip_id, seq, stop_id, sec)  tr(trip_id, route, dir, block)  stops(stop_id, lat, lon)   timetable
  usual(route, dir, pstop, stop_id, wk, hb, u)  usual_all(route, dir, pstop, stop_id, u)     past run times
and out_polls(poll_ts), the snapshots to produce rows for. Leaves the result in table feat.
"""
FEATURES = """h undep chain stops_away seq pos prt srt urt prt_srt prt_urt cur_delay pred_delay dep_dev to_sdep slack pslack
slip_t slip_n own_slow rspeed rspeed_n cspeed veh_delay inc_undep last_dep_late day_dep_late day_deps l1 since_dep rlate
fgap fsgap gapr lead_delay notrip moved dist_ns dist_1 dist_t age hod wk lat lon""".split()


def midnight(d):  # GTFS clock: noon minus 12 hours
    return f"(epoch((strptime({d}, '%Y%m%d')::TIMESTAMP + INTERVAL 12 HOUR) AT TIME ZONE 'America/Los_Angeles')::BIGINT - 43200)"


def dist(a, b):
    return f"sqrt(pow(({a}.lat - {b}.lat) * 111000, 2) + pow(({a}.lon - {b}.lon) * 88000, 2))"


def build(db, sample=1):
    q = db.execute
    # timetable for the trips in play, with cumulative usual running time
    q("CREATE OR REPLACE TEMP TABLE td AS SELECT DISTINCT trip_id, d FROM pred")
    q(f"""CREATE OR REPLACE TEMP TABLE sc AS
      WITH a AS (SELECT td.trip_id, td.d, tr.route, tr.dir, tr.block, st.seq, st.stop_id, {midnight('td.d')} + st.sec AS s,
                 (dayofweek(strptime(td.d, '%Y%m%d')) IN (0, 6))::INT AS wk
                 FROM td JOIN st USING (trip_id) JOIN tr USING (trip_id)),
      b AS (SELECT *, lag(stop_id) OVER w AS pstop, s - lag(s) OVER w AS srun FROM a WINDOW w AS (PARTITION BY trip_id, d ORDER BY seq))
      SELECT b.*, max(b.seq) OVER (PARTITION BY trip_id, d) AS last_seq,
             sum(CASE WHEN seq > 2 THEN coalesce(us.u, ua.u, srun, 0) ELSE 0 END) OVER (PARTITION BY trip_id, d ORDER BY seq) AS cu
      FROM b LEFT JOIN usual us ON us.route = b.route AND us.dir = b.dir AND us.pstop = b.pstop AND us.stop_id = b.stop_id
                               AND us.wk = b.wk AND us.hb = hour(to_timestamp(b.s)) // 2
             LEFT JOIN usual_all ua ON ua.route = b.route AND ua.dir = b.dir AND ua.pstop = b.pstop AND ua.stop_id = b.stop_id""")
    # one row per vehicle-trip per snapshot
    q("""CREATE OR REPLACE TEMP TABLE tp0 AS
      SELECT poll_ts, trip_id, d, veh, min(seq) AS ns, min(seq) FILTER (seq > 1 AND p IS NOT NULL) AS ns2,
             arg_min(p, seq) FILTER (seq > 1 AND p IS NOT NULL) AS p_ns, max(pdep) FILTER (seq = 1) AS pdep, arg_max(p, seq) AS p_end
      FROM pred GROUP BY ALL""")
    q("""CREATE OR REPLACE TEMP TABLE tp AS
      -- sh: the feed misdates some trips around midnight by a day
      SELECT t.*, 86400 * round((t.p_ns - a.s) / 86400)::BIGINT AS sh, (t.ns = 1)::INT AS undep, a.route, a.dir, a.block, a.last_seq, a.s + sh AS s_ns, a.cu AS cu_ns, a.stop_id AS stop_ns, t.p_ns - a.s - sh AS late,
             f.s + sh AS s1, f.stop_id AS stop_1, row_number() OVER w - 1 AS chain, lag(t.p_end) OVER w AS inc_end,
             first_value(t.p_ns - a.s - sh) OVER w AS veh_delay, first_value((t.ns = 1)::INT) OVER w AS inc_undep
      FROM tp0 t JOIN sc a ON a.trip_id = t.trip_id AND a.d = t.d AND a.seq = t.ns2
      LEFT JOIN sc f ON f.trip_id = t.trip_id AND f.d = t.d AND f.seq = 1
      WINDOW w AS (PARTITION BY t.poll_ts, t.veh ORDER BY t.p_ns, t.trip_id)""")
    # the snapshot closest to 15 minutes earlier
    q("""CREATE OR REPLACE TEMP TABLE pv AS
      WITH g AS (SELECT DISTINCT poll_ts FROM tp0)
      SELECT a.poll_ts, arg_min(b.poll_ts, abs(a.poll_ts - b.poll_ts - 900)) AS pv FROM g a JOIN g b ON a.poll_ts - b.poll_ts BETWEEN 540 AND 1260 GROUP BY 1""")
    # progress since then: time used against usual time for the ground covered
    q("""CREATE OR REPLACE TEMP TABLE mv AS
      SELECT t.poll_ts, t.trip_id, t.d, t.veh, t.route, t.dir, t.p_ns - o.p_ns AS dt, t.cu_ns - o.cu_ns AS dcu
      FROM tp t JOIN pv USING (poll_ts) JOIN tp o ON o.poll_ts = pv.pv AND o.trip_id = t.trip_id AND o.d = t.d AND o.veh = t.veh
      WHERE t.undep = 0 AND o.undep = 0 AND t.ns2 > 2 AND o.ns2 > 2""")
    q("CREATE OR REPLACE TEMP TABLE rsp AS SELECT poll_ts, route, dir, sum(dt) / nullif(sum(dcu), 0) AS rspeed, count(*) AS rspeed_n FROM mv WHERE dcu > 0 GROUP BY 1, 2, 3")
    q("CREATE OR REPLACE TEMP TABLE csp AS SELECT poll_ts, sum(dt) / nullif(sum(dcu), 0) AS cspeed FROM mv WHERE dcu > 0 GROUP BY 1")
    q("CREATE OR REPLACE TEMP TABLE rl AS SELECT poll_ts, route, dir, median(late) AS rlate FROM tp WHERE undep = 0 GROUP BY 1, 2, 3")
    # departures as the feed showed them: lateness when each trip was first seen under way
    q("""CREATE OR REPLACE TEMP TABLE dp AS
      SELECT trip_id, d, veh, any_value(route) AS route, any_value(dir) AS dir, min(poll_ts) AS seen, arg_min(late, poll_ts) AS dl
      FROM tp WHERE undep = 0 GROUP BY 1, 2, 3 HAVING arg_min(ns2, poll_ts) <= 12""")
    q("""CREATE OR REPLACE TEMP TABLE vd AS
      SELECT t.poll_ts, t.veh, arg_max(dp.dl, dp.seen) AS last_dep_late, avg(greatest(least(dp.dl, 900), -300)) AS day_dep_late, count(*) AS day_deps
      FROM (SELECT DISTINCT poll_ts, veh FROM tp JOIN out_polls USING (poll_ts)) t JOIN dp ON dp.veh = t.veh AND dp.seen <= t.poll_ts GROUP BY 1, 2""")
    q("""CREATE OR REPLACE TEMP TABLE rd AS
      SELECT t.poll_ts, t.route, t.dir, arg_max(dp.dl, dp.seen) AS l1, t.poll_ts - max(dp.seen) AS since_dep
      FROM (SELECT DISTINCT poll_ts, route, dir FROM tp JOIN out_polls USING (poll_ts)) t
      JOIN dp ON dp.route = t.route AND dp.dir = t.dir AND dp.seen <= t.poll_ts AND dp.seen > t.poll_ts - 7200 GROUP BY 1, 2, 3""")
    q("""CREATE OR REPLACE TEMP TABLE gps AS SELECT v.*, """ + dist("v", "w") + """ AS moved FROM
      (SELECT poll_ts, veh, any_value(lat) AS lat, any_value(lon) AS lon, any_value(vt) AS vt FROM vp GROUP BY 1, 2) v
      ASOF LEFT JOIN (SELECT poll_ts + 200 AS t2, veh, any_value(lat) AS lat, any_value(lon) AS lon FROM vp GROUP BY 1, 2) w ON v.veh = w.veh AND v.poll_ts >= w.t2""")
    # predictions within the hour, with the bus ahead at the same stop
    q("""CREATE OR REPLACE TEMP TABLE pr AS
      WITH a AS (SELECT x.poll_ts, x.trip_id, x.d, x.veh, x.seq, x.stop_id, x.p, t.route, t.dir, t.late, c.s + t.sh AS s, c.cu
                 FROM pred x JOIN out_polls USING (poll_ts) JOIN tp t USING (poll_ts, trip_id, d, veh)
                 JOIN sc c ON c.trip_id = x.trip_id AND c.d = x.d AND c.seq = x.seq WHERE x.seq > 1 AND x.p > x.poll_ts AND x.p < x.poll_ts + 5400)
      SELECT *, p - lag(p) OVER w AS fgap, s - lag(s) OVER w AS fsgap, lag(late) OVER w AS lead_delay
      FROM a WINDOW w AS (PARTITION BY poll_ts, route, dir, stop_id ORDER BY p, trip_id)""")
    q(f"""CREATE OR REPLACE TABLE feat AS
      SELECT r.poll_ts, r.d, r.trip_id, r.veh, r.seq, r.stop_id, r.route, r.dir::INT AS dir, t.block, r.p,
        r.p - r.poll_ts AS h, t.undep, t.chain, r.seq - t.ns2 AS stops_away, (r.seq - 1) / (t.last_seq - 1) AS pos,
        r.p - t.p_ns AS prt, r.s - t.s_ns AS srt, r.cu - t.cu_ns AS urt, prt - srt AS prt_srt, prt - urt AS prt_urt,
        t.late AS cur_delay, r.p - r.s AS pred_delay, t.pdep - t.s1 AS dep_dev, t.s1 - r.poll_ts AS to_sdep,
        t.s1 - t.inc_end AS slack, t.pdep - t.inc_end AS pslack,
        r.p - o.p AS slip_t, t.p_ns - o2.p AS slip_n, mv.dt - mv.dcu AS own_slow, rsp.rspeed, rsp.rspeed_n, csp.cspeed, t.veh_delay, t.inc_undep,
        vd.last_dep_late, vd.day_dep_late, vd.day_deps, rd.l1, rd.since_dep, rl.rlate,
        r.fgap, r.fsgap, r.fgap / greatest(r.fsgap, 60) AS gapr, r.lead_delay,
        (coalesce(g.vt, '') = '')::INT AS notrip, g.moved, {dist('g','sn')} AS dist_ns, {dist('g','s1')} AS dist_1, {dist('g','sx')} AS dist_t,
        r.poll_ts - g.poll_ts AS age, hour(to_timestamp(r.poll_ts)) + minute(to_timestamp(r.poll_ts)) / 60 AS hod,
        (dayofweek(to_timestamp(r.poll_ts)) IN (0, 6))::INT AS wk, sx.lat, sx.lon
      FROM (SELECT * FROM pr WHERE p < poll_ts + 3660 AND hash(poll_ts, trip_id, seq) % {sample} = 0) r
      JOIN tp t USING (poll_ts, trip_id, d, veh) LEFT JOIN pv ON pv.poll_ts = r.poll_ts
      LEFT JOIN pred o ON o.poll_ts = pv.pv AND o.trip_id = r.trip_id AND o.d = r.d AND o.veh = r.veh AND o.seq = r.seq
      LEFT JOIN pred o2 ON o2.poll_ts = pv.pv AND o2.trip_id = r.trip_id AND o2.d = r.d AND o2.veh = r.veh AND o2.seq = t.ns2
      LEFT JOIN mv ON mv.poll_ts = r.poll_ts AND mv.trip_id = r.trip_id AND mv.d = r.d AND mv.veh = r.veh
      LEFT JOIN rsp ON rsp.poll_ts = r.poll_ts AND rsp.route = r.route AND rsp.dir = r.dir LEFT JOIN csp ON csp.poll_ts = r.poll_ts
      LEFT JOIN vd ON vd.poll_ts = r.poll_ts AND vd.veh = r.veh LEFT JOIN rd ON rd.poll_ts = r.poll_ts AND rd.route = r.route AND rd.dir = r.dir
      LEFT JOIN rl ON rl.poll_ts = r.poll_ts AND rl.route = r.route AND rl.dir = r.dir LEFT JOIN gps g ON g.poll_ts = r.poll_ts AND g.veh = r.veh
      LEFT JOIN stops sn ON sn.stop_id = t.stop_ns LEFT JOIN stops s1 ON s1.stop_id = t.stop_1 LEFT JOIN stops sx ON sx.stop_id = r.stop_id""")
