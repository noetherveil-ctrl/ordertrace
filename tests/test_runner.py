import json
import subprocess
import sys
from pathlib import Path

import pytest

from ordertrace.cli import main
from ordertrace.runner import DiagnosisError, Observation, Runner

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = "examples/test_fares.py"
VICTIM = f"{EXAMPLE}::test_minimum_fare"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.chdir(ROOT)


def test_real_reduction_and_replay(tmp_path, capsys):
    path = tmp_path / "report.json"
    assert main([VICTIM, EXAMPLE, "--repeat", "1", "--json", str(path)]) == 0
    report = json.loads(path.read_text(encoding="utf-8"))
    assert len(report["original"]) == 8
    assert report["kept"] == [
        f"{EXAMPLE}::test_student_discount",
        f"{EXAMPLE}::test_off_peak_discount",
    ]
    assert all(d["passed"] for d in report["deletions"])
    assert "8 earlier tests -> 2" in capsys.readouterr().out
    cmd = [sys.executable, *report["replay"][1:]]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=30)
    assert result.returncode == 1
    assert "1 failed, 2 passed" in result.stdout
    assert main([VICTIM, EXAMPLE, "--json", str(path)]) == 2
    assert "overwrite" in capsys.readouterr().err


def test_budget_and_missing_target():
    runner = Runner(VICTIM, [EXAMPLE], 1, 1, 30)
    with pytest.raises(DiagnosisError, match="budget"):
        runner.diagnose()
    with pytest.raises(DiagnosisError, match="not collected"):
        Runner("does_not_exist", [EXAMPLE], 1, 1, 30).diagnose()


def test_fails_alone_and_passing_targets(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("test_simple.py").write_text("def test_ok(): pass\ndef test_bad(): assert False\n")
    with pytest.raises(DiagnosisError, match="does not pass alone"):
        Runner("test_simple.py::test_bad", [], 1, 10, 30).diagnose()
    with pytest.raises(DiagnosisError, match="only failure"):
        Runner("test_simple.py::test_ok", [], 1, 10, 30).diagnose()


def test_parametrized_victim_and_setup_error(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("test_a.py").write_text(
        "import pytest\n"
        "state = []\n"
        "def test_set(): state.append(1)\n"
        "@pytest.fixture\n"
        "def value():\n"
        "    assert not state\n"
        "    return 4\n"
        "@pytest.mark.parametrize('n', [4,5])\n"
        "def test_read(value, n): assert value == n\n"
    )
    report = Runner("test_a.py::test_read[4]", [], 1, 8, 30).diagnose()
    assert report["failure"]["phase"] == "setup"
    assert report["kept"] == ["test_a.py::test_set"]


def test_new_failure_location_is_not_a_match():
    f = {"node": VICTIM, "phase": "call", "exception": "ValueError", "line": 10}
    observation = Observation((VICTIM,), "failed", [f])
    assert observation.matches(f)
    for change in ({"line": 11}, {"phase": "setup"}, {"exception": "KeyError"}):
        assert not observation.matches({**f, **change})


def test_unstable_result_is_never_cached(monkeypatch):
    runs = iter([Observation((VICTIM,), "passed", []), Observation((VICTIM,), "skipped", [])])
    runner = Runner(VICTIM, [], 2, 4, 30)
    monkeypatch.setattr(runner, "launch", lambda prefix: next(runs))
    with pytest.raises(DiagnosisError, match="inconsistent"):
        runner.observe(())
    assert not runner.cache


def test_timeout():
    with pytest.raises(DiagnosisError, match="exceeded"):
        Runner(VICTIM, [EXAMPLE], 1, 5, 0.001).launch(None)
