"""Run from the artifact root with python engine/test_controls.py.

Only exhaustive, tiny correctness fixtures live here. No fixture enters an
empirical summary. Tests use neither BIRD labels nor manuscript outputs.
"""

import random
from collections import Counter
from functools import lru_cache
from itertools import combinations, product

from orders import Prefix, beretta, flatten, paid
from rules import decide


def partitions(n, current=(0,)):
    if len(current) == n:
        yield current
    else:
        for value in range(max(current) + 2):
            yield from partitions(n, current + (value,))


def outcomes(edges, k):
    """Enumerate counts, since order within a pair cannot change the final score."""
    for counts in product(range(k + 1), repeat=len(edges)):
        yield tuple((i,) * v + (j,) * (k - v) for (i, j), v in zip(edges, counts))


@lru_cache(maxsize=100000)
def brute(n, k, labels, ids, trace, split=False, freq=()):
    """Independently enumerate every completion of the unpaid edges."""
    known = dict(trace)
    remaining = [
        e
        for e in combinations(ids, 2)
        if e not in known and (not labels or labels[e[0]] != labels[e[1]])
    ]
    points = Counter(x for votes in known.values() for x in votes)
    if split:
        for i, j in combinations(ids, 2):
            if labels[i] == labels[j]:
                points.update((i, j))
    all_winners = set()
    for rest in outcomes(remaining, k):
        current = points.copy()
        for pair in rest:
            current.update(pair)

        def score(i, current=current):
            scale = freq[labels[i]] if freq else 1
            return (scale * current[i], scale, -i)

        all_winners.add(max(ids, key=score))
    return frozenset(all_winners)


def test():
    cases = Counter()
    rng = random.Random(161203)
    for n, k in product(range(1, 5), (1, 2)):
        all_ids = tuple(range(n))
        edges = list(combinations(all_ids, 2))
        for votes in outcomes(edges, k):
            (ref,) = brute(n, k, (), all_ids, tuple(zip(edges, votes)))
            path = list(range(len(edges)))
            rng.shuffle(path)
            for swap, width in [(False, 1), (True, 1)] + (
                [(False, 2), (False, 4)] if k == 1 else []
            ):
                calls = []

                def lookup(e, calls=calls, votes=votes):
                    assert e not in calls
                    calls.append(e)
                    return votes[e]

                got, batches = beretta(n, k, lookup, batch=width, swap=swap)
                assert got == ref and flatten(batches) == calls
                assert all(1 <= len(b) <= width for b in batches)
                assert paid(batches, len(calls)) == (len(calls), len(batches))
                cases["thresholds"] += 1
            known = tuple((edges[j], votes[j]) for j in path)
            possible = [brute(n, k, (), all_ids, known[:i]) for i in range(len(path) + 1)]
            earliest = next(i for i, z in enumerate(possible) if len(z) == 1)
            for g in partitions(n):
                same = next(i for i, z in enumerate(possible) if len({g[w] for w in z}) == 1)
                assert Prefix(g, votes, k).first(path) == (earliest * k, same * k)
                cases["prefixes"] += 1
                data = dict(zip(edges, votes))
                proxies = tuple(g.index(h) for h in range(max(g) + 1))
                weights = tuple(g.count(h) for h in range(max(g) + 1))
                settings = [(all_ids, False, ()), (proxies, False, weights)]
                if k == 2:
                    settings.append((all_ids, True, ()))
                for ids, split, freq in settings:
                    picked, cost, r, s = decide(
                        ids, g, data, k, frequency=freq or None, split=split
                    )
                    paid_edges = tuple(
                        (e, data[e]) for e in combinations(ids, 2) if g[e[0]] != g[e[1]]
                    )
                    expected = [
                        brute(n, k, g, ids, paid_edges[:i], split, freq)
                        for i in range(len(paid_edges) + 1)
                    ]
                    assert expected[-1] == {picked} and cost == k * len(paid_edges)
                    assert r == k * next(i for i, z in enumerate(expected) if len(z) == 1)
                    assert s == k * next(
                        i for i, z in enumerate(expected) if len({g[w] for w in z}) == 1
                    )
                    cases["other_rules"] += 1
    # Exercise the parallel elimination loop, entered only above six survivors.
    for n in (7, 8):
        weights = (1, 2, 4)
        edges = list(combinations(range(n), 2))
        for outcomes_one in product((0, 1), repeat=4):
            votes = [(e[outcomes_one[i % 4]],) for i, e in enumerate(edges)]
            expected = max(range(n), key=Counter(v[0] for v in votes).__getitem__)
            for w in weights:
                result, batches = beretta(n, 1, votes.__getitem__, batch=w)
                assert result == expected and all(1 <= len(b) <= w for b in batches)
                assert len(flatten(batches)) == len(set(flatten(batches)))
                cases["large_fixtures"] += 1
    print(dict(cases))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Use assertions.")
    test()
