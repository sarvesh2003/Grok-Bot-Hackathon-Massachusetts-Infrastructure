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
    ap.add_argument("--hosted", action="store_true",
                    help="reset the HOSTED app's own database via POST /api/demo/reset (needs DEMO_PASSCODE in your env)")
    args = ap.parse_args()

    if args.hosted:
        import os
        if not args.url:
            print("--hosted needs --url, e.g. --url https://schoolimpact.up.railway.app")
            return 2
        passcode = os.environ.get("DEMO_PASSCODE", "")
        req = urllib.request.Request(args.url.rstrip("/") + "/api/demo/reset", method="POST",
                                     headers={"X-Demo-Passcode": passcode, "Content-Type": "application/json"}, data=b"{}")
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                out = json.load(r)
        except Exception as e:
            print(f"hosted reset failed: {e}  (is DEMO_PASSCODE set in your shell?)")
            return 1
        print(f"hosted app reset; old DB kept as {out['backup']}")
        for o in out["open_corrections"]:
            print(f"  {o['status']:<10} {o['building_id']} {o['system']}  ({o['id']})")
        try:
            with urllib.request.urlopen(args.url.rstrip("/") + "/api/eval", timeout=180) as r:
                rep = json.load(r)
            print(f"evaluation warmed: {sum(s['passed'] for s in rep['suites'])}/{sum(s['total'] for s in rep['suites'])} checks")
        except Exception as e:
            print(f"evaluation warm-up skipped ({e})")
        print("done: reload the browser")
        return 0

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
