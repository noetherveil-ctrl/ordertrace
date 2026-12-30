# Ordertrace

`test_minimum_fare` passes on its own. Run the whole file and it fails.

My first guess in that situation is usually the test right above it. In the
[example here](examples/test_fares.py) that test just formats a receipt. The
two that matter are several lines apart, and running either of them before
the failing test works fine.

Ordertrace runs smaller slices of a pytest suite until it has a short command
that still fails in the same place.

## A broken test you can try

Use a virtual environment with Python 3.11 or newer. From the repository root, run

```sh
python -m pip install .
python -m pytest -q examples/test_fares.py::test_minimum_fare
ordertrace examples/test_fares.py::test_minimum_fare examples
```

The first pytest run should pass. Here's what Ordertrace found.

```text
8 earlier tests -> 2 needed for this replay
builtins.AssertionError at examples/test_fares.py:36 (call)

Without examples/test_fares.py::test_student_discount: passes
Without examples/test_fares.py::test_off_peak_discount: passes
```

Try the [reduced run](examples/reduction.json) yourself. This command is supposed to fail.

```sh
python -m pytest -q examples/test_fares.py::test_student_discount examples/test_fares.py::test_off_peak_discount examples/test_fares.py::test_minimum_fare
```

Both tests leave a flag on in a shared dictionary. The base fare is 4.
Each discount subtracts 1, so the minimum of 3 holds until both flags are on.
I'd use pytest's `monkeypatch.setitem` in each test so the change is undone
afterwards.

## On another project

Install Ordertrace in the project's test environment. Run it from the pytest
root. Copy the full failing node ID from `python -m pytest --collect-only -q`,
including any parameter in brackets. Pass the paths that normally trigger
the failure after the ID.

```sh
ordertrace 'tests/test_orders.py::test_total[eur]' tests --budget 80 --json report.json
```

Only run this on a suite you trust and can safely repeat. Each trial starts a
fresh interpreter. Files, databases and network calls can still affect the
next trial. Use a disposable test database if your suite changes one.

## What the result means

- [The probe](src/ordertrace/probe.py) records the collection order and stops
  the selection at the target. The target must be the only failure in that
  prefix and must pass on its own.
- [The reducer](src/ordertrace/reduce.py) tries blocks and their complements
  without shuffling the tests. A match needs the same test, phase, exception
  type, file and line. Two assertions on the same line can still look alike.
- [The runner](src/ordertrace/runner.py) checks each candidate twice by default,
  caches consistent outcomes and verifies the final list by collecting just
  those node IDs. The JSON includes a check for every single deletion.

The result is **1-minimal**. Removing any one remaining test breaks this
reproduction. A different, shorter combination may exist. The example took
32 pytest processes. The default limits are 100 processes and 60 seconds per
process. Adjust them with `--budget`, `--timeout` and `--repeat`.

This is for serial pytest runs. Turn off parallel workers, reruns and random
ordering first. Different outcomes across repeats stop the search. Two matching
runs still can't rule out a flaky test.

## Tests

```sh
uv sync --locked
uv run pytest
```

The regular test run excludes the intentionally failing example. Integration
tests launch it in subprocesses and check the replay's exit code.

I also [checked the reducer](tests/test_reduce.py) against every failure pattern
for four earlier tests. There are 16 ordered subsets if you keep the original
order. The empty one passes and the full one fails, leaving 14 free outcomes.
That's 16,384 ways to decide which runs fail, including cases where a cleanup
test hides the bug. Each time I check that the result still fails and that
deleting any one item stops it from failing.
