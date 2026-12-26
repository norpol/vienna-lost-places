"""City of Vienna MA 41 downloads. Cache immutable receipts independently of raw files."""

import datetime as dt
import hashlib
import json
import sys
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import geopandas as gpd
from shapely import Point

WORK = Path("work")
RAW = WORK / "raw"
RECEIPTS = WORK / "receipts"
VECTOR = WORK / "vector"
for directory in [RAW, RECEIPTS, VECTOR]:
    directory.mkdir(exist_ok=True, parents=True)
HIST = [1938, 1956, 1961, 1971, 1976, 1981, 1986, 1992]
YEARS = [*HIST, 2024, 2025]
LAYERS = [1938, 2025, "dgm", 1956, 1976, 1992, 2024, 1961, 1971, 1981, 1986, "dom"]
ROOT = "https://www.wien.gv.at/ma41datenviewer/downloads/geodaten/"
GEO = "https://data.wien.gv.at/daten/geo?service=WFS&request=GetFeature&version=1.1.0&typeName=ogdwien:"


def save(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(path)


def download(url, path, retries=5):
    if path.exists():
        return path
    tmp = path.with_suffix(".part")
    for n in range(retries):
        try:
            digest = hashlib.sha256()
            with urllib.request.urlopen(url, timeout=75) as r, tmp.open("wb") as fp:
                while block := r.read(1024**2):
                    fp.write(block)
                    digest.update(block)
                if (
                    r.headers.get("Content-Length")
                    and int(r.headers["Content-Length"]) != fp.tell()
                ):
                    raise ValueError("incomplete response")
            if path.suffix == ".zip":
                with zipfile.ZipFile(tmp) as z:
                    if not any(
                        s.lower().endswith((".jpg", ".tif")) for s in z.namelist()
                    ):
                        raise ValueError("no raster")
            if path.suffix == ".json":
                assert "features" in json.loads(tmp.read_bytes())
            save(
                RECEIPTS / (path.name + ".json"),
                dict(
                    url=url,
                    bytes=tmp.stat().st_size,
                    sha256=digest.hexdigest(),
                    retrieved=dt.datetime.now(dt.timezone.utc).isoformat(),
                ),
            )
            tmp.replace(path)
            return path
        except Exception:
            if n == retries - 1:
                raise
            time.sleep(min(2**n, 20))


def vector(name, extra="", tag=""):
    url = GEO + name + "&srsName=EPSG:4326&outputFormat=json" + extra
    return download(url, VECTOR / (name + tag + ".json"))


def boundaries():
    return gpd.read_file(vector("BEZIRKSGRENZEOGD")).to_crs(31256)


def sheets():
    frame = gpd.read_file(vector("MZKBLATT5000OGD")).to_crs(31256)
    frame.index = frame.BNR5000.str.replace("/", "_")
    city = boundaries().union_all()
    frame = frame.loc[frame.intersection(city).area > 0].copy()
    priorities = [
        (16.416, 48.212),
        (16.410, 48.237),
        (16.384, 48.160),
        (16.39, 48.228),
        (16.501, 48.221),
        (16.321, 48.181),
        (16.381, 48.194),
    ]
    rank = [
        next(iter(frame.index[frame.geometry.contains(p)]), "")
        for p in gpd.GeoSeries([Point(*p) for p in priorities], crs=4326).to_crs(31256)
    ]
    return frame.loc[list(dict.fromkeys(i for i in rank + list(frame.index) if i))]


def raster(sheet, year):
    if year in ("dom", "dgm"):
        return f"{year}_tif/{sheet}_{year}_tif.zip"
    if year in HIST:
        return f"lb_img/{sheet}_lb{year}.zip"
    return f"op_img/{sheet}_op_{year}.zip"


def raw(sheet, year):
    return RAW / Path(raster(sheet, year)).name


def fetch(pair):
    sheet, year = pair
    try:
        path = download(ROOT + raster(sheet, year), raw(sheet, year), 3)
        print(sheet, year, path.stat().st_size, flush=True)
        return path
    except Exception as e:
        print(sheet, year, str(e), flush=True)
        return None


if __name__ == "__main__":
    grid = sheets()
    print(len(grid), grid.index.tolist(), flush=True)
    with ThreadPoolExecutor(4) as pool:
        list(
            pool.map(
                fetch, [(s, y) for s in grid.index[: int(sys.argv[1])] for y in LAYERS]
            )
        )
