"""Exact costs for a fixed draw-count multiplier on a candidate's point total.

One unresolved call gives a single unweighted win. Weights modify the score
after counting wins. A tied score goes to the earlier distinct statement.
"""

from collections import Counter
from itertools import combinations


def fits(edges, cap):
    """Assign every outstanding unit to an endpoint with a free slot."""
    if not edges:
        return True
    if sum(cap.values()) < len(edges):
        return False
    used = {i: [] for i in cap}

    def place(e, seen):
        for i in e:
            if i in seen:
                continue
            seen.add(i)
            if len(used[i]) < cap[i]:
                used[i].append(e)
                return True
            for k, old in enumerate(used[i]):
                if place(old, seen):
                    used[i][k] = e
                    return True
        return False

    return all(place(e, set()) for e in edges)


def stops(g, w, won, high, remaining):
    """Return (R,G). high and won are unscaled. Index breaks ties.

    A candidate with the largest attainable score can always win. To test its
    group, give the strongest outsider its upper bound and send other
    cross-group wins outside. Only the group's internal calls remain forced.
    The outsider need not itself win if another outsider beats it.
    """
    n = len(g)
    ids = range(n)
    best = max(ids, key=lambda i: (high[i] * w[i], -i))
    lower = won[best] * w[best]
    if all(i == best or lower >= (high[i] * w[i] + int(i < best)) for i in ids):
        return True, True
    outside = [i for i in ids if g[i] != g[best]]
    if not outside:
        return False, True
    t = max(outside, key=lambda i: (high[i] * w[i], -i))
    maximum = w[t] * high[t]
    cap = {i: (maximum - int(i < t)) // w[i] - won[i] for i in ids if g[i] == g[best]}
    if min(cap.values()) < 0:
        return False, True
    if len(cap) == 1:
        return False, False
    edges = [e for e in remaining if e[0] in cap and e[1] in cap for _ in range(2)]
    return False, not fits(edges, cap)


def setup(g, rule):
    n = len(g)
    pairs = tuple(combinations(range(n), 2))
    won = [0] * n
    if rule != "all":
        pairs = tuple((i, j) for i, j in pairs if g[i] != g[j])
        if rule == "split":
            sizes = Counter(g)
            won = [sizes[a] - 1 for a in g]
    high = won.copy()
    for i, j in pairs:
        high[i] += 2
        high[j] += 2
    return pairs, won, high


def evaluate(g, points, w, rule="all", order="source", observer=None):
    """Use no unasked pair outcomes to choose a comparison or a stopping time."""
    pairs, won, high = setup(g, rule)
    n = len(g)
    unknown = set(pairs)
    losses = [0] * n
    priority = order == "cross" or order.startswith("cross_")
    byupper = order in ("upper", "cross_upper")
    adaptive = byupper or order in ("loss", "cross_loss")
    cross = sum(g[i] != g[j] for i, j in pairs)
    first = None
    while True:
        R, G = stops(g, w, won, high, unknown)
        if observer is not None:
            observer(tuple(won), tuple(high), tuple(sorted(unknown)), R, G)
        at = 2 * (len(pairs) - len(unknown))
        if G and first is None:
            first = at
        if R:
            break
        assert unknown
        if adaptive:
            key = (lambda i: -w[i] * high[i]) if byupper else losses.__getitem__
            planned = combinations(sorted(range(n), key=key), 2)
        else:
            planned = pairs
        for a, b in planned:
            if priority and cross and g[a] == g[b]:
                continue
            i, j = (a, b) if a < b else (b, a)
            if (i, j) in unknown:
                break
        else:
            raise AssertionError("no unanswered comparison")
        unknown.remove((i, j))
        cross -= int(g[i] != g[j])
        p = points[i, j]
        won[i] += p
        won[j] += 2 - p
        high[i] -= 2 - p
        high[j] -= p
        losses[i] += 2 - p
        losses[j] += p
    winner = max(range(n), key=lambda i: w[i] * won[i])
    entry = 0 if len(set(g)) == 1 else at
    assert 0 <= first <= entry <= at <= len(pairs) * 2
    return winner, len(pairs) * 2, at, entry, first


def direct(g, points, w, rule):
    score = [0] * len(g)
    for (a, b), x in points.items():
        if rule != "all" and g[a] == g[b]:
            if rule == "omit":
                continue
            x = 1
        score[a] += x
        score[b] += 2 - x
    return max(range(len(g)), key=lambda i: w[i] * score[i])
