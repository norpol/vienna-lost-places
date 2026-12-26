"""Produce north-up locator crops from survey sheets without changing the source tones."""

import json
from collections import defaultdict
from pathlib import Path

import cv2 as cv
import numpy as np

from .analysis import read, relief
from .context import TO_LOCAL
from .sources import WORK, YEARS, raw


def crops(records, folder, pixels=512, years=YEARS):
    _render([r for r in records if r.get("public")], folder, pixels, years)


def private_crops(records):
    _render(records, WORK / "note-images", 384, YEARS)


def _render(records, folder, pixels, years):
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)
    by_sheet = defaultdict(list)
    for r in records:
        by_sheet[r["sheet"]].append(r)
    for s, items in by_sheet.items():
        for year in [*years, "dgm"]:
            if not raw(s, year).exists():
                continue
            if all((folder / f"{r['id']}-{year}.jpg").exists() for r in items):
                continue
            im, tf = read(s, year)
            if year == "dgm":
                im = relief(im)[2]
            for r in items:
                x, y = TO_LOCAL.transform(r["lon"], r["lat"])
                a, b = (~tf) * (x, y)
                radius = r["span"] / tf.a / 2
                if a < 0 or b < 0 or a > im.shape[1] or b > im.shape[0]:
                    raise ValueError(r)
                # Clip the source read, retaining original map centre with dark padding.
                x0, y0, x1, y1 = [
                    round(n) for n in (a - radius, b - radius, a + radius, b + radius)
                ]
                tile = im[max(0, y0) : y1, max(0, x0) : x1]
                tile = cv.copyMakeBorder(
                    tile,
                    max(0, -y0),
                    max(0, y1 - im.shape[0]),
                    max(0, -x0),
                    max(0, x1 - im.shape[1]),
                    cv.BORDER_CONSTANT,
                    value=(27, 35, 38),
                )
                resized = cv.resize(
                    tile,
                    (pixels, pixels),
                    interpolation=cv.INTER_AREA
                    if radius * 2 > pixels
                    else cv.INTER_LINEAR,
                )
                cv.imwrite(
                    str(folder / f"{r['id']}-{year}.jpg"),
                    resized,
                    [cv.IMWRITE_JPEG_QUALITY, 90],
                )
            del im


def montage(name, folder=WORK / "checks", size=280):
    tiles = []
    for year in [*YEARS, "dgm"]:
        f = folder / f"{name}-{year}.jpg"
        if f.exists():
            im = cv.resize(cv.imread(str(f)), (size, size))
            cv.putText(
                im, str(year), (7, 23), cv.FONT_HERSHEY_DUPLEX, 0.63, (0, 170, 255), 2
            )
            tiles.append(im)
    if not tiles:
        return
    while len(tiles) % 4:
        tiles.append(tiles[-1] * 0)
    cv.imwrite(
        str(WORK / (name + ".jpg")),
        np.vstack([np.hstack(tiles[i : i + 4]) for i in range(0, len(tiles), 4)]),
    )


if __name__ == "__main__":
    crops(json.loads(Path("data/places.json").read_text()), "web/public/evidence")
