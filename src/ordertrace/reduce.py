"""Order-preserving delta debugging, independent of pytest and subprocesses."""

from collections.abc import Callable
from itertools import pairwise

Sequence = tuple[str, ...]


def minimize(items: Sequence, reproduces: Callable[[Sequence], bool]) -> Sequence:
    """Return a 1-minimal subsequence.

    The caller has already verified that the input reproduces and () does not.
    No monotonicity assumption: removing a cleanup test can *restore* a failure.
    """
    current = items
    parts = 2
    while len(current) > 1:
        size = len(current)
        boundaries = [i * size // parts for i in range(parts + 1)]
        spans = list(pairwise(boundaries))
        # Keeping a single block can discard many irrelevant tests at once.
        for start, stop in spans:
            chunk = current[start:stop]
            if reproduces(chunk):
                current = chunk
                parts = 2
                break
        else:
            # Causes can be far apart. Try removing a block instead.
            for start, stop in spans:
                complement = current[:start] + current[stop:]
                if reproduces(complement):
                    current = complement
                    parts = max(2, parts - 1)
                    break
            else:
                if parts == size:
                    return current
                parts = min(size, 2 * parts)
    return current
