"""Loaded with -p only inside a trial process."""

import json
import os
from pathlib import Path

import pytest


def pytest_configure(config):
    request = os.environ.pop("ORDERTRACE_REQUEST", None)
    if request:
        opts = json.loads(Path(request).read_text(encoding="utf-8"))
        config.pluginmanager.register(Probe(**opts), "ordertrace-probe")


class Probe:
    def __init__(self, victim, prefix, output):
        self.victim = victim
        self.prefix = prefix
        self.output = Path(output)
        self.selected = []
        self.started = []
        self.failures = []
        self.outcome = None
        self.error = None

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_collection_modifyitems(self, config, items):
        yield
        by_id = {item.nodeid: item for item in items}
        if len(by_id) != len(items):
            self.error = "duplicate node IDs; check the collection paths"
        elif self.victim not in by_id:
            self.error = f"target was not collected: {self.victim}"
        elif self.prefix is None:
            self.selected = list(by_id)[: list(by_id).index(self.victim) + 1]
        else:
            self.selected = [*self.prefix, self.victim]
            if not all(node in by_id for node in self.selected):
                self.error = "collection changed between runs"
        if self.error:
            items[:] = []
            return
        keep = set(self.selected)
        removed = [item for item in items if item.nodeid not in keep]
        items[:] = [by_id[node] for node in self.selected]
        config.hook.pytest_deselected(items=removed)

    def pytest_runtest_logstart(self, nodeid):
        self.started.append(nodeid)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_makereport(self, item, call):
        report = yield
        if item.nodeid == self.victim and report.when == "call":
            self.outcome = report.outcome
        if report.failed:
            fingerprint = {"node": item.nodeid, "phase": report.when}
            if call.excinfo is not None:
                ex = call.excinfo
                frame = ex.traceback[-1]
                path = Path(str(frame.path))
                try:
                    location = path.resolve().relative_to(item.config.rootpath).as_posix()
                except ValueError:
                    location = path.name
                fingerprint.update(
                    exception=f"{ex.type.__module__}.{ex.type.__qualname__}",
                    file=location,
                    line=frame.lineno + 1,
                )
            self.failures.append(fingerprint)
        return report

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session, exitstatus):
        if not self.error and self.selected != self.started:
            self.error = (
                "test execution differed from selection; disable parallelism and retries"
            )
        result = {
            "error": self.error,
            "selected": self.selected,
            "failures": self.failures,
            "outcome": self.outcome,
        }
        self.output.write_text(json.dumps(result), encoding="utf-8")
