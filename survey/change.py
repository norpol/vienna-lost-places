"""Learn building-associated texture from stable sites and rank its disappearance."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import cv2 as cv
import numpy as np
from affine import Affine
from rasterio.features import rasterize
from scipy.ndimage import maximum_filter
from scipy.spatial import cKDTree
from sklearn.ensemble import RandomForestClassifier

from .analysis import GREEN
from .context import TO_GPS
from .inventory import polygons
from .sources import HIST, RAW, YEARS, boundaries, save
from .temporal import ROOT, STEP, N, mean, tasks


def ground(s):
    built = cv.imread(str(RAW / f"{s}_built.png"), 0)
    if built is None:
        raise ValueError(f"No building mask for {s}")
    return mean(np.float32(built > 0)), mean(np.float32(built > 0), 21)


def samples(item):
    """High-contrast unchanged sites transfer labels from the contemporary map."""
    i, s = item
    rng = np.random.default_rng(i + 118)
    built, centre = ground(s)
    full = (built > 0.22) & (centre > 0.17)
    empty = (built < 0.005) & (centre == 0)
    X, Y, dates = [], [], []
    with np.load(ROOT / s / "features.npz") as f:
        for y in YEARS:
            im = f[str(y)].astype(np.float32)
            stable = (im[:, :, -2] > (0.38 if y in HIST else 0.18)) & (
                im[:, :, -1] > 0.99
            )
            sides = [np.where((q & stable).ravel())[0] for q in (empty, full)]
            count = min(90, *map(len, sides))
            if not count:
                continue
            for label, idx in enumerate(sides):
                picked = rng.choice(idx, count, replace=False)
                X.append(im.reshape(N * N, -1)[picked, :-2])
                Y.extend([label] * count)
                dates.extend([y] * count)
    if not X:
        return None
    return np.concatenate(X), np.int32(Y), np.int32(dates)


def votes(model, x):
    if not len(x):
        return np.array([], dtype=float)
    return model.predict_proba(x)[:, 1]


def fit(tiles):
    cv.setRNGSeed(118)
    parts = [[], []]
    for i, (s, b) in enumerate(tiles):
        d = samples((i, s))
        if d:
            parts[int(i % 5 == 4)].append(d)
    train, valid = [[np.concatenate(v) for v in zip(*p)] for p in parts]
    model = RandomForestClassifier(
        n_estimators=64,
        max_depth=12,
        min_samples_leaf=7,
        max_features=6,
        random_state=118,
        n_jobs=1,
    ).fit(train[0], train[1])
    pred = votes(model, valid[0]) >= 0.5

    def check(q):
        return dict(n=int(q.sum()), correct=int(((pred == valid[1]) & q).sum()))

    result = dict(
        train=len(train[1]),
        sheets=[s for i, (s, _) in enumerate(tiles) if i % 5 != 4],
        validation=[s for i, (s, _) in enumerate(tiles) if i % 5 == 4],
        historical=check(valid[2] < 2000),
        modern=check(valid[2] > 2000),
        per_year={y: check(valid[2] == y) for y in YEARS},
    )
    print(result, flush=True)
    save(ROOT / "metrics.json", result)
    return model


def baseline_changes(series):
    """Evaluate every historical breakpoint, guarding against isolated bright years."""
    old = series[:-2]
    new = series[-2:].max(axis=0)
    persistent = np.minimum(old[:-1], old[1:])
    paired = persistent.max(axis=0)
    strongest = old.max(axis=0)
    return paired, strongest, new


def init_worker(trained):
    global model
    model = trained


def score(item):
    s, b, target, former, current = item

    built, centre = ground(s)
    cover = cv.imread(str(RAW / f"{s}_green.png"))
    green = mean(np.float32(sum(cv.inRange(cover, col, col) > 0 for col in GREEN) > 0))
    trees = mean(np.float32(cv.inRange(cover, GREEN[0], GREEN[0]) > 0))
    margin = np.zeros_like(target, bool)
    margin[2:-2, 2:-2] = True
    open_land = np.isin(current, [211, 212, 232, 233, 241])
    changed = np.isin(former, [1]) & open_land
    mask = (
        (target > 0)
        & margin
        & (centre < 0.018)
        & (built < 0.08)
        & ((green > 0.42) | (open_land & (green > 0.21)))
    )
    if not mask.any():
        return []
    series = np.zeros((len(YEARS), N, N), np.float32)
    with np.load(ROOT / s / "features.npz") as f:
        for i, y in enumerate(YEARS):
            x = f[str(y)].astype(np.float32)
            ok = (x[:, :, -1] > 0.985) & mask & (x[:, :, 20] > 5)
            if y >= 2024:
                mask &= x[:, :, -1] > 0.985
            series[i, ok] = votes(model, x[ok, :-2])
    pair, peak, now = baseline_changes(series)
    mass = np.maximum(0, (0.73 * pair + 0.27 * peak) - now)
    # Independent adjacent windows reward groups of buildings over isolated lines.
    area = cv.blur(mass, (3, 3))
    rank = (
        0.56 * mass
        + 0.22 * area
        + 0.105 * trees
        + 0.065 * green
        + 0.07 * changed
        + 0.035 * open_land
    )
    candidates = []
    for typ, base, allowed in [
        ("repeat", rank, (pair >= 0.63) & (mass >= 0.44)),
        (
            "brief",
            0.67 * (peak - now)
            + 0.12 * area
            + 0.10 * trees
            + 0.06 * green
            + 0.08 * changed,
            (pair < 0.63) & (peak >= 0.79) & (peak - now > 0.6),
        ),
        (
            "conversion",
            0.55 * (peak - now)
            + 0.19 * area
            + 0.09 * trees
            + 0.12 * green
            + 0.15 * changed,
            changed & (peak > 0.53) & (peak - now > 0.33),
        ),
    ]:
        val = np.where(allowed & mask, base, 0)
        for t, x in zip(*np.where((val == maximum_filter(val, size=7)) & (val > 0))):
            a, c = int(x * STEP + 10), int(t * STEP + 10)
            lon, lat = TO_GPS.transform(b[0] + a, b[3] - c)
            seq = [round(float(v), 3) for v in series[:, t, x]]
            candidates.append(
                dict(
                    sheet=s,
                    x=a,
                    y=c,
                    lon=round(lon, 6),
                    lat=round(lat, 6),
                    east=b[0] + a,
                    north=b[3] - c,
                    mode=typ,
                    rank=round(float(val[t, x]), 4),
                    tree=round(float(trees[t, x]), 2),
                    green=round(float(green[t, x]), 2),
                    peak=HIST[int(np.argmax(seq[:-2]))],
                    votes=seq,
                )
            )
    return candidates


def assemble(tiles):
    city = boundaries().union_all()
    early = polygons(1981)
    late = polygons(2024)
    built_codes = "WO WM HG IA SC VW RE KH KT MI EV LP TH GE SB GM".split()
    early = early[early.code.isin(built_codes)]

    def raster(land, tf, bb, flag=False):
        sel = land.iloc[land.sindex.query(bb)]
        if not len(sel):
            return np.zeros((N, N), np.uint16)
        return rasterize(
            ((r.geometry, 1 if flag else int(r.code)) for r in sel.itertuples()),
            transform=tf,
            out_shape=(N, N),
            dtype="uint16",
        )

    from shapely import box

    for s, b in tiles:
        tf = Affine(STEP, 0, b[0], 0, -STEP, b[3])
        target = rasterize([city], out_shape=(N, N), transform=tf, dtype="uint8")
        yield s, b, target, raster(early, tf, box(*b), True), raster(late, tf, box(*b))


def suppress(all_rows, radius=105):
    if not all_rows:
        return []
    ordered = sorted(all_rows, key=lambda p: (-p["rank"], p["sheet"], p["x"], p["y"]))
    coords = np.array([(p["east"], p["north"]) for p in ordered])
    tree = cKDTree(coords)
    skip = set()
    out = []
    for i, r in enumerate(ordered):
        if i in skip:
            continue
        skip.update(tree.query_ball_point(coords[i], radius))
        out.append(r)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fit", action="store_true")
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    tiles = tasks()
    trained = fit(tiles[:32])
    if args.partial:
        tiles = [t for t in tiles if (ROOT / t[0] / "features.npz").exists()]
    all_rows = []
    missing = [
        t for t in tiles if not (ROOT / t[0] / "scores.json").exists() or args.fit
    ]
    if missing:
        with ProcessPoolExecutor(
            3, initializer=init_worker, initargs=(trained,)
        ) as pool:
            for (s, b), group in zip(missing, pool.map(score, assemble(missing))):
                save(ROOT / s / "scores.json", group)
                print(s, len(group), flush=True)
    for s, b in tiles:
        all_rows += json.loads((ROOT / s / "scores.json").read_bytes())
    filtered = suppress(all_rows)
    save(ROOT / ("preliminary.json" if args.partial else "ranked.json"), filtered)
    print("Proposals", len(all_rows), "Separated", len(filtered), flush=True)


if __name__ == "__main__":
    main()
