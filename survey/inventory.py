"""Independent citywide land-use inventories, used for both screening and review."""

import json

import geopandas as gpd

from .sources import VECTOR, ThreadPoolExecutor, vector

DATES = [1981, 1985, 1991, 1997, 2003, 200708, 2012, 2024]


def fetch(y):
    name = f"REALNUT{y}OGD"
    try:
        f = vector(name)
    except (OSError, ValueError):
        f = vector(name, "&maxFeatures=50000")
    d = json.loads(f.read_bytes())
    if not d["features"] or len(d["features"]) != int(d["totalFeatures"]):
        raise ValueError(f"Incomplete {name}")
    print(y, len(d["features"]), flush=True)


def polygons(year):
    data = gpd.read_file(VECTOR / f"REALNUT{year}OGD.json").to_crs(31256)
    data["code"] = (
        data.get("NUTCD", data.get("CODE", data.get("NUTZUNG_CODE")))
        .astype(str)
        .str.strip()
    )
    data["label"] = data.get("LEV3", data.get("NUTZUNG_LEVEL3", ""))
    return data


def enrich(frame, dates=DATES):
    geometry = frame.to_crs(31256).geometry
    for y in dates:
        land = polygons(y)
        pts, ids = land.sindex.query(geometry, predicate="intersects")
        buckets = [[] for _ in range(len(geometry))]
        for i, j in zip(pts, ids):
            buckets[i].append(
                {
                    "id": int(land.OBJECTID.iat[j]),
                    "code": str(land.code.iat[j]),
                    "label": str(land.label.iat[j] or ""),
                }
            )
        frame[str(y)] = buckets
    return frame


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(fetch, DATES))
