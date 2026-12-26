import json

import cv2 as cv
import geopandas as gpd
import numpy as np
import pytest
from affine import Affine
from PIL import Image

from survey import analysis
from survey.publish import CATALOG, PUBLIC, check
from survey.sources import YEARS, raster


def test_controls_and_blank():
    # A translated, non-repeating texture provides independent train and check matches.
    a = np.random.default_rng(42).integers(0, 255, (625, 625), dtype=np.uint8)
    a = cv.resize(a, (2500, 2500), interpolation=cv.INTER_CUBIC)
    b = cv.warpAffine(a, np.float32([[1, 0, 4], [0, 1, -2]]), (2500, 2500))
    fit = analysis.match(a, b)
    assert fit["accepted"] and fit["controls"] > 50 and fit["test_error_m"] < 1
    assert (fit["dx"], fit["dy"]) == (4, -2)
    assert not analysis.match(a, np.zeros_like(b))["accepted"]


def test_edge_sheet(monkeypatch):
    x = np.full((50, 40), 137, np.uint8)
    monkeypatch.setattr(
        analysis, "read", lambda s, y: (x, Affine(50, 0, -12000, 0, -50, 345000))
    )
    aligned = analysis.image_grid(
        "32_2", 1956, (-12500, 342500, -10000, 345000), size=50
    )
    assert (
        aligned.shape == (50, 50)
        and not aligned[:, :10].any()
        and np.all(aligned[:, 10:] == 137)
    )
    assert raster("35_4", 1938) == "lb_img/35_4_lb1938.zip"
    assert raster("35_4", 2025) == "op_img/35_4_op_2025.zip"


def test_redaction():
    record = json.loads(CATALOG.read_bytes())[0]
    with pytest.raises(ValueError):
        check(dict(record, sensitive=True))
    with pytest.raises(ValueError):
        check(dict(record, public=False))
    with pytest.raises(ValueError):
        check(dict(record, id="../private"))
    with pytest.raises(ValueError):
        check(dict(record, articles=[]))


def test_release():
    records = json.loads(CATALOG.read_bytes())
    ids = {check(x)["id"] for x in records}
    assert len(ids) == len(records)
    expected = {f"{name}-{y}.jpg" for name in ids for y in [*YEARS, "dgm"]}
    assert {p.name for p in (PUBLIC / "evidence").iterdir()} == expected
    for name in expected:
        with Image.open(PUBLIC / "evidence" / name) as im:
            assert not im.getexif()
            im.verify()
    for ext in ["geojson", "gpkg"]:
        frame = gpd.read_file(PUBLIC / ("places." + ext))
        assert set(frame.id) == ids and frame.crs.to_epsg() == 4326
        assert frame.geometry.is_valid.all()
        assert frame.citations.str.startswith(
            "https://www.geschichtewiki.wien.gv.at/"
        ).all()
        assert frame.citations.str.contains(
            "digital.wienbibliothek.at", regex=False
        ).all()
        assert (frame.geometry.x - frame.lon).abs().max() < 1e-6
    assert len(json.loads((PUBLIC / "coverage.geojson").read_bytes())["features"]) == 98
    assert not any(
        "review" in f.name or f.name.endswith(".html") for f in PUBLIC.rglob("*")
    )


def test_cache(monkeypatch, tmp_path):
    from survey import sources

    monkeypatch.setattr(sources, "RECEIPTS", tmp_path)
    f = tmp_path / "screen.txt"
    f.write_text("done")
    assert sources.download("https://invalid.invalid", f) == f
    assert f.read_text() == "done"


def test_relief():
    terrain = np.zeros((80, 80), dtype=np.float32)
    terrain[30:50, 30:50] = 2
    high, slope, shade = analysis.relief(terrain)
    assert high[40, 40] > 0 and slope.max() > 0
    assert shade.dtype == np.uint8


def test_receipt_release_is_allowlisted():
    from survey.publish import public_receipt

    assert public_receipt("36_1_op_2025.zip.json")
    assert public_receipt("36_1_dom_tif.zip.json")
    assert public_receipt("FMZKGEBOGD-44_2-0-1250.json.json")
    assert not public_receipt("private-map.png.json")
    assert not public_receipt("archive-search.html.json")


def test_plans():
    from survey.history import source

    records = json.loads((PUBLIC / "catalogue.json").read_bytes())
    expected = set()
    for r in records:
        for y in r["plans"]:
            f = PUBLIC / "plans" / f"{r['id']}-{y}.jpg"
            expected.add(f)
            with Image.open(f) as im:
                assert im.size == (768, 768)
                assert not im.getexif()
                im.verify()
            assert source(r, y) in {s["url"] for s in r["sources"]}
    assert expected == set((PUBLIC / "plans").iterdir())
    receipts = json.loads((PUBLIC / "sources.json").read_bytes())
    assert {v["url"] for v in receipts if "width=768&height=768" in v["url"]} == {
        source(r, y) for r in records for y in r["plans"]
    }


def test_screening():
    from survey.screen import prioritize

    r = dict(kind="rectangle", length=20, years=[1956], trees=0.74)
    assert prioritize(r)
    assert not prioritize(dict(r, trees=0.55))
    assert prioritize(dict(r, trees=0.55, years=[1956, 1961]))
    assert not prioritize(dict(r, kind="axis"))


def test_resume_queue(monkeypatch, tmp_path):
    from survey import acquire

    monkeypatch.setattr(acquire, "LAYERS", [1938, 2025])
    monkeypatch.setattr(acquire, "raw", lambda s, y: tmp_path / f"{s}-{y}")
    (tmp_path / "a-1938").write_bytes(b"already downloaded")
    assert list(acquire.queue(["a", "a", "b"])) == [
        ("a", 2025),
        ("b", 1938),
        ("b", 2025),
    ]


def test_land_use_release():
    from survey.landuse import PERIODS

    public = json.loads((PUBLIC / "catalogue.json").read_bytes())
    urls = {
        r["url"]
        for r in json.loads((PUBLIC / "sources.json").read_bytes())
        if "REALNUT" in r["url"]
    }
    assert urls == {
        timeline["source"] for case in public for timeline in case["landuse"]
    }
    for case in public:
        assert [x["year"] for x in case["landuse"]] == case.get(
            "landuse_dates", PERIODS
        )
        assert all(x["features"] for x in case["landuse"])


def test_full_release():
    from collections import Counter

    coverage = json.loads((PUBLIC / "coverage.geojson").read_bytes())["features"]
    catalogue = json.loads((PUBLIC / "catalogue.json").read_bytes())
    summary = json.loads((PUBLIC / "summary.json").read_bytes())
    sources = json.loads((PUBLIC / "sources.json").read_bytes())
    zips = [r for r in sources if r["url"].endswith(".zip")]
    assert len({r["url"] for r in zips}) == summary["archives"] == 98 * 12
    assert sum(r["bytes"] for r in zips) == summary["archive_bytes"]
    assert all(len(r["sha256"]) == 64 for r in sources)
    assert all(
        f["properties"]["state"] == "complete" and f["properties"]["checks"] == 8
        for f in coverage
    )
    assert summary["complete"] == len(coverage)
    assert sum(f["properties"]["accepted"] for f in coverage) == sum(
        v for k, v in summary["accepted_by_year"].items() if int(k) < 2014
    )
    assert Counter(r["status"] for r in catalogue) == summary["reviewed_cases"]
    for r in catalogue:
        assert bool(r["model"]) == (r["source"] == "detection")
        if r["model"]:
            assert r["model"]["year"] in YEARS and 0 <= r["model"]["trees"] <= 1
