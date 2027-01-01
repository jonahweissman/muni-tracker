"""One-off: does 511's feed for Muni carry crowding? Prints counts only."""
import os, json, collections, requests
from google.transit import gtfs_realtime_pb2 as G
K = os.environ["TRANSIT_511_TOKEN"].strip()
def get(path, **p):
    try: r = requests.get("https://api.511.org/transit/" + path, params={"api_key": K, **p}, timeout=60)
    except requests.RequestException as e: print(path, "failed:", type(e).__name__); return None
    print("\n==", path, "HTTP", r.status_code, len(r.content), "bytes"); return r.content if r.ok else None
def unknown(m):
    try:
        from google.protobuf.unknown_fields import UnknownFieldSet; return [f.field_number for f in UnknownFieldSet(m)]
    except Exception as e: return [type(e).__name__]
def feed(b): f = G.FeedMessage(); f.ParseFromString(b); return f
b = get("vehiclepositions", agency="SF")
if b:
    c, st, u, pct, trip = collections.Counter(), collections.Counter(), collections.Counter(), [], 0; f = feed(b); n = 0
    for e in f.entity:
        if not e.HasField("vehicle"): continue
        v = e.vehicle; n += 1; trip += v.HasField("trip"); c.update(x.name for x, _ in v.ListFields()); u.update(unknown(v)); u.update(unknown(e))
        if v.HasField("occupancy_status"): st[(G.VehiclePosition.OccupancyStatus.Name(v.occupancy_status), "on a trip" if v.HasField("trip") else "no trip")] += 1
        if v.HasField("occupancy_percentage"): pct.append(v.occupancy_percentage)
    print("vehicles", n, "on a trip", trip); print("fields", dict(c)); print("occupancy_status", dict(st)); print("occupancy_percentage", len(pct), sorted(pct)[:3], sorted(pct)[-3:]); print("unknown fields", dict(u))
b = get("tripupdates", agency="SF")
if b:
    c, s, u = collections.Counter(), collections.Counter(), collections.Counter()
    for e in feed(b).entity:
        if e.HasField("trip_update"): c.update(x.name for x, _ in e.trip_update.ListFields()); u.update(unknown(e.trip_update)); [s.update(x.name for x, _ in t.ListFields()) for t in e.trip_update.stop_time_update]
    print("trip fields", dict(c)); print("stop fields", dict(s)); print("unknown fields", dict(u))
b = get("VehicleMonitoring", agency="SF", format="json")
if b:
    d = json.loads(b.decode("utf-8-sig")); c, o = collections.Counter(), collections.Counter()
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if not isinstance(v, (dict, list)) and v not in (None, ""): c[k] += 1
                if "occup" in k.lower() or "crowd" in k.lower() or "load" in k.lower(): o[(k, str(v)[:40])] += 1
                walk(v)
        elif isinstance(x, list): [walk(v) for v in x]
    walk(d); print("filled fields", dict(c)); print("crowding-like", dict(o))
