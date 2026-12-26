"""Detect historical geometry on a 0.5 m grid, then score present land cover.
The objects are hypotheses. Only separate, visually reviewed records can be published.
"""

import argparse
import json
import shutil
import time
from zipfile import ZipFile

import cv2 as cv
import numpy as np
from affine import Affine
from rasterio.features import rasterize
from skimage.filters import sobel

from .context import TO_GPS, limits, prepare
from .sources import (
    HIST,
    LAYERS,
    RAW,
    WORK,
    ThreadPoolExecutor,
    boundaries,
    fetch,
    raw,
    save,
    sheets,
)

cv.setNumThreads(1)
VERSION = 3
OUTPUT = WORK / "runs"
OUTPUT.mkdir(exist_ok=True)
GREEN = [(0, 168, 56), (0, 230, 76), (190, 255, 211)]


def read(s, y, reduce=1):
    """JPEG + world file. Explicit centre-to-corner conversion."""
    with ZipFile(raw(s, y)) as z:

        def entry(ext):
            return z.read(next(n for n in z.namelist() if n.lower().endswith(ext)))

        a, d, b, e, c, f = map(
            float, entry((".wld", ".jgw", ".tfw")).replace(b",", b".").split()
        )
        tf = Affine(a, b, c, d, e, f) * Affine.translation(-0.5, -0.5)
        mode = (
            cv.IMREAD_UNCHANGED
            if type(y) == str
            else (
                {1: 1, 2: 17, 4: 33, 8: 65}[reduce]
                if y >= 2014
                else {1: 0, 2: 16, 4: 32}[reduce]
            )
        )
        image = cv.imdecode(np.frombuffer(entry((".jpg", ".tif")), np.uint8), mode)
        if image is None or b or d or abs(abs(e) - a) > 0.0001:
            raise ValueError(f"Unsupported image {s} {y}")
        return image, tf * Affine.scale(reduce)


def image_grid(s, y, bounds, size=5000):
    im, tf = read(s, y)
    if im.ndim == 3:
        im = cv.cvtColor(im, cv.COLOR_BGR2GRAY)
    x0, _, _, y0 = bounds
    # Edge sheets can start 500 m east of the nominal edge. Never stretch them.
    width = round(im.shape[1] * tf.a * size / 2500)
    height = round(-im.shape[0] * tf.e * size / 2500)
    left = round((tf.c - x0) * size / 2500)
    top = round((y0 - tf.f) * size / 2500)
    if (
        min(left, top) < 0
        or left + width > size
        or top + height > size
        or min(width, height) < 1
    ):
        raise ValueError(f"Unexpected extent {s} {y} {tf} {im.shape}")
    resized = cv.resize(im, (width, height), interpolation=cv.INTER_AREA)
    return cv.copyMakeBorder(
        resized,
        top,
        size - top - height,
        left,
        size - left - width,
        cv.BORDER_CONSTANT,
        value=0,
    )


def match(old, new):
    """Local patch matches every 100 m, independent validation on held-out patches."""

    def normalize(im):
        small = cv.resize(im, (2500, 2500), interpolation=cv.INTER_AREA)
        return cv.GaussianBlur(cv.createCLAHE(1.7, (32, 32)).apply(small), (5, 5), 1)

    first, second = map(normalize, (old, new))
    pairs = []
    for y in range(50, 2500, 100):
        for x in range(50, 2500, 100):
            patch = first[y - 31 : y + 31, x - 31 : x + 31]
            if patch.std() < 20:
                continue
            local = second[y - 45 : y + 45, x - 45 : x + 45]
            corr = cv.matchTemplate(local, patch, cv.TM_CCOEFF_NORMED)
            _, peak, _, (u, v) = cv.minMaxLoc(corr)
            if peak < 0.58 or not (2 <= u <= 26 and 2 <= v <= 26):
                continue
            cv.circle(corr, (u, v), 6, -1, -1)
            if corr.max() > peak - 0.075:
                continue
            pairs.append(((x, y), (x + u - 14, y + v - 14)))
    failed = dict(accepted=False, dx=0.0, dy=0.0, test_error_m=None, controls=0)
    if len(pairs) < 12:
        return failed
    pairs = np.asarray(pairs)
    train = np.arange(len(pairs)) % 4 != 0
    src, dst = pairs[:, 0], pairs[:, 1]
    _, ok = cv.estimateAffinePartial2D(
        src[train], dst[train], method=cv.RANSAC, ransacReprojThreshold=3
    )
    if ok is None or ok.sum() < 8:
        return failed
    # Keep translation only to avoid extrapolating a rotation across sparse controls.
    offsets = dst - src
    delta = np.median(offsets[train][ok.ravel() > 0], axis=0)
    err = float(np.median(np.linalg.norm(offsets[~train] - delta, axis=1)))
    passed = err <= 3 and np.linalg.norm(delta) <= 8
    return dict(
        accepted=bool(passed),
        dx=round(float(delta[0]), 2),
        dy=round(float(delta[1]), 2),
        test_error_m=round(err, 2),
        controls=int((~train).sum()),
    )


def relief(dem):
    dem = dem.astype("float32")
    valid = np.isfinite(dem) & (dem > -500) & (dem < 1500)
    dem[~valid] = 0
    fine = cv.GaussianBlur(dem, (0, 0), 1.2)
    high = fine - cv.GaussianBlur(dem, (0, 0), 8)
    high[~valid] = 0
    slope = sobel(fine)
    gx = cv.Sobel(fine, cv.CV_32F, 1, 0, ksize=3) / 8
    gy = cv.Sobel(fine, cv.CV_32F, 0, 1, ksize=3) / 8
    shade = np.mean(
        [
            np.clip(
                (0.7 + gx * np.cos(az) + gy * np.sin(az))
                / np.sqrt(1 + gx * gx + gy * gy),
                0,
                1,
            )
            for az in (2.35, 3.14, 3.92, 4.71)
        ],
        axis=0,
    )
    return high, slope, np.uint8(np.clip(160 * shade + 30 * high + 50, 0, 255))


def masks(s, row, city):
    x, _, _, y = limits(row)
    cover = cv.imread(str(RAW / f"{s}_green.png"))
    if cover is None:
        raise ValueError("missing vegetation")
    veg = np.zeros(cover.shape[:2], np.uint8)
    for col in GREEN:
        veg |= cv.inRange(cover, col, col)
    trees = cv.inRange(cover, GREEN[0], GREEN[0])
    built = (
        cv.imread(str(RAW / f"{s}_built.png"), 0)
        if (RAW / f"{s}_built.png").exists()
        else None
    )
    within = rasterize(
        [city.buffer(250)],
        out_shape=veg.shape,
        transform=Affine(1, 0, x, 0, -1, y),
        dtype="uint8",
    )
    valid = (veg > 0) & (within == 1)
    if built is not None:
        valid &= cv.dilate(built, np.ones((7, 7), np.uint8)) == 0
    return valid, trees > 0, built is not None


def objects(im, valid):
    """Connected roof-like regions with parallel edges, plus elongated alignments."""
    normalized = cv.createCLAHE(1.7, (50, 50)).apply(im)
    blur = cv.GaussianBlur(normalized, (5, 5), 1)
    local = cv.boxFilter(blur, -1, (49, 49))
    bright = cv.subtract(blur, local)
    mask = cv.morphologyEx(
        np.uint8(bright > 22), cv.MORPH_CLOSE, np.ones((5, 5), np.uint8)
    )
    mask = cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones((4, 4), np.uint8))
    for cnt in cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]:
        area = cv.contourArea(cnt)
        if not 180 <= area <= 16000:
            continue
        rect = cv.minAreaRect(cnt)
        (cx, cy), (w, h), angle = rect
        if not (40 < cx < 4960 and 40 < cy < 4960 and valid[int(cy / 2), int(cx / 2)]):
            continue
        fill = area / max(w * h, 1)
        if min(w, h) < 10 or max(w, h) > 220 or fill < 0.73:
            continue
        approx = cv.approxPolyDP(cnt, 0.035 * cv.arcLength(cnt, True), True)
        if len(approx) != 4 or not cv.isContourConvex(approx):
            continue
        yield (
            "rectangle",
            cx / 2,
            cy / 2,
            max(w, h) / 2,
            min(w, h) / 2,
            angle + (90 if h > w else 0),
            fill,
        )
    # Look for long, straight features crossing current green space.
    small = cv.resize(blur, (2500, 2500), interpolation=cv.INTER_AREA)
    lines = cv.createLineSegmentDetector(cv.LSD_REFINE_NONE).detect(small)[0]
    if lines is None:
        return
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        length = np.hypot(x1 - x2, y1 - y2)
        if length < 75:
            continue
        x, y = (x1 + x2) / 2, (y1 + y2) / 2
        if not (20 < x < 2480 and 20 < y < 2480 and valid[int(y), int(x)]):
            continue
        if (
            np.mean(
                valid[
                    np.linspace(y1, y2, 40).astype(int).clip(0, 2499),
                    np.linspace(x1, x2, 40).astype(int).clip(0, 2499),
                ]
            )
            < 0.65
        ):
            continue
        yield (
            "axis",
            float(x),
            float(y),
            float(length),
            6.0,
            float(np.rad2deg(np.arctan2(y2 - y1, x2 - x1))),
            0.8,
        )


def analyse(s, row, city, years):
    b = limits(row)
    valid, trees, building = masks(s, row, city)
    ref = 2025 if 2025 in years else max(years)
    modern = image_grid(s, ref, b)
    dem = raw(s, "dgm").exists()
    if dem:
        elevation, tf = read(s, "dgm")
        high, slope, shade = relief(elevation)
        left = round(tf.c + 0.5 - b[0])
        top = round(b[-1] - tf.f + 0.5)
        if left or top:
            high, slope, shade = [
                cv.copyMakeBorder(ar, top, 0, left, 0, cv.BORDER_CONSTANT, value=0)
                for ar in (high, slope, shade)
            ]
        cv.imwrite(
            str(OUTPUT / (s + "_shade.jpg")),
            cv.resize(shade, (1250, 1250), interpolation=cv.INTER_AREA),
        )
    heights = None
    if dem and raw(s, "dom").exists():
        surface, st = read(s, "dom")
        if (
            abs(st.c - tf.c) < 1
            and abs(st.f - tf.f) < 1
            and np.allclose(surface.shape, np.array(elevation.shape) * 2, atol=2)
        ):
            heights = (
                cv.resize(
                    surface,
                    (elevation.shape[1], elevation.shape[0]),
                    interpolation=cv.INTER_AREA,
                )
                - elevation
            )
            heights[(heights < 0) | (heights > 300)] = 0
            heights = cv.copyMakeBorder(
                heights, top, 0, left, 0, cv.BORDER_CONSTANT, value=0
            )
        del surface
    registrations = {}
    candidates = []
    for y in years:
        if y == ref:
            continue
        old = image_grid(s, y, b)
        reg = match(old, modern)
        registrations[y] = reg
        if reg["accepted"]:
            old = cv.warpAffine(
                old,
                np.float32([[1, 0, 2 * reg["dx"]], [0, 1, 2 * reg["dy"]]]),
                (5000, 5000),
            )
        if y not in HIST:
            continue
        for kind, x, t, l, w, ang, fill in objects(old, valid):
            a, c = int(x), int(t)
            radius = min(18, int(l * 0.5) + 2)
            loc = np.s_[c - radius : c + radius, a - radius : a + radius]
            if valid[loc].mean() < 0.70:
                continue
            px = np.s_[
                2 * (c - radius) : 2 * (c + radius), 2 * (a - radius) : 2 * (a + radius)
            ]
            before = old[px]
            after = modern[px]
            if np.std(before) < 18 or np.std(after) < 3 or np.mean(before < 3) > 0.1:
                continue
            corr = float(np.corrcoef(before.ravel(), after.ravel())[0, 1])
            if corr > 0.4:
                continue
            tree = float(trees[loc].mean())
            terrain = round(float(np.std(high[loc])), 2) if dem else None
            score = round(
                25 * min(l / 40, 1)
                + 20 * fill
                + 20 * tree
                + 15 * (1 - max(corr, 0))
                + 10 * reg["accepted"]
                + 10 * min((terrain or 0) / 0.4, 1),
                2,
            )
            lon, lat = TO_GPS.transform(b[0] + x, b[-1] - t)
            candidates.append(
                dict(
                    sheet=s,
                    year=y,
                    kind=kind,
                    x=round(x, 1),
                    y=round(t, 1),
                    lon=round(lon, 6),
                    lat=round(lat, 6),
                    length=round(l, 1),
                    width=round(w, 1),
                    angle=round(ang, 1),
                    trees=round(tree, 2),
                    relief=terrain,
                    height_m=round(float(np.median(heights[loc])), 1)
                    if heights is not None
                    else None,
                    correlation=round(corr, 3),
                    score=score,
                )
            )
    candidates.sort(key=lambda i: -i["score"])
    # Combine detections of the same feature across survey years.
    unique = []
    for item in candidates:
        twin = next(
            (
                v
                for v in unique
                if item["kind"] == v["kind"]
                and (v["x"] - item["x"]) ** 2 + (v["y"] - item["y"]) ** 2 < 144
            ),
            None,
        )
        if twin is None:
            item["years"] = [item["year"]]
            unique.append(item)
        elif item["year"] not in twin["years"]:
            twin["years"].append(item["year"])
    state = dict(
        version=VERSION,
        sheet=s,
        years=years,
        reference=ref,
        buildings=building,
        terrain=dem,
        dom=heights is not None,
        registration=registrations,
        proposals=unique,
    )
    save(OUTPUT / f"{s}.json", state)
    return state


def run(grid, city, watch=False):
    while True:
        incomplete = 0
        for s, row in grid.iterrows():
            years = sorted(y for y in [*HIST, 2024, 2025] if raw(s, y).exists())
            dest = OUTPUT / f"{s}.json"
            last = json.loads(dest.read_bytes()) if dest.exists() else {}
            if (
                len(years) < 10
                or not raw(s, "dom").exists()
                or not raw(s, "dgm").exists()
                or not (RAW / f"{s}_built.png").exists()
            ):
                incomplete += 1
            if len(years) < 2 or not (RAW / f"{s}_green.png").exists():
                continue
            if (
                last.get("version") == VERSION
                and last.get("years") == years
                and last.get("buildings") == (RAW / f"{s}_built.png").exists()
                and last.get("terrain") == raw(s, "dgm").exists()
                and last.get("dom") == raw(s, "dom").exists()
                and (
                    not last.get("dom")
                    or all(p["height_m"] is not None for p in last["proposals"])
                )
            ):
                continue
            if (
                watch
                and last.get("version") == VERSION
                and len(years) not in [2, 4, 6, 10]
                and 2025 in last["years"]
            ):
                continue
            try:
                state = analyse(s, row, city, years)
                print(
                    s,
                    years,
                    len(state["proposals"]),
                    state["registration"].get(1956),
                    flush=True,
                )
            except Exception as e:
                import traceback

                traceback.print_exc()
                print("ERROR", s, repr(e), flush=True)
        if not watch or not incomplete:
            break
        time.sleep(12)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--sheet", nargs="+")
    parser.add_argument(
        "--evict",
        action="store_true",
        help="Remove downloaded archives of completed sheets after scoring",
    )
    args = parser.parse_args()
    grid = sheets()
    if args.sheet:
        grid = grid.loc[args.sheet]
    city = boundaries().union_all()
    if args.fetch:
        for s, row in grid.iterrows():
            file = OUTPUT / f"{s}.json"
            last = json.loads(file.read_bytes()) if file.exists() else {}
            if (
                last.get("version") == VERSION
                and last.get("terrain")
                and last.get("dom")
                and last.get("buildings")
                and len(last["years"]) == 10
            ):
                continue
            if shutil.disk_usage(".").free < 1_500_000_000:
                raise SystemExit("Low disk space")
            prepare((s, row))
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(fetch, [(s, y) for y in LAYERS]))
            run(grid.loc[[s]], city)
            last = json.loads(file.read_bytes()) if file.exists() else {}
            if (
                args.evict
                and last.get("terrain")
                and last.get("dom")
                and last.get("buildings")
                and len(last["years"]) == 10
            ):
                for y in LAYERS:
                    raw(s, y).unlink(missing_ok=True)
    else:
        run(grid, city, args.watch)
