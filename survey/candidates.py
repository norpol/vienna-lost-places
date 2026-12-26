"""Join screened changes to civic layers and prepare equal-scale review panels."""

import json
from collections import defaultdict

import cv2 as cv
import geopandas as gpd
import numpy as np
from scipy.spatial import cKDTree

from .context import INVENTORY
from .inventory import DATES, enrich
from .review import join
from .sources import VECTOR, YEARS, save
from .temporal import ROOT


def annotate(rows):
    frame = join(
        gpd.GeoDataFrame(
            rows,
            geometry=gpd.points_from_xy(
                [r["lon"] for r in rows], [r["lat"] for r in rows]
            ),
            crs=4326,
        )
    )
    frame = enrich(frame)
    wiki = gpd.read_file(VECTOR / "KULTURWIKIOGD.json").to_crs(31256)
    tree = cKDTree(np.stack([wiki.geometry.x, wiki.geometry.y], axis=1))
    for k, row in frame.iterrows():
        item = rows[k]
        item["district"] = int(row.district)
        item["hits"] = {name: row[name] for name in INVENTORY if row[name]}
        item["use"] = {str(y): row[str(y)] for y in DATES}
        item["near"] = []
        ds, ix = tree.query([row.east, row.north], k=7)
        for dist, j in zip(ds, ix):
            if dist > 550:
                break
            record = wiki.iloc[j]
            item["near"].append(
                dict(
                    name=record.SEITENNAME, m=int(round(dist)), page=int(record.PAGEID)
                )
            )
    return rows


def extract(rows, span=200):
    by = defaultdict(list)
    for r in rows:
        by[r["sheet"]].append(r)
    for s, group in by.items():
        dest = ROOT / s / "patches"
        dest.mkdir(exist_ok=True)
        for y in [*YEARS, "dgm"]:
            path = (
                ROOT / s / f"{y}.jpg"
                if y != "dgm"
                else ROOT.parent / "runs" / f"{s}_shade.jpg"
            )
            im = cv.imread(str(path), 0)
            if y == "dgm":
                im = cv.resize(im, (2500, 2500))
            im = cv.copyMakeBorder(
                im, span, span, span, span, cv.BORDER_CONSTANT, value=0
            )
            for r in group:
                x, t = r["x"] + span, r["y"] + span
                d = span // 2
                buf = im[t - d : t + d, x - d : x + d]
                f = dest / f"{r['x']}-{r['y']}-{y}.jpg"
                if not cv.imwrite(str(f), buf, [cv.IMWRITE_JPEG_QUALITY, 87]):
                    raise OSError(f)


def patch(r, y):
    return ROOT / r["sheet"] / "patches" / f"{r['x']}-{r['y']}-{y}.jpg"


def main():
    rows = json.loads((ROOT / "ranked.json").read_bytes())
    # Keep a diversity of intervals, including brief and single-survey responses.
    selected = [r for r in rows if r["rank"] >= 0.43]
    print("selected", len(selected), flush=True)
    records = annotate(selected)
    save(ROOT / "pool.json", records)
    extract(records)


if __name__ == "__main__":
    main()
