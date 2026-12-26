"""Produce a local contact sheet of repeat detections and tree-covered roof candidates."""

import csv
import json
from collections import defaultdict

import cv2 as cv
import numpy as np

from .analysis import OUTPUT, read
from .context import TO_LOCAL
from .sources import WORK, raw

SIZE = 136
DEST = WORK / "screen"


def prioritize(p):
    """Select a visual check queue. These rules do not identify buildings."""
    count = len(p["years"])
    if p["kind"] == "rectangle":
        return (count > 1 and p["trees"] >= 0.5) or (
            p["length"] >= 19 and p["trees"] >= 0.7
        )
    return count >= 4 and p["trees"] >= 0.65


def tile(p, im, tf):
    a, b = map(round, (~tf) * TO_LOCAL.transform(p["lon"], p["lat"]))
    h = round(max(50, p["length"] * 0.9) / tf.a)
    patch = im[max(0, b - h) : b + h, max(0, a - h) : a + h]
    if not patch.size:
        return np.zeros((SIZE, SIZE, 3), np.uint8)
    patch = cv.copyMakeBorder(
        patch,
        max(0, h - b),
        max(0, b + h - im.shape[0]),
        max(0, h - a),
        max(0, a + h - im.shape[1]),
        cv.BORDER_CONSTANT,
        value=0,
    )
    out = cv.resize(patch, (SIZE, SIZE), interpolation=cv.INTER_AREA)
    return cv.cvtColor(out, cv.COLOR_GRAY2BGR) if out.ndim == 2 else out


def screen():
    DEST.mkdir(parents=True, exist_ok=True)
    records = []
    tasks = defaultdict(list)
    for f in sorted(OUTPUT.glob("*.json")):
        d = json.loads(f.read_bytes())
        years = d["years"]
        for p in d["proposals"]:
            if not prioritize(p):
                continue
            i = len(records)
            other = sorted(
                (set(p["years"]) - {p["year"]})
                or (set(years) - {2024, 2025, p["year"]}),
                key=lambda y: (abs(y - p["year"]), y),
            )
            dates = [p["year"], other[0] if other else 1992, d["reference"]]
            records.append(dict(number=i, compared=dates, **p))
            for col, y in enumerate(dates):
                tasks[d["sheet"], y].append((i, col))
    if not records:
        raise ValueError("No matching detections")
    with (DEST / "screen.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)
    result = np.zeros(((len(records) + 2) // 3, SIZE, 9, SIZE, 3), np.uint8)
    for (sheet, y), items in tasks.items():
        if not raw(sheet, y).exists():
            print("missing", sheet, y)
            continue
        im, tf = read(
            sheet, y, 4 if y >= 2014 else 2 if y in {1938, 1961, 1971, 1976} else 1
        )
        for i, col in items:
            out = tile(records[i], im, tf)
            cv.putText(
                out,
                (str(i) + "  " if not col else "") + str(y),
                (4, 15),
                cv.FONT_HERSHEY_DUPLEX,
                0.49,
                (10, 170, 255),
                1,
            )
            if col == 0:
                out[:, :3] = [0, 140, 220]
            result[i // 3, :, (i % 3) * 3 + col] = out
        del im
    rows = result.reshape((-1, SIZE * 9, 3))
    for j in range(0, len(records), 18):
        cv.imwrite(str(DEST / f"{j:03}.jpg"), rows[j // 3 * SIZE : (j // 3 + 6) * SIZE])
    print(len(records), flush=True)


if __name__ == "__main__":
    screen()
