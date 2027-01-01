"""One-off: every field 511 sends for Muni, how often, and how varied. Values shown only for low-variety fields."""
import os, collections, requests
from google.transit import gtfs_realtime_pb2 as G
K = os.environ["TRANSIT_511_TOKEN"].strip()
def walk(m, p, c, v):
    for f, x in m.ListFields():
        q = p + "." + f.name
        for y in (x if f.is_repeated else [x]) if hasattr(f, "is_repeated") else (x if f.label == 3 else [x]):
            if f.type == f.TYPE_MESSAGE: c[q] += 1; walk(y, q, c, v)
            else: c[q] += 1; v[q][str(y)[:60]] += 1
for path in ("vehiclepositions", "tripupdates", "servicealerts"):
    try: r = requests.get("https://api.511.org/transit/" + path, params={"api_key": K, "agency": "SF"}, timeout=60)
    except requests.RequestException as e: print(path, type(e).__name__); continue
    print("\n==", path, r.status_code, len(r.content))
    if not r.ok: continue
    f = G.FeedMessage(); f.ParseFromString(r.content); c, v = collections.Counter(), collections.defaultdict(collections.Counter); walk(f, "", c, v)
    print("entities", len(f.entity), "feed age s", int(__import__("time").time()) - f.header.timestamp)
    for k, n in sorted(c.items()): print(k, n, f"{len(v[k])} distinct" if k in v else "", dict(v[k].most_common(6)) if k in v and len(v[k]) <= 12 else list(v[k])[:2] if k in v else "")
    if path == "servicealerts":
        for e in list(f.entity)[:8]: print("ALERT", [t.text[:110] for t in e.alert.header_text.translation][:1], [i.route_id for i in e.alert.informed_entity][:6])
