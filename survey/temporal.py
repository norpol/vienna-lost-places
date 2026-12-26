"""Multiscale structural change search. All spatial products stay in work/."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import cv2 as cv
import numpy as np

from .analysis import OUTPUT, read
from .context import limits
from .sources import HIST, WORK, sheets

ROOT = WORK / "temporal"
STEP = 20
N = 2500 // STEP
STEPS = np.s_[10::20, 10::20]
REDUCTION = {
    1938: 4,
    1956: 2,
    1961: 4,
    1971: 4,
    1976: 4,
    1981: 2,
    1986: 2,
    1992: 2,
    2024: 8,
    2025: 8,
}


def mean(a, k=39):
    return cv.boxFilter(a, cv.CV_32F, (k, k))[STEPS].copy()


def features(image):
    """Rotation-tolerant edge families, paired orthogonal lines, local texture."""
    g = image.astype(np.float32)
    cols = []
    for blur in (g, cv.GaussianBlur(g, (9, 9), 1.9)):
        x = cv.Sobel(blur, cv.CV_32F, 1, 0, ksize=3, scale=0.125)
        y = cv.Sobel(blur, cv.CV_32F, 0, 1, ksize=3, scale=0.125)
        m = cv.magnitude(x, y)
        # Second and fourth circular moments of gradient orientation.
        # An orthogonal pair cancels at order two but reinforces at order four.
        v = 1 / (0.01 + m)
        a, b = (x * x - y * y) * v, 2 * x * y * v
        c, d = (a * a - b * b) * v, 2 * a * b * v
        for k in (21, 41):
            power = mean(m, k)
            second = np.hypot(mean(a, k), mean(b, k)) / (power + 0.1)
            fourth = np.hypot(mean(c, k), mean(d, k)) / (power + 0.1)
            cols.extend(
                [
                    power,
                    second,
                    fourth,
                    fourth - second,
                    mean(m * m, k) / (1 + power * power),
                ]
            )
    for k in (21, 41):
        avg = mean(g, k)
        var = np.maximum(0, mean(g * g, k) - avg * avg)
        kernel = np.ones((k, k), np.uint8)
        hi = cv.dilate(image, kernel)[STEPS]
        lo = cv.erode(image, kernel)[STEPS]
        cols.extend(
            [np.sqrt(var), hi - avg, avg - lo, mean(np.abs(g - cv.blur(g, (7, 7))), k)]
        )
    return np.stack(cols, axis=2)


def grid(s, y, b, reg):
    im, tf = read(s, y, REDUCTION[y])
    if im.ndim == 3:
        im = cv.cvtColor(im, cv.COLOR_BGR2GRAY)
    # Use the known full-resolution footprint for odd-sized JPEG reductions.
    x = round(tf.c - b[0])
    t = round(b[-1] - tf.f)
    w = min(2500 - x, round(im.shape[1] * tf.a))
    h = min(2500 - t, round(-im.shape[0] * tf.e))
    if x < 0 or t < 0 or w <= 0 or h <= 0:
        raise ValueError((s, y, tf))
    out = np.zeros((2500, 2500), np.uint8)
    out[t : t + h, x : x + w] = cv.resize(
        im, (w, h), interpolation=cv.INTER_AREA if tf.a <= 1 else cv.INTER_LINEAR
    )
    if reg.get("accepted"):
        out = cv.warpAffine(
            out, np.float32([[1, 0, reg["dx"]], [0, 1, reg["dy"]]]), (2500, 2500)
        )
    return out


def extract(task):
    s, b = task
    folder = ROOT / s
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "features.npz"
    if path.exists():
        return s
    reg = json.loads((OUTPUT / f"{s}.json").read_bytes())["registration"]
    data = {}
    for y in [2025, 2024, *HIST]:
        f = folder / f"{y}.jpg"
        ref = grid(s, y, b, reg.get(str(y), {}))
        # The compressed images are a review cache. Compute features before encoding.
        if not cv.imwrite(str(f), ref, [cv.IMWRITE_JPEG_QUALITY, 82]):
            raise OSError(f)
        im = ref.astype(np.float32)
        if y == 2025:
            base = im
            mu = mean(base)
            sigma = np.sqrt(np.maximum(0, mean(base * base) - mu * mu))
        ay = mean(im)
        sy = np.sqrt(np.maximum(0, mean(im * im) - ay * ay))
        corr = (mean(im * base) - ay * mu) / (sigma * sy + 1)
        data[str(y)] = np.concatenate(
            [features(ref), corr[:, :, None], mean(np.float32(ref > 0))[:, :, None]],
            axis=-1,
        ).astype(np.float16)
    np.savez_compressed(folder / "features.tmp.npz", **data)
    (folder / "features.tmp.npz").replace(path)
    return s


def tasks():
    return [(s, limits(row)) for s, row in sheets().iterrows()]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        for i, s in enumerate(pool.map(extract, tasks())):
            print(i + 1, s, flush=True)


if __name__ == "__main__":
    main()
