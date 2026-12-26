"""Build the public files only from an explicitly curated, non-sensitive catalogue."""

import json
import re
from pathlib import Path
from urllib.parse import quote, quote_plus

import cv2 as cv
import geopandas as gpd
import rasterio
from PIL import Image
from rasterio.warp import transform_bounds

from .analysis import OUTPUT
from .archive import WIKI
from .context import INVENTORY
from .history import render_plans, source
from .landuse import fileinfo, timeline
from .library import LIB
from .review import join
from .sources import RECEIPTS, WORK, YEARS, boundaries, save, sheets

PUBLIC = Path("web/public")
CATALOG = Path("data/places.json")
STATES = {"documented", "partial", "inconclusive", "unmatched", "rejected"}


def check(r):
    if r.get("public") is not True or r.get("sensitive", False):
        raise ValueError("restricted record")
    if not re.fullmatch("[a-z0-9-]+", r["id"]) or r["status"] not in STATES:
        raise ValueError("invalid identifier or status")
    if not r["articles"] or not r["query"]:
        raise ValueError("sources missing")
    for key in ("title", "observation", "context"):
        if not all(r[key].get(lang, "").strip() for lang in ("de", "en")):
            raise ValueError("translation missing")
    if not (16.15 < r["lon"] < 16.6 and 48.10 < r["lat"] < 48.35):
        raise ValueError("outside region")
    if r["first"] > r["last"] or (r["after"] and r["after"] <= r["last"]):
        raise ValueError("sequence invalid")
    return r


def catalogue():
    cases = [check(r) for r in json.loads(CATALOG.read_bytes())]
    expected = set()
    maps = set()
    for r in cases:
        for y in [*YEARS, "dgm"]:
            f = PUBLIC / "evidence" / f"{r['id']}-{y}.jpg"
            expected.add(f)
            with Image.open(f) as im:
                if im.size != (512, 512) or im.getexif():
                    raise ValueError(str(f))
        r["sources"] = [
            dict(label=k.replace("_", " "), url=WIKI + quote(k, safe="()_"))
            for k in r["articles"]
        ]
        r["sources"].append(
            dict(
                label="Wienbibliothek · " + r["query"], url=LIB + quote_plus(r["query"])
            )
        )
        r["landuse"] = timeline(r)
        r["plans"] = render_plans(r, PUBLIC / "plans")
        for year in r["plans"]:
            maps.add(PUBLIC / "plans" / f"{r['id']}-{year}.jpg")
            label = (
                "Kriegsschäden um 1946" if year == 1946 else f"Generalstadtplan {year}"
            )
            r["sources"].append(dict(label=label, url=source(r, year)))
        if r["reading"]:
            name, path = r["reading"]
            r["sources"].append(
                dict(label=name, url="https://www.digital.wienbibliothek.at" + path)
            )
    if (
        set((PUBLIC / "plans").iterdir()) != maps
        or len(expected) != len(cases) * 11
        or set((PUBLIC / "evidence").iterdir()) != expected
    ):
        raise ValueError("unexpected image or duplicate id")
    frame = join(
        gpd.GeoDataFrame(
            cases,
            geometry=gpd.points_from_xy(
                [p["lon"] for p in cases], [p["lat"] for p in cases]
            ),
            crs=4326,
        )
    )
    rows = []
    for (_, row), p in zip(frame.iterrows(), cases):
        if row.district != p["district"]:
            raise ValueError(p["id"] + " wrong district")
        p["hits"] = {key: row[key] for key in INVENTORY if row[key]}
        props = {
            k: p[k]
            for k in (
                "id",
                "sheet",
                "lat",
                "lon",
                "span",
                "district",
                "status",
                "kind",
                "confidence",
                "first",
                "last",
                "after",
                "query",
                "source",
            )
        }
        for l in ["en", "de"]:
            for key in ["title", "observation", "context"]:
                props[key + "_" + l] = p[key][l]
        props["citations"] = " | ".join(k["url"] for k in p["sources"])
        props["landuse"] = json.dumps(p["landuse"], ensure_ascii=False)
        props["nearby_60m"] = json.dumps(p["hits"])
        rows.append(props)
    df = gpd.GeoDataFrame(rows, geometry=frame.geometry, crs=4326)
    df.drop(columns="geometry").to_csv(PUBLIC / "places.csv", index=False)
    df.to_file(PUBLIC / "places.geojson", driver="GeoJSON")
    df.to_file(PUBLIC / "places.gpkg", layer="places", driver="GPKG")
    save(PUBLIC / "catalogue.json", cases)


def public_receipt(name):
    """Allow only the citywide grids and inventories, excluding local research lookups."""
    return bool(
        re.fullmatch(
            r"[0-9]+_[1-4]_(?:lb[0-9]{4}|op_[0-9]{4}|d[go]m_tif)\.zip\.json", name
        )
        or re.fullmatch(r"[0-9]+_[1-4]_green\.png\.json", name)
        or re.fullmatch(r"(?:1938|2025)_15_[0-9]+_[0-9]+\.jpg\.json", name)
        or re.fullmatch(r"FMZKGEBOGD-[0-9]+_[1-4](?:-[0-9]+-[0-9]+)?\.json\.json", name)
        or name
        in {
            f"{layer}.json.json"
            for layer in [*INVENTORY, "BEZIRKSGRENZEOGD", "MZKBLATT5000OGD"]
        }
        or name == "bda.csv.json"
    )


def coverage():
    city = boundaries().union_all()
    index = []
    for s, row in sheets().iterrows():
        file = OUTPUT / f"{s}.json"
        d = json.loads(file.read_bytes()) if file.exists() else {}
        years = d.get("years", [])
        tests = [v for k, v in d.get("registration", {}).items() if int(k) < 2014]
        passed = sum(t["accepted"] for t in tests)
        detail = len(years) == 10 and all(
            d.get(k) for k in ["terrain", "dom", "buildings"]
        )
        state = "pending" if not years else ("complete" if detail else "partial")
        index.append(
            dict(
                sheet=s,
                state=state,
                years=", ".join(map(str, years)),
                buildings=bool(d.get("buildings")),
                terrain=bool(d.get("terrain")),
                dom=bool(d.get("dom")),
                accepted=passed,
                checks=len(tests),
                reference=d.get("reference"),
                geometry=row.geometry.intersection(city).simplify(4),
            )
        )
    grid = gpd.GeoDataFrame(index, crs=31256)
    grid.to_crs(4326).to_file(PUBLIC / "coverage.geojson", driver="GeoJSON")
    save(
        PUBLIC / "alignment.json",
        {
            f.stem: json.loads(f.read_bytes())["registration"]
            for f in sorted(OUTPUT.glob("*.json"))
        },
    )
    # No image observations, private search strings or individual coordinates in this manifest.
    receipt = []
    for f in sorted(RECEIPTS.glob("*.json")):
        if public_receipt(f.name):
            receipt.append(json.loads(f.read_bytes()))
    for r in json.loads((PUBLIC / "catalogue.json").read_bytes()):
        for check in r["landuse"]:
            name, _, tag = fileinfo(r, check["year"])
            receipt.append(
                json.loads((RECEIPTS / (name + tag + ".json.json")).read_bytes())
            )
        for year in r["plans"]:
            meta = json.loads(
                (RECEIPTS / f"plan-{r['id']}-{year}.png.json").read_bytes()
            )
            if meta["url"] != source(r, year):
                raise ValueError("Stale plan " + r["id"])
            receipt.append(meta)
    save(PUBLIC / "sources.json", receipt)
    print(len(index), grid.state.value_counts().to_dict(), len(receipt))
    bounds = {}
    for year in (1938, 2025):
        with rasterio.open(WORK / f"overview/{year}.tif") as img:
            bounds[year] = transform_bounds(img.crs, 4326, *img.bounds)
            raster = img.read(
                out_shape=(3, int(img.height / 3), int(img.width / 3)),
                resampling=rasterio.enums.Resampling.average,
            )
            cv.imwrite(
                str(PUBLIC / f"{year}.webp"),
                raster[::-1].transpose(1, 2, 0),
                [cv.IMWRITE_WEBP_QUALITY, 78],
            )
    save(PUBLIC / "bounds.json", bounds)


if __name__ == "__main__":
    catalogue()
    coverage()
