"""Independently validate each observed path against the SQL and row stops."""

import random
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from itertools import combinations


def roll(identity, rep, tag):
    k = (
        ("front21-v1", identity, str(rep), tag)
        if rep is not None
        else ("front21-v1", identity, tag)
    )
    return random.Random(int(sha256("|".join(k).encode()).hexdigest()[:16], 16))


def fork(g, d, identity, rep):
    randomizer = roll(identity, rep, "draws")
    labels = list(dict.fromkeys(g))
    picks = []
    for h in labels:
        choices = [i for i in d if g[i] == h]
        picks.append(choices[randomizer.randrange(len(choices))])
    return tuple(sorted(picks))


def weights(g, d):
    return tuple(sum(g[j] == x for j in d) for x in g)


def winners(nodes, won, left, w, rep_tie):
    deg = Counter(x for e in left for x in e)

    def rank(i, a):
        return (a * w[i], w[i] if rep_tie else 0, -i)

    result = []
    for target in nodes:
        hi = rank(target, won[target] + 2 * deg[target])
        if any(rank(j, won[j]) > hi for j in nodes if j != target):
            continue
        others = [j for j in nodes if j != target]
        # The target takes both directed votes on each incident pair.
        # Remaining edges need room among their endpoints. For each subset
        # of rivals count every edge whose two endpoints lie in the subset.
        edges = [e for e in left if target not in e]
        if edges:
            cap = {}
            for j in others:
                v = hi[0] // w[j]
                cap[j] = v - int(rank(j, v) > hi) - won[j]
            relevant = sorted(set(x for e in edges for x in e))
            if any(
                sum(cap[i] for i in sub) < 2 * sum(a in sub and b in sub for a, b in edges)
                for n in range(2, len(relevant) + 1)
                for sub in combinations(relevant, n)
            ):
                continue
        result.append(target)
    assert result
    return result


@lru_cache(45000)
def check_path(g, draw, arm, trace, rep):
    n = len(g)
    w = (1,) * n if arm == "cop" else weights(g, draw)
    if arm == "vote":
        assert not trace
        return 0, 0, w.index(max(w))
    nodes = rep if arm == "rep" else tuple(range(n))
    split = arm in ("source", "upper", "batch")
    won = Counter({i: g.count(g[i]) - 1 for i in nodes}) if split else Counter()
    edges = [(i, j) for i, j in combinations(nodes, 2) if arm in ("cop", "rep") or g[i] != g[j]]
    loss = Counter()
    first = None
    if arm == "batch":
        assert [tuple(z[:2]) for z in trace] == edges
    for t in range(len(trace) + 1):
        if arm != "batch" or t == len(trace):
            left = winners(nodes, won, edges, w, arm == "rep")
            if first is None and len({g[i] for i in left}) == 1:
                first = 2 * t
            assert (len(left) == 1) == (t == len(trace)), (g, draw, arm, trace, t, left)
            if t == len(trace):
                assert first is not None
                return first, 2 * t, left[0]
        i, j, x = trace[t]
        assert x in (0, 1, 2)
        if arm in ("upper", "cop"):
            incident = Counter(k for e in edges for k in e)

            def key(a):
                return (
                    (-(won[a] + 2 * incident[a]) * w[a]) if arm == "upper" else loss[a],
                    a,
                )

            expected = min(edges, key=lambda e: tuple(sorted(map(key, e))))
        else:
            expected = edges[0]
        assert (i, j) == expected
        edges.remove((i, j))
        won[i] += x
        won[j] += 2 - x
        loss[i] += 2 - x
        loss[j] += x
    raise AssertionError


def validate(d):
    g, draw = tuple(d["g"]), tuple(d["draw"])
    assert list(dict.fromkeys(draw)) == list(range(len(g)))
    if not g:
        assert not d["passes"]
        return
    for row in d["passes"]:
        trace = tuple(map(tuple, row["trace"]))
        a = row["arm"]
        representatives = fork(g, draw, d["key"].split("|")[1], row["rep"]) if a == "rep" else ()
        assert check_path(g, draw, a, trace, representatives) == (row["G"], row["R"], row["sql"])
        assert 0 < row["g_ns"] <= row["r_ns"]
        assert (row["G"] == row["R"]) == (row["g_ns"] == row["r_ns"])
