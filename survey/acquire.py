"""Resume a large survey in one download pool while survey.analysis --watch runs.

Use the default request limit unless the source can support more concurrent requests.
This command never evicts source files.
"""

import argparse
import shutil
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from .sources import LAYERS, fetch, raw, sheets


def queue(order):
    for sheet in dict.fromkeys(order):
        for y in LAYERS:
            if not raw(sheet, y).exists():
                yield sheet, y


def acquire(order, workers):
    remaining = iter(queue(order))
    failures = []
    with ThreadPoolExecutor(workers) as pool:
        active = {}
        while True:
            while len(active) < workers:
                job = next(remaining, None)
                if job is None:
                    break
                if shutil.disk_usage(".").free < 1_500_000_000:
                    raise SystemExit("Low disk space. Rerun after making room.")
                active[pool.submit(fetch, job)] = job
            if not active:
                break
            done, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in done:
                pair = active.pop(future)
                if future.result() is None:
                    failures.append(pair)
    if failures:
        raise SystemExit(f"Unresolved files {failures}")
    print("Acquisition finished", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, choices=range(1, 13), default=4)
    parser.add_argument("--prioritize", nargs="*", default=[])
    args = parser.parse_args()
    grid = sheets()
    unknown = set(args.prioritize) - set(grid.index)
    if unknown:
        parser.error(f"Unrecognized sheets {unknown}")
    acquire([*args.prioritize, *grid.index], args.workers)
