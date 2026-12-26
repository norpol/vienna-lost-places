"""Public contextual layers, fetched separately from aerials."""

import json
import urllib.request
from urllib.parse import urljoin

import cv2
import geopandas as gpd
import numpy as np
from affine import Affine
from bs4 import BeautifulSoup
from pyproj import Transformer
from rasterio.features import rasterize

from .sources import RAW, VECTOR, ThreadPoolExecutor, download, sheets, vector

cv2.setNumThreads(1)
WMS = "https://data.wien.gv.at/daten/wms?request=GetMap&version=1.1.1"
BDA = "https://www.bda.gv.at/service/unterschutzstellung/denkmalverzeichnis/denkmalliste-gemaess-3-dmsg.html"
INVENTORY = [
    "FUNDPUNKTEOGD",
    "BEFUNDARCHAEOOGD",
    "ARCHAEOSTRASSENOGD",
    "HISTGARTENOGD",
    "HISTWASSERLTGOGD",
    "HISTGEWAESSEROGD",
    "ARCHAEODATIERUNGOGD",
    "KULTURWIKIOGD",
]
TO_GPS = Transformer.from_crs(31256, 4326, always_xy=True)
TO_LOCAL = Transformer.from_crs(4326, 31256, always_xy=True)


def registry(name):
    if name == "bda":
        page = BeautifulSoup(
            urllib.request.urlopen(BDA, timeout=30).read(), "html.parser"
        )
        link = next(
            a
            for a in page.find_all("a", href=True)
            if a.get_text(strip=True).startswith("Wien ")
            and ".csv" in a["href"].lower()
        )
        return download(urljoin(BDA, link["href"]), VECTOR / "bda.csv")
    path = vector(name)
    d = json.loads(path.read_bytes())
    if int(d.get("totalFeatures", -1)) != len(d["features"]):
        raise ValueError("incomplete " + name)
    return path


def limits(row):
    return [int(round(v)) for v in row.geometry.bounds]


def green(s, b):
    url = (
        WMS
        + "&width=2500&height=2500&layers=GRM2023OGD&styles=&format=image/png&bbox="
        + ",".join(map(str, b))
        + "&srs=EPSG:31256"
    )
    path = download(url, RAW / (s + "_green.png"))
    a = cv2.imread(str(path))
    if a is None or a.shape != (2500, 2500, 3):
        raise ValueError("invalid land cover")
    return a


def buildings(s, b):
    path = RAW / (s + "_built.png")
    if not path.exists():
        mask = np.zeros((2500, 2500), np.uint8)

        def read_box(ext, tag):
            f = vector(
                "FMZKGEBOGD",
                "&bbox=" + ",".join(map(str, ext)) + ",EPSG:31256",
                "-" + s + tag,
            )
            obj = json.loads(f.read_bytes())
            if len(obj["features"]) != int(obj.get("totalFeatures", -1)):
                raise ValueError("incomplete buildings")
            if obj["features"]:
                geo = gpd.read_file(f).to_crs(31256)
                rasterize(
                    geo.geometry,
                    out=mask,
                    transform=Affine(1, 0, b[0], 0, -1, b[-1]),
                    dtype="uint8",
                )

        try:
            read_box(b, "")
        except (OSError, ValueError):
            for i in [0, 1250]:
                for j in [0, 1250]:
                    x, y = b[0] + i, b[1] + j
                    read_box([x, y, x + 1250, y + 1250], f"-{i}-{j}")
        cv2.imwrite(str(path), mask)
    return cv2.imread(str(path), 0)


def prepare(pair):
    s, row = pair
    b = limits(row)
    for func in [green, buildings]:
        try:
            func(s, b)
            print(s, func.__name__, flush=True)
        except Exception as e:
            print("ERROR", s, func.__name__, str(e), flush=True)


if __name__ == "__main__":
    for name in ["bda", *INVENTORY]:
        try:
            print(registry(name), flush=True)
        except Exception as e:
            print(name, str(e), flush=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(prepare, sheets().iterrows()))
