# /// script
# requires-python = ">=3.11"
# dependencies = ["pyshp>=2.3"]
# ///
"""Write coastline.json: the land around San Francisco as one SVG path, for the
dashboard's hover maps. Run once by hand; the result is committed.
Source: US Census Bureau cartographic boundary files (public domain), counties
at 1:500,000, which are clipped to the shoreline.
Usage: uv run build_coastline.py
"""
import json
import urllib.request
from pathlib import Path

import shapefile

from build_route_maps import project, simplify

URL = "https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_us_county_500k.zip"
COUNTIES = {"06075", "06081", "06041", "06001"}  # SF, San Mateo, Marin, Alameda
X0, Y0, X1, Y1 = 100, 0, 805, 755  # a little larger than the map's viewBox


def clip(pts: list) -> list:
    """Sutherland-Hodgman against the frame."""
    for axis, bound, sign in ((0, X0, 1), (0, X1, -1), (1, Y0, 1), (1, Y1, -1)):
        out = []
        for a, b in zip(pts, pts[1:] + pts[:1]):
            ina, inb = sign * (a[axis] - bound) >= 0, sign * (b[axis] - bound) >= 0
            if ina:
                out.append(a)
            if ina != inb:
                t = (bound - a[axis]) / (b[axis] - a[axis])
                out.append(tuple(a[i] + t * (b[i] - a[i]) for i in (0, 1)))
        pts = out
        if not pts:
            break
    return pts


def main() -> None:
    with urllib.request.urlopen(URL, timeout=120) as r:
        raw = r.read()
    tmp = Path(__file__).parent / "data" / "county.zip"
    tmp.parent.mkdir(exist_ok=True)
    tmp.write_bytes(raw)
    path = ""
    with shapefile.Reader(str(tmp)) as sf:
        for sr in sf.iterShapeRecords():
            if sr.record["GEOID"] not in COUNTIES:
                continue
            parts = [*sr.shape.parts, len(sr.shape.points)]
            for a, b in zip(parts, parts[1:]):
                ring = clip([project(lat, lon) for lon, lat in sr.shape.points[a:b]])
                if len(ring) > 2:
                    # split the ring so simplify() has two distinct endpoints
                    half = len(ring) // 2
                    pts = simplify(ring[:half + 1])[:-1] + simplify(ring[half:])
                    path += "M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in pts) + "Z"
    tmp.unlink()
    if not path:
        raise SystemExit("no land found in frame")
    out = Path(__file__).parent / "coastline.json"
    out.write_text(json.dumps(path))
    print(f"{out}: {len(path) / 1024:.1f} KB")


if __name__ == "__main__":
    main()
