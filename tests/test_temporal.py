import json
import re
from pathlib import Path

import numpy as np

from survey.change import baseline_changes, suppress
from survey.inventory import DATES
from survey.sources import HIST, YEARS
from survey.temporal import features

PUBLIC = Path("web/public")


def test_texture_is_orientation_tolerant():
    # A 101 pixel crop centres the 20 m samples on the same cells after rotation.
    image = np.full((101, 101), 64, dtype=np.uint8)
    image[38:59, 45:54] = 192
    fv = features(image)
    assert fv.shape == (5, 5, 28)
    assert np.isfinite(fv).all()
    assert fv[2, 2, 0] > fv[0, 0, 0] == 0
    np.testing.assert_allclose(np.rot90(fv), features(np.rot90(image)), atol=1e-4)


def test_changes_use_consecutive_surveys_and_both_modern_seasons():
    seq = np.zeros((len(YEARS), 3))
    seq[1] = [0.9, 0.9, 0.9]
    seq[2] = [0.85, 0.0, 0.75]
    seq[4, 1] = 0.88
    seq[-2] = [0.05, 0.1, 0.96]
    seq[-1] = [0.15, 0.05, 0.1]
    pair, peak, now = baseline_changes(seq)
    assert pair.tolist() == [0.85, 0, 0.75]
    assert peak.tolist() == [0.9] * 3
    assert now.tolist() == [0.15, 0.1, 0.96]


def test_cross_sheet_suppression():
    def at(sheet, east, rank):
        return dict(sheet=sheet, east=east, north=10, x=10, y=10, rank=rank)

    a, b, c = at("a", 0, 0.8), at("b", 105, 0.9), at("b", 211, 0.6)
    assert suppress([a, b, c]) == suppress([c, b, a]) == [b, c]
    assert suppress([]) == []


def test_temporal_publication():
    cases = json.loads((PUBLIC / "catalogue.json").read_bytes())
    rows = [r for r in cases if r["source"] == "temporal"]
    assert len(rows) >= 45
    assert len({(r["lon"], r["lat"]) for r in cases}) == len(cases)
    for r in rows:
        series = r["change"]
        assert r["public"] and not r.get("sensitive")
        assert r["landuse_dates"] == DATES
        assert series["peak"] in HIST
        assert len(series["votes"]) == len(YEARS)
        assert all(0 <= v <= 1 for v in series["votes"])
        assert 0 <= series["tree"] <= series["green"] <= 1
        assert series["rank"] >= 0.43
    stats = json.loads((PUBLIC / "summary.json").read_bytes())["temporal"]
    assert sum(stats["modes"].values()) == stats["review_pool"]
    assert stats["no_nearby_record"] <= stats["review_pool"] <= stats["separated"]
    assert stats["districts"] == 23
    data = stats["validation"]
    assert set(data["sheets"]).isdisjoint(data["validation"])
    for label, dates in [("historical", HIST), ("modern", YEARS[-2:])]:
        for metric in ("n", "correct"):
            assert data[label][metric] == sum(
                data["per_year"][str(y)][metric] for y in dates
            )


def test_encrypted_release_names_and_nonces():
    files = list((PUBLIC / "locked").iterdir())
    assert len(files) > 1 and (PUBLIC / "locked/index.bin").is_file()
    nonces = set()
    for path in files:
        assert re.fullmatch(r"(?:[a-f0-9]{16}-[0-9]+|index)\.bin", path.name)
        assert path.stat().st_size > 28
        with path.open("rb") as f:
            nonces.add(f.read(12))
    assert len(nonces) == len(files)
