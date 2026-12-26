"""Audit the entire local run before claiming full sheet coverage."""

import argparse
import hashlib
import json
from collections import Counter

from .analysis import OUTPUT, VERSION
from .sources import LAYERS, RAW, RECEIPTS, WORK, YEARS, raw, sheets


def audit(verify=False):
    totals = Counter()
    issues = []
    files = []
    assigned = 0
    grid = sheets()
    for s in grid.index:
        f = OUTPUT / f"{s}.json"
        d = json.loads(f.read_bytes()) if f.exists() else {}
        years = d.get("years", [])
        totals.update(years)
        assigned += len(d.get("proposals", []))
        for y in LAYERS:
            raster = raw(s, y)
            meta = RECEIPTS / (raster.name + ".json")
            if not meta.exists():
                issues.append((s, y, "missing receipt"))
                continue
            receipt = json.loads(meta.read_bytes())
            if not raster.exists():
                if verify:
                    issues.append((s, y, "missing archive"))
                continue
            if raster.stat().st_size != receipt["bytes"]:
                issues.append((s, y, "size"))
            if verify:
                with raster.open("rb") as fp:
                    if (
                        hashlib.file_digest(fp, "sha256").hexdigest()
                        != receipt["sha256"]
                    ):
                        issues.append((s, y, "digest"))
            files.append(receipt["bytes"])
        if years != YEARS or d.get("reference") != 2025 or d.get("version") != VERSION:
            issues.append((s, "years or version"))
        if set(map(int, d.get("registration", {}))) != set(YEARS[:-1]):
            issues.append((s, "alignment"))
        if not all(d.get(k) for k in ("terrain", "dom", "buildings")) or not all(
            (RAW / f"{s}_{k}.png").exists() for k in ("built", "green")
        ):
            issues.append((s, "context"))
        if any(
            p.get("height_m") is None or p.get("relief") is None
            for p in d.get("proposals", [])
        ):
            issues.append((s, "heights"))
    overview = json.loads((WORK / "overview/report.json").read_bytes())
    if overview["missing"]:
        issues.append(("overview", len(overview["missing"])))
    print(
        dict(
            sheets=len(grid),
            coverage=dict(sorted(totals.items())),
            archives=len(files),
            bytes=sum(files),
            patterns=assigned,
            problems=len(issues),
        ),
        flush=True,
    )
    for problem in issues[:15]:
        print(*problem)
    return issues


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Require local ZIPs and verify their full SHA-256 digests",
    )
    if audit(parser.parse_args().verify):
        raise SystemExit(1)
