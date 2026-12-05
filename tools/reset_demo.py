"""Reset the demo to its starting state: no reviews, no snapshots beyond snap-raw, no decisions.

Governance keeps accepted/rejected reviews final, so after one rehearsal the TechBoston
correction is no longer open. This moves the app database aside (kept as a timestamped
backup, never deleted) and, if a backend URL is given, asks it to re-register the
open corrections so the review queue is full again.

Usage (from repo root, same env the backend uses):
    python tools/reset_demo.py                      # move the app DB aside
    python tools/reset_demo.py --url http://localhost:8000   # ...and re-seed /api/conflicts

Then reload the browser (the plan on screen lives in page memory).
Touches only the app DB (SCHOOLIMPACT_APP_DB or ~/.schoolimpact/app.sqlite); the
organizers' data and the repo are never modified.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.governance.db import db_path  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", help="backend base URL to re-seed open corrections, e.g. http://localhost:8000")
    args = ap.parse_args()

    path = db_path()
    if path.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = path.with_name(f"{path.stem}.backup-{stamp}{path.suffix}")
        shutil.move(str(path), backup)
        for extra in (path.with_name(path.name + "-journal"), path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
            if extra.exists():
                shutil.move(str(extra), backup.with_name(backup.name + extra.name[len(path.name):]))
        print(f"moved app DB aside: {backup}")
    else:
        print(f"no app DB at {path}; already clean")

    if args.url:
        url = args.url.rstrip("/") + "/api/conflicts"
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                items = json.load(r)
        except Exception as e:  # report, don't hide: the reset itself already happened
            print(f"re-seed failed ({url}): {e}")
            return 1
        print(f"re-seeded {len(items)} open correction(s):")
        for o in items:
            print(f"  {o['status']:<10} {o['building_id']} {o['system']}  ({o['id']})")
        # Warm the evaluation cache (about 60 s cold) so the Evaluation tab opens instantly for judges.
        try:
            with urllib.request.urlopen(args.url.rstrip("/") + "/api/eval", timeout=180) as r:
                rep = json.load(r)
            ok = sum(s["passed"] for s in rep["suites"])
            total = sum(s["total"] for s in rep["suites"])
            print(f"evaluation warmed: {ok}/{total} checks in {rep['seconds']:.0f} s")
        except Exception as e:
            print(f"evaluation warm-up skipped ({e})")
    print("done: reload the browser to clear the plan on screen")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
