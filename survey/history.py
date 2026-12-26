"""Retrieve additional municipal maps for local documentary review."""

import json
from pathlib import Path

from PIL import Image, ImageStat

from .context import TO_LOCAL, WMS
from .sources import WORK, ThreadPoolExecutor, download

PLANS = {1904: "GENLPLAN1904OGD", 1912: "GENLPLAN1912OGD", 1946: "BOMBENSCHADENOGD"}
FOLDER = WORK / "plans"


def source(r, year):
    e, n = map(round, TO_LOCAL.transform(r["lon"], r["lat"]))
    radius = max(250, r["span"] // 2)
    bbox = ",".join(map(str, (e - radius, n - radius, e + radius, n + radius)))
    return (
        WMS
        + "&width=768&height=768&layers="
        + PLANS[year]
        + "&styles=&format=image/png&bbox="
        + bbox
        + "&srs=EPSG:31256"
    )


def fetch_plan(pair):
    r, year = pair
    FOLDER.mkdir(exist_ok=True, parents=True)
    name = f"plan-{r['id']}-{year}.png"
    try:
        f = download(source(r, year), FOLDER / name, 3)
        with Image.open(f) as im:
            if im.size != (768, 768):
                raise ValueError("wrong map size")
            print(name, round(ImageStat.Stat(im.convert("L")).stddev[0], 1), flush=True)
    except Exception as exc:
        print("ERROR", name, exc, flush=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        list(
            pool.map(
                fetch_plan,
                [
                    (r, y)
                    for r in json.loads(Path("data/places.json").read_bytes())
                    if r["source"] != "temporal"
                    for y in PLANS
                ],
            )
        )


def render_plans(record, folder):
    """Export only reviewed public locators that have visible map content."""
    if record.get("public") is not True or record.get("sensitive"):
        raise ValueError("restricted record")
    folder.mkdir(exist_ok=True, parents=True)
    dates = []
    for year in PLANS:
        name = f"plan-{record['id']}-{year}.png"
        f = FOLDER / name
        if not f.exists():
            raise ValueError(f"Run survey.history to retrieve {name}")
        with Image.open(f) as im:
            if ImageStat.Stat(im.convert("L").crop((236, 236, 532, 532))).stddev[0] < 5:
                continue
            im.convert("RGB").save(folder / f"{record['id']}-{year}.jpg", quality=92)
        dates.append(year)
    return dates
