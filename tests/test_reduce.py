import itertools
import random

import pytest

from ordertrace.reduce import minimize


def test_removes_a_blocker_and_keeps_order():
    def fails(prefix):
        return "seed" in prefix and "mutate" in prefix and "reset" not in prefix

    original = ("x", "seed", "unused", "mutate", "z")
    assert minimize(original, fails) == ("seed", "mutate")


@pytest.mark.parametrize("size", [1, 2, 3, 5, 11, 30, 100])
def test_arbitrary_interactions(size):
    rng = random.Random(size)
    original = tuple(str(i) for i in range(size))
    for _ in range(20):
        must_keep = set(rng.sample(original, rng.randint(1, size)))
        assert set(minimize(original, must_keep.issubset)) == must_keep


def test_every_possible_failure_pattern_on_four_items():
    # The empty run passes and the full run fails. That leaves 14 outcomes
    # to vary freely, including cases where one test undoes another.
    original = ("a", "b", "c", "d")
    optional = [c for n in range(1, 4) for c in itertools.combinations(original, n)]
    for bits in itertools.product([False, True], repeat=len(optional)):
        failures = {original} | {s for s, yes in zip(optional, bits, strict=True) if yes}
        chosen = minimize(original, failures.__contains__)
        assert chosen in failures
        assert chosen == tuple(node for node in original if node in chosen)
        assert all(chosen[:i] + chosen[i + 1 :] not in failures for i in range(len(chosen)))
