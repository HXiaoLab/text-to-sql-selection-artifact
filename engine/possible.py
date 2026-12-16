"""Exact Copeland champions for any observed subset of directed prompts.

Each unobserved orientation gives one win to either endpoint. A tied total
is broken by the smaller original index. Input order can be asynchronous.
"""

from functools import lru_cache


@lru_cache(None)
def _subsets(n):
    return [tuple(i for i in range(n) if mask & (1 << i)) for mask in range(1 << n)]


def feasible(n, wins, pending):
    """Return feasible winners in source order.

    wins[i] counts known wins, including both directions if returned.
    pending is an iterable of (i, j) with one entry for every unread
    direction, including in-flight calls. Endpoints can be in either order.
    Duplicates represent distinct unobserved prompts for the same pair.
    """
    if n < 1 or len(wins) != n:
        raise ValueError("Expected one win count per source candidate")
    degree = [0] * n
    inside = [0] * (1 << n)
    for i, j in pending:
        if not (0 <= i < n and 0 <= j < n and i != j):
            raise ValueError("Invalid pair of source indices")
        degree[i] += 1
        degree[j] += 1
        inside[(1 << i) | (1 << j)] += 1
    # Subset zeta transform to count all unread edges internal to each set.
    for i in range(n):
        bit = 1 << i
        for mask in range(1 << n):
            if mask & bit:
                inside[mask] += inside[mask ^ bit]
    winners = []
    members = _subsets(n)
    for t in range(n):
        # A feasible champion can also win every unread incident match.
        high = wins[t] + degree[t]
        capacity = [high - wins[i] - int(i < t) for i in range(n)]
        if min(capacity) < 0:
            continue
        # The remaining matches must fit in the endpoint win capacities.
        # Capacitated Hall: every set must fit all matches internal to it.
        if all(
            need <= sum(capacity[i] for i in members[mask])
            for mask, need in enumerate(inside)
            if need and not (mask & (1 << t))
        ):
            winners.append(t)
    if not winners:
        raise ValueError("No feasible champion")
    return tuple(winners)
