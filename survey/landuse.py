"""Look up the municipal land-use polygon covering each study centre."""

import json
from pathlib import Path

import geopandas as gpd
from shapely import Point

from .context import TO_LOCAL
from .sources import VECTOR, ThreadPoolExecutor, vector

PERIODS = [1991, 1997, 2003, 2012, 2024]


def fileinfo(r, year, margin=4):
    e, n = map(round, TO_LOCAL.transform(r["lon"], r["lat"]))
    extra = (
        "&bbox="
        + ",".join(map(str, [e - margin, n - margin, e + margin, n + margin]))
        + ",EPSG:31256"
    )
    return f"REALNUT{year}OGD", extra, "-" + r["id"]


def lookup(r, year):
    name, _, tag = fileinfo(r, year)
    f = VECTOR / (name + tag + ".json")
    if not f.exists():
        return []
    d = json.loads(f.read_bytes())
    if not d["features"]:
        return []
    if len(d["features"]) != int(d["totalFeatures"]):
        raise ValueError("incomplete " + name)
    fc = gpd.GeoDataFrame.from_features(d, crs=4326)
    hits = fc[fc.geometry.intersects(Point(r["lon"], r["lat"]))]
    return [
        dict(
            id=int(p.OBJECTID),
            code=str(p.get("NUTCD", p.get("CODE", p.get("NUTZUNG_CODE", "")))),
            label=str(p.get("LEV3", p.get("NUTZUNG_LEVEL3", p.get("BEZEICHNUNG", "")))),
        )
        for _, p in hits.iterrows()
    ]


def grab(pair):
    r, y = pair
    try:
        try:
            vector(*fileinfo(r, y))
        except OSError:
            vector(*fileinfo(r, y, margin=35))
        print(r["id"], y, lookup(r, y), flush=True)
    except Exception as e:
        print("ERROR", r["id"], y, e, flush=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        list(
            pool.map(
                grab,
                [
                    (r, y)
                    for r in json.loads(Path("data/places.json").read_bytes())
                    if r["source"] != "temporal"
                    for y in r.get("landuse_dates", PERIODS)
                ],
            )
        )


def timeline(r):
    """Retain the original municipal codes, labels and source query for each point."""
    from urllib.parse import parse_qs, urlsplit

    from .context import TO_LOCAL
    from .sources import RECEIPTS

    output = []
    e, n = TO_LOCAL.transform(r["lon"], r["lat"])
    for y in r.get("landuse_dates", PERIODS):
        name, _, tag = fileinfo(r, y)
        meta = json.loads((RECEIPTS / (name + tag + ".json.json")).read_bytes())
        bounds = parse_qs(urlsplit(meta["url"]).query)["bbox"][0].split(",")
        x0, y0, x1, y1 = map(float, bounds[:4])
        if not (x0 < e < x1 and y0 < n < y1):
            raise ValueError("Stale land-use query " + r["id"])
        output.append(dict(year=y, source=meta["url"], features=lookup(r, y)))
    return output
