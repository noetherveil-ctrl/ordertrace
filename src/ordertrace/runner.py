"""One fresh interpreter per observation. Cache only complete repeated trials."""

import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .reduce import Sequence, minimize


class DiagnosisError(RuntimeError):
    pass


@dataclass(frozen=True)
class Observation:
    selected: Sequence
    outcome: str | None
    failures: list[dict]

    def matches(self, fingerprint: dict) -> bool:
        return self.failures == [fingerprint]

    @property
    def passed(self) -> bool:
        return self.outcome == "passed" and not self.failures


class Runner:
    def __init__(self, victim: str, suite: list[str], repeat: int, budget: int, timeout: float):
        self.victim = victim
        self.suite = suite
        self.repeat = repeat
        self.budget = budget
        self.timeout = timeout
        self.runs = 0
        self.cache: dict[Sequence, Observation] = {}

    def launch(self, prefix: Sequence | None) -> Observation:
        if self.runs >= self.budget:
            raise DiagnosisError("run budget exhausted; increase --budget to continue")
        self.runs += 1
        with tempfile.TemporaryDirectory(prefix="ordertrace-") as tmp:
            path = Path(tmp)
            request, report = path / "request.json", path / "report.json"
            request.write_text(
                json.dumps({"victim": self.victim, "prefix": prefix, "output": str(report)}),
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "ordertrace.probe",
                "--tb=no",
                "--maxfail=0",
                "-o",
                f"cache_dir={path / 'cache'}",
                *self.suite,
            ]
            try:
                proc = subprocess.run(
                    cmd,
                    env={**os.environ, "ORDERTRACE_REQUEST": str(request)},
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    stdin=subprocess.DEVNULL,
                    timeout=self.timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise DiagnosisError(f"pytest exceeded {self.timeout:g} seconds") from exc
            if not report.is_file():
                detail = proc.stderr.decode(errors="replace").strip()[-500:]
                raise DiagnosisError(
                    f"pytest produced no report (exit {proc.returncode}) {detail}"
                )
            data = json.loads(report.read_text(encoding="utf-8"))
            if data["error"]:
                raise DiagnosisError(data["error"])
            if proc.returncode not in (0, 1) or bool(data["failures"]) != bool(proc.returncode):
                raise DiagnosisError(
                    f"unexpected pytest exit {proc.returncode}; run the suite directly"
                )
            return Observation(tuple(data["selected"]), data["outcome"], data["failures"])

    def observe(self, prefix: Sequence | None, *, fresh: bool = False) -> Observation:
        if prefix is not None and not fresh and prefix in self.cache:
            return self.cache[prefix]
        first = self.launch(prefix)
        key = first.selected[:-1]
        for _ in range(self.repeat - 1):
            if self.launch(prefix) != first:
                raise DiagnosisError("inconsistent runs; check flaky tests or collection order")
        if key in self.cache and self.cache[key] != first:
            raise DiagnosisError("confirmation changed the result; the failure may be flaky")
        self.cache[key] = first
        return first

    def diagnose(self) -> dict:
        baseline = self.observe(None)
        if len(baseline.failures) != 1 or baseline.failures[0]["node"] != self.victim:
            raise DiagnosisError("expected the target to be the only failure up to that point")
        fingerprint = baseline.failures[0]
        if "exception" not in fingerprint:
            raise DiagnosisError("the target has no exception traceback to compare")
        if not self.observe(()).passed:
            raise DiagnosisError("target does not pass alone; no order dependency established")
        original = baseline.selected[:-1]
        kept = minimize(original, lambda items: self.observe(items).matches(fingerprint))
        if not self.observe(kept, fresh=True).matches(fingerprint):
            raise DiagnosisError("confirmation did not reproduce the target")
        deletions = []
        for i, item in enumerate(kept):
            smaller = kept[:i] + kept[i + 1 :]
            trial = self.observe(smaller)
            if trial.matches(fingerprint):
                raise DiagnosisError("single deletion still reproduced; unstable result")
            deletions.append(
                {"removed": item, "passed": trial.passed, "failures": trial.failures}
            )
        # A narrow collection can change import side effects or fixture scopes.
        # Check the actual node-ID invocation before suggesting it.
        original_suite = self.suite
        try:
            self.suite = [*kept, self.victim]
            replay = self.observe(None, fresh=True)
        finally:
            self.suite = original_suite
        if replay.selected != (*kept, self.victim) or not replay.matches(fingerprint):
            raise DiagnosisError("direct node-ID replay changed the failure or test order")
        return {
            "target": self.victim,
            "failure": fingerprint,
            "original": list(original),
            "kept": list(kept),
            "deletions": deletions,
            "processes": self.runs,
            "repeat": self.repeat,
            "replay": ["python", "-m", "pytest", "-q", *kept, self.victim],
        }
