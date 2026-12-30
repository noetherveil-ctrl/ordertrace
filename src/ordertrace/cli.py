import argparse
import json
import math
import os
import shlex
import subprocess
import sys
from pathlib import Path

from .runner import DiagnosisError, Runner


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Reduce an order-dependent pytest failure.")
    p.add_argument("target", help="exact failing pytest node ID, relative to the pytest root")
    p.add_argument(
        "suite", nargs="*", help="collection paths (default: normal pytest discovery)"
    )
    p.add_argument("--repeat", type=int, default=2, help="observations per candidate")
    p.add_argument("--budget", type=int, default=100, help="maximum number of pytest processes")
    p.add_argument("--timeout", type=float, default=60.0, help="seconds per process")
    p.add_argument("--json", type=Path, metavar="FILE", help="save the deletion checks")
    opts = p.parse_args(argv)
    if (
        min(opts.repeat, opts.budget) < 1
        or not math.isfinite(opts.timeout)
        or opts.timeout <= 0
    ):
        p.error("repeat, budget and timeout must be positive and finite")
    if any(path.startswith("-") for path in opts.suite):
        p.error("pass paths only, without pytest options")
    runner = Runner(opts.target, opts.suite, opts.repeat, opts.budget, opts.timeout)
    try:
        if opts.json and opts.json.exists():
            raise DiagnosisError(f"won't overwrite {opts.json}")
        report = runner.diagnose()
        if opts.json:
            with opts.json.open("x", encoding="utf-8") as stream:
                json.dump(report, stream, indent=2)
                stream.write("\n")
    except (DiagnosisError, OSError) as exc:
        print(f"ordertrace: {exc} ({runner.runs} processes)", file=sys.stderr)
        return 2
    kept = report["kept"]
    failure = report["failure"]
    print(f"{len(report['original'])} earlier tests -> {len(kept)} needed for this replay")
    print(f"{failure['exception']} at {failure['file']}:{failure['line']} ({failure['phase']})")
    print()
    for check in report["deletions"]:
        outcome = "passes" if check["passed"] else "different outcome"
        print(f"Without {check['removed']}: {outcome}")
    print(f"\nChecked with {runner.runs} pytest processes. Replay from this directory:")
    join = subprocess.list2cmdline if os.name == "nt" else shlex.join
    print(join(report["replay"]))
    return 0
