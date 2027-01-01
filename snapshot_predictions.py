# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "gtfs-realtime-bindings>=1.0.0",
#   "requests>=2.31",
# ]
# ///
"""One-shot snapshot of 511 GTFS-RT trip updates (predictions) for all
Muni routes. Designed to run on a schedule (GitHub Actions cron).

Writes snapshots/YYYY-MM-DD/HHMMSSZ.csv.gz (UTC). Ground truth arrives
later via the 511 monthly '-so' archive; join on trip_id + stop_sequence
+ service_date, so cadence and jitter don't affect accuracy — only
sample count.
"""

import csv
import gzip
import io
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from google.protobuf.json_format import MessageToDict
from google.transit import gtfs_realtime_pb2

HERE = Path(__file__).parent


def main() -> None:
    token = os.environ.get("TRANSIT_511_TOKEN", "").strip()
    if not token and (HERE / ".token").exists():
        token = (HERE / ".token").read_text().strip()
    if not token:
        sys.exit("TRANSIT_511_TOKEN not set")

    r = requests.get(
        f"https://api.511.org/transit/tripupdates?api_key={token}&agency=SF",
        timeout=60,
    )
    r.raise_for_status()
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(r.content)

    now = int(time.time())
    rows = []
    for ent in feed.entity:
        if not ent.HasField("trip_update"):
            continue
        tu = ent.trip_update
        vid = tu.vehicle.id if tu.HasField("vehicle") else ""
        for stu in tu.stop_time_update:
            rows.append([
                now, feed.header.timestamp or "",
                tu.trip.trip_id, tu.trip.start_date or "",
                tu.trip.route_id,
                tu.trip.direction_id if tu.trip.HasField("direction_id") else "",
                vid, stu.stop_id,
                stu.stop_sequence if stu.HasField("stop_sequence") else "",
                stu.arrival.time if stu.HasField("arrival") and stu.arrival.time else "",
                stu.departure.time if stu.HasField("departure") and stu.departure.time else "",
                stu.schedule_relationship,
            ])

    utc = datetime.fromtimestamp(now, timezone.utc)
    out_dir = HERE / "snapshots" / utc.strftime("%Y-%m-%d")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / (utc.strftime("%H%M%S") + "Z.csv.gz")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["poll_ts", "feed_ts", "trip_id", "start_date", "route_id",
                "direction_id", "vehicle_id", "stop_id", "stop_sequence",
                "pred_arrival_ts", "pred_departure_ts", "schedule_relationship"])
    w.writerows(rows)
    with gzip.open(out, "wt", newline="") as f:
        f.write(buf.getvalue())
    print(f"{out}: {len(rows)} prediction rows")

    # Vehicle positions: independent GPS record of where each bus actually
    # is, so stop passages can be bracketed without trusting predictions.
    try:
        r = requests.get(
            f"https://api.511.org/transit/vehiclepositions?api_key={token}&agency=SF",
            timeout=60,
        )
        r.raise_for_status()
        feed = gtfs_realtime_pb2.FeedMessage()
        feed.ParseFromString(r.content)
        vrows = []
        for ent in feed.entity:
            if not ent.HasField("vehicle"):
                continue
            v = ent.vehicle
            vrows.append([
                now, v.trip.trip_id, v.trip.start_date or "", v.trip.route_id,
                v.vehicle.id or "",
                round(v.position.latitude, 6) if v.HasField("position") else "",
                round(v.position.longitude, 6) if v.HasField("position") else "",
                v.stop_id or "",
                v.current_stop_sequence if v.HasField("current_stop_sequence") else "",
                v.current_status, v.timestamp or "",
                # Crowding level, GTFS-realtime OccupancyStatus: 0 empty,
                # 1 many seats, 2 few seats, 3 standing room, ... Blank if absent.
                v.occupancy_status if v.HasField("occupancy_status") else "",
                # Meters per second, and compass degrees the vehicle faces.
                round(v.position.speed, 2) if v.position.HasField("speed") else "",
                round(v.position.bearing) if v.position.HasField("bearing") else "",
            ])
        vout = out_dir / (utc.strftime("%H%M%S") + "Z-vp.csv.gz")
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["poll_ts", "trip_id", "start_date", "route_id", "vehicle_id",
                    "lat", "lon", "stop_id", "current_stop_sequence",
                    "current_status", "vehicle_ts", "occupancy_status",
                    "speed", "bearing"])
        w.writerows(vrows)
        with gzip.open(vout, "wt", newline="") as f:
            f.write(buf.getvalue())
        print(f"{vout}: {len(vrows)} vehicle positions")
    except Exception as e:  # predictions are the primary record; never fail on VP
        print(f"vehicle positions skipped: {e}", file=sys.stderr)

    # Service alerts (moved or closed stops, delays), every 15 minutes: they
    # change slowly, and 511 limits requests per hour. Saved as JSON so nothing
    # that reads the CSV snapshots picks them up.
    if utc.minute % 15 >= 5:
        return
    try:
        r = requests.get(
            f"https://api.511.org/transit/servicealerts?api_key={token}&agency=SF",
            timeout=60,
        )
        r.raise_for_status()
        feed = gtfs_realtime_pb2.FeedMessage()
        feed.ParseFromString(r.content)
        alerts = MessageToDict(feed, preserving_proto_field_name=True)
        aout = out_dir / (utc.strftime("%H%M%S") + "Z-alerts.json.gz")
        with gzip.open(aout, "wt") as f:
            json.dump({"poll_ts": now, **alerts}, f, separators=(",", ":"))
        print(f"{aout}: {len(feed.entity)} service alerts")
    except Exception as e:  # same rule as vehicle positions
        print(f"service alerts skipped: {type(e).__name__}", file=sys.stderr)


if __name__ == "__main__":
    main()
