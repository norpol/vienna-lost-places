"""Produce a local review queue. Never publish raw archaeological or model locations."""

import json

import geopandas as gpd
import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.windows import Window

from .analysis import OUTPUT
from .context import INVENTORY
from .sources import VECTOR, WORK, boundaries, save


def join(frame):
    points = frame.to_crs(31256)
    district = boundaries()
    nearest = district.sindex.nearest(points.geometry, return_all=False)
    frame["district"] = district.iloc[nearest[1]].BEZNR.to_numpy()
    frame.loc[~points.within(district.union_all()), "district"] = 0
    for name in INVENTORY:
        data = gpd.read_file(VECTOR / (name + ".json")).to_crs(31256)
        pairs = data.sindex.query(points.geometry, predicate="dwithin", distance=60)
        ids = [[] for i in frame.index]
        for i, j in pairs.T:
            ids[i].append(str(data.iloc[j]["OBJECTID"]))
        frame[name] = ["|".join(sorted(set(a))) for a in ids]
    return frame


def report():
    cases = [
        p
        for f in sorted(OUTPUT.glob("*.json"))
        for p in json.loads(f.read_bytes())["proposals"]
    ]
    if not cases:
        raise ValueError("Run survey.analysis first")
    # Same Web Mercator matrix for both citywide reference acquisitions.
    to_web = Transformer.from_crs(4326, 3857, always_xy=True)
    with (
        rasterio.open(WORK / "overview/1938.tif") as old,
        rasterio.open(WORK / "overview/2025.tif") as new,
    ):
        if old.transform != new.transform or old.shape != new.shape:
            raise ValueError("mosaics do not align")
        for p in cases:
            r, c = old.index(*to_web.transform(p["lon"], p["lat"]))
            w = Window(c - 12, r - 12, 25, 25)
            first = old.read(1, window=w).astype(float)
            last = new.read(window=w).mean(axis=0)
            ok = (first > 1) & (last > 1)
            p["overview_corr"] = (
                round(float(np.corrcoef(first[ok], last[ok])[0, 1]), 3)
                if ok.sum() > 300 and first[ok].std() > 5 and last[ok].std() > 5
                else None
            )
    frame = join(
        gpd.GeoDataFrame(
            cases,
            geometry=gpd.points_from_xy(
                [p["lon"] for p in cases], [p["lat"] for p in cases]
            ),
            crs=4326,
        )
    )
    frame["review"] = "pending"
    frame["nearby_records"] = frame[INVENTORY].ne("").sum(axis=1)
    frame["priority"] = (
        frame.score
        + frame.years.map(lambda y: min(2, len(y) - 1) * 6)
        + (frame.nearby_records == 0) * 3
        + frame.overview_corr.lt(0.15) * 4
    )
    frame = frame.sort_values("priority", ascending=False)
    frame.to_file(WORK / "review.gpkg", layer="proposals", driver="GPKG")
    frame.drop(columns="geometry").to_csv(WORK / "review.csv", index=False)
    stats = frame.groupby("district").size().to_dict()
    save(WORK / "counts.json", stats)
    print(len(frame), stats)
    (WORK / "RESEARCH.md").write_text(f"""# Local research queue

{len(frame)} unverified, possibly duplicated image patterns. See review.csv or open review.gpkg in QGIS.
Each row lists the historical survey and nearby municipal object IDs within 60 m. Empty ID lists concern only the specified layers.
The 1938 / 2025 correlation uses a 25 × 25 tile-pixel neighbourhood. Low correlation may reflect seasons, shadows or registration.
Use rank only to prioritize visual inspection. Do not infer identity, undocumented status or access rights.
Locations may include private, hazardous or vulnerable places. Keep these files local.
""")


if __name__ == "__main__":
    report()
