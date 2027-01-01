# /// script
# requires-python = ">=3.11"
# ///
"""Render docs/index.html, a self-contained SLA dashboard, from the counts in
docs/data/grades-*.csv and positions-*.csv. Usage: uv run build_dashboard.py"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
DOCS = HERE / "docs"
COUNTS = ["predictions", "matched", "accurate", "early", "late", "overestimated"]


def main() -> None:
    days, cells = {}, defaultdict(lambda: [0] * len(COUNTS))
    files = sorted((DOCS / "data").glob("grades-*.csv"))
    if not files:
        sys.exit("no docs/data/grades-*.csv yet; run grade_predictions.py first")
    for path in files:
        with path.open(newline="") as f:
            for r in csv.DictReader(f):
                vals = [int(r[c]) for c in COUNTS]
                d = days.setdefault(r["day"], [int(r["snapshots"])] + [0] * len(COUNTS))
                cell = cells[r["day"][:7], r["route"], r["horizon"]]
                for i, v in enumerate(vals):
                    d[i + 1] += v
                    cell[i] += v
    # Tenth of the trip, by route and (for all routes together) by horizon.
    by_route, by_horizon = defaultdict(lambda: [0] * 4), defaultdict(lambda: [0] * 4)
    for path in sorted((DOCS / "data").glob("positions-*.csv")):
        month = path.stem.removeprefix("positions-")
        with path.open(newline="") as f:
            for r in csv.DictReader(f):
                tenth = int(r["tenth"])
                for cell in (by_route[month, r["route"], tenth],
                             by_horizon[month, r["horizon"], tenth]):
                    for i, c in enumerate(["matched", "accurate", "early", "late"]):
                        cell[i] += int(r[c])
    maps = DOCS / "data" / "routes.json"
    # One-off study of why predictions miss (research/story.py on the analysis branch).
    story = DOCS / "data" / "story.json"
    data = {
        "land": json.loads((HERE / "coastline.json").read_text()),
        "maps": json.loads(maps.read_text()) if maps.exists() else {},
        "story": json.loads(story.read_text()) if story.exists() else None,
        "posRoute": [[*k, *v] for k, v in sorted(by_route.items())],
        "posHorizon": [[*k, *v] for k, v in sorted(by_horizon.items())],
        "days": [[k, *v] for k, v in sorted(days.items())],
        "cells": [[*k, *v] for k, v in sorted(cells.items())],
    }
    blob = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    html = (HERE / "dashboard_template.html").read_text().replace("__DATA__", blob)
    (DOCS / "index.html").write_text(html)
    print(f"docs/index.html: {len(files)} month(s), {len(days)} days, {len(html) // 1024} KB")


if __name__ == "__main__":
    main()
