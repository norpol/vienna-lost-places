"""Build the input to the local encryption step, never a public export."""

import csv
import json
import re
from pathlib import Path

import cv2 as cv
import numpy as np

from .candidates import annotate, patch
from .context import TO_LOCAL
from .evidence import private_crops
from .sources import WORK, YEARS, save
from .temporal import ROOT


def contact(r):
    # Eleven panels, with a final blank cell. Labels are rendered by the viewer.
    frames = [
        cv.resize(
            cv.imread(str(patch(r, y)), 0), (112, 112), interpolation=cv.INTER_AREA
        )
        for y in [*YEARS, "dgm"]
    ]
    frames.append(np.zeros_like(frames[0]))
    strip = np.vstack([np.hstack(frames[i : i + 4]) for i in [0, 4, 8]])
    ok, encoded = cv.imencode(".webp", strip, [cv.IMWRITE_WEBP_QUALITY, 65])
    if not ok:
        raise OSError("WebP encoding failed")
    return encoded.tobytes()


def older():
    """Import the optional earlier local review. Match by ID, never by order."""
    out = []
    with (WORK / "screen/audit.csv").open() as f:
        for r in csv.DictReader(f):
            if not r["montage"]:
                continue
            key = Path(r["montage"]).stem
            source = WORK / ("EXTRA.md" if key.startswith("extra") else "PRIVATE.md")
            section = next(
                t
                for t in source.read_text().split("\n## ")
                if "](" + key + ".jpg)" in t
            )
            title, _, rest = section.partition("\n")
            body = rest.split("[Image sequence]")[0].strip()
            links = re.findall(r"\[([^\]]+)\]\((https://[^)]+)\)", section)
            east, north = TO_LOCAL.transform(float(r["lon"]), float(r["lat"]))
            out.append(
                dict(
                    lon=float(r["lon"]),
                    lat=float(r["lat"]),
                    sheet=r["sheet"],
                    east=east,
                    north=north,
                    title=title,
                    body=body,
                    refs=links,
                    local=key,
                )
            )
    return annotate(out)


def detailed(folder, key, destination):
    frames = []
    for y in [*YEARS, "dgm"]:
        photo = cv.imread(str(folder / f"{key}-{y}.jpg"))
        if photo is None:
            raise OSError("Missing research photo")
        frames.append(cv.resize(photo, (384, 384), interpolation=cv.INTER_AREA))
    frames.append(np.zeros_like(frames[0]))
    full = np.vstack([np.hstack(frames[i : i + 4]) for i in [0, 4, 8]])
    if not cv.imwrite(str(destination), full, [cv.IMWRITE_WEBP_QUALITY, 83]):
        raise OSError("WebP encoding failed")


def prepare():
    dest = WORK / "sealed-input"
    dest.mkdir(exist_ok=True)
    records = []
    if (WORK / "screen/audit.csv").exists():
        for r in older():
            key = r.pop("local")
            detailed(WORK / "checks", key, dest / f"{len(records)}.webp")
            records.append(r)
    pool = json.loads((ROOT / "pool.json").read_bytes())
    extra = WORK / "additional-notes.json"
    notes = json.loads(extra.read_bytes()) if extra.exists() else {}
    ids = {(r["sheet"], r["x"], r["y"]) for r in pool}
    if not set(notes).issubset({f"{s}/{x}/{y}" for s, x, y in ids}):
        raise ValueError("unmatched notes")
    photos = []
    for i, r in enumerate(pool):
        if f"{r['sheet']}/{r['x']}/{r['y']}" in notes:
            photos.append(dict(r, id=i, span=200))
    if photos:
        private_crops(photos)
    for i, r in enumerate(pool):
        name = f"{r['sheet']}/{r['x']}/{r['y']}"
        if name in notes:
            r.update(notes[name])
        f = dest / f"{len(records)}.webp"
        if name in notes:
            r["span"] = 200
            detailed(WORK / "note-images", i, f)
        else:
            f.write_bytes(contact(r))
        records.append(r)
    save(dest / "index.json", records)
    print(
        "Private records",
        len(records),
        "with notes",
        sum(bool(r.get("body")) for r in records),
    )


if __name__ == "__main__":
    prepare()
