# /// script
# requires-python = ">=3.11"
# ///
"""Write docs/data/routes.json: each Muni route's name and a small outline of its
path, for the dashboard's hover maps. Source: SFMTA's public GTFS (no token).
Usage: uv run build_route_maps.py

Uses the most common shape in each direction, simplified to about 25 m. Routes
missing from the current GTFS keep their previous outline, since the dashboard
still shows old months.
"""
import csv
import io
import json
import math
import urllib.request
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

URL = "https://muni-gtfs.apps.sfmta.com/data/muni_gtfs-current.zip"
OUT = Path(__file__).parent / "docs" / "data" / "routes.json"
# Fixed frame, so outlines from different GTFS versions line up. 1 unit = 20 m.
LAT0, LON0, UNIT_M = 37.835, -122.54, 20
TOLERANCE = 1.25


def project(lat: float, lon: float) -> tuple[float, float]:
    x = (lon - LON0) * 111_320 * math.cos(math.radians(37.76)) / UNIT_M
    return x, (LAT0 - lat) * 110_990 / UNIT_M


def simplify(pts: list) -> list:
    """Douglas-Peucker."""
    keep, stack = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        worst, at = 0.0, None
        for i in range(a + 1, b):
            px, py = pts[i]
            t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / length2)) if length2 else 0
            d = math.hypot(px - ax - t * dx, py - ay - t * dy)
            if d > worst:
                worst, at = d, i
        if worst > TOLERANCE:
            keep.add(at)
            stack += [(a, at), (at, b)]
    return [pts[i] for i in sorted(keep)]


def main() -> None:
    with urllib.request.urlopen(URL, timeout=60) as r:
        z = zipfile.ZipFile(io.BytesIO(r.read()))

    def rows(name):
        return csv.DictReader(io.TextIOWrapper(z.open(name), "utf-8-sig"))

    used = defaultdict(Counter)
    for t in rows("trips.txt"):
        if t["shape_id"]:
            used[t["route_id"], t["direction_id"]][t["shape_id"]] += 1
    wanted = {c.most_common(1)[0][0] for c in used.values()}
    shapes = defaultdict(list)
    for p in rows("shapes.txt"):
        if p["shape_id"] in wanted:
            shapes[p["shape_id"]].append((int(p["shape_pt_sequence"]),
                                          float(p["shape_pt_lat"]), float(p["shape_pt_lon"])))
    out = json.loads(OUT.read_text()) if OUT.exists() else {}
    for r in rows("routes.txt"):
        rid, path = r["route_id"].strip(), ""
        for (route, _), c in sorted(used.items()):
            if route == r["route_id"]:
                pts = [project(lat, lon) for _, lat, lon in sorted(shapes[c.most_common(1)[0][0]])]
                if len(pts) > 1:
                    path += "M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in simplify(pts))
        if path:
            out[rid] = {"name": r["route_long_name"].strip(), "path": path}
    if not out:
        raise SystemExit("no route shapes found in GTFS")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(",", ":"), sort_keys=True))
    print(f"{OUT}: {len(out)} routes, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
