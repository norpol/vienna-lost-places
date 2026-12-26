"""Low zoom reference mosaics for interpreting full-resolution lead windows."""

from math import floor

import cv2
import rasterio
from rasterio.transform import from_origin
from shapely import box

from .sources import WORK, ThreadPoolExecutor, boundaries, download, save

C = 20037508.342789244
BASE = "https://mapsneu.wien.gv.at/wmts/"
ZOOM = 15
SPAN = 2 * C / 2**ZOOM
OUT = WORK / "overview"
OUT.mkdir(exist_ok=True)


def get_tile(task):
    year, x, y = task
    layer = "lb1938/grau" if year == 1938 else "lb/farbe"
    url = f"{BASE}{layer}/google3857/{ZOOM}/{y}/{x}.jpeg"
    path = OUT / f"{year}_{ZOOM}_{y}_{x}.jpg"
    try:
        image = cv2.imread(str(download(url, path, 4)))
        if image is None or image.shape[:2] != (256, 256):
            raise ValueError("bad tile")
        return task, image
    except Exception as e:
        print(task, str(e), flush=True)
        return task, None


def mosaic():
    city = boundaries().to_crs(3857).union_all()
    west, south, east, north = city.bounds
    x0, x1 = floor((west + C) / SPAN), floor((east + C) / SPAN)
    y0, y1 = floor((C - north) / SPAN), floor((C - south) / SPAN)
    tasks = []
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            left = x * SPAN - C
            top = C - y * SPAN
            if city.intersects(box(left, top - SPAN, left + SPAN, top)):
                tasks.extend([(1938, x, y), (2025, x, y)])
    print(len(tasks), flush=True)
    target = from_origin(x0 * SPAN - C, C - y0 * SPAN, SPAN / 256, SPAN / 256)
    layers = {
        y: rasterio.open(
            OUT / f"{y}.tif",
            "w",
            driver="GTiff",
            width=256 * (x1 - x0 + 1),
            height=256 * (y1 - y0 + 1),
            count=3,
            dtype="uint8",
            crs=3857,
            transform=target,
            tiled=True,
            compress="deflate",
        )
        for y in [1938, 2025]
    }
    missing = []
    with ThreadPoolExecutor(4) as pool:
        for i, ((year, x, y), im) in enumerate(pool.map(get_tile, tasks)):
            if im is None:
                missing.append((year, x, y))
            else:
                layers[year].write(
                    im[:, :, ::-1].transpose(2, 0, 1),
                    window=rasterio.windows.Window(
                        (x - x0) * 256, (y - y0) * 256, 256, 256
                    ),
                )
            if i % 100 == 0:
                print(i, len(missing), flush=True)
    for layer in layers.values():
        layer.close()
    save(OUT / "report.json", dict(tasks=len(tasks), missing=missing))


if __name__ == "__main__":
    mosaic()
