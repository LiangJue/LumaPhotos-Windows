"""Run isolated, offscreen Windows smoke and stress suites. No personal folders."""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

SUITES = (
    "DEFAULT",
    "OPENING",
    "SCROLL",
    "DATES",
    "INDEX",
    "ALBUMS",
    "ORGANIZE",
    "SCOPES",
    "PLACES",
    "DESTINATIONS",
    "ROUTES",
)
STRESS = {
    "LIBRARY": {"QA_LARGE": "50802", "QA_MULTI": "1"},
    "MAP": {"QA_PLACE_VOLUME": "50802"},
    "MATCHES": {"QA_LARGE": "22773", "QA_MULTI": "1", "QA_FULL_MATCH": "1"},
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stress", action="store_true", help="Include large synthetic libraries")
    parser.add_argument("--only", nargs="+", choices=[*SUITES, *STRESS, "INTERACTION", "GUIDE"])
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    logs = root / "work" / "regression"
    logs.mkdir(parents=True, exist_ok=True)
    cases = {s: ({} if s == "DEFAULT" else {"QA_" + s: "1"}) for s in SUITES}
    if args.stress or args.only:
        cases.update(STRESS)
    runs = [
        (s, "scripts.ui_test", {**opts, **window})
        for window in ({}, {"QA_NARROW": "1"})
        for s, opts in cases.items()
    ]
    runs.extend([("INTERACTION", "scripts.interaction", {}), ("GUIDE", "scripts.check_guide", {})])
    env = {k: v for k, v in os.environ.items() if not k.startswith("QA_")}
    env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
    failed = []
    for suite, module, options in runs:
        if args.only and suite not in args.only:
            continue
        name = suite.lower() + ("-narrow" if "QA_NARROW" in options else "")
        start = time.monotonic()
        with (logs / (name + ".log")).open("wb") as fp:
            try:
                status = subprocess.run(
                    [sys.executable, "-B", "-m", module],
                    cwd=root,
                    env=env | options,
                    stdout=fp,
                    stderr=subprocess.STDOUT,
                    check=False,
                    timeout=1200 if suite in STRESS else 240,
                ).returncode
            except subprocess.TimeoutExpired:
                status = 124
        if status:
            failed.append(name)
        print(name, "FAIL" if status else "PASS", round(time.monotonic() - start, 1), "s", flush=True)
    if failed:
        raise SystemExit("Failed: " + ", ".join(failed))


if __name__ == "__main__":
    main()
