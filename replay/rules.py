"""Pairwise rules, the stopping tests, and an independent exhaustive score."""

from collections import Counter
from functools import lru_cache
from itertools import combinations, product
from math import prod


def multiplier(g, draw):
    own = Counter(draw)
    count = Counter(g[i] for i in draw)
    distinct = Counter(g)
    assert list(own) == list(range(len(g)))
    return dict(
        unit=(1,) * len(g),
        copies=tuple(own[i] for i in range(len(g))),
        distinct=tuple(distinct[z] for z in g),
        draws=tuple(count[z] for z in g),
    )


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
    history = {} if callable(order) else None
    priority = order == "cross" or order == "cross_loss"
    byupper = order == "upper"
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
        if history is not None:
            edge = order(tuple(sorted(unknown)), history.copy())
            if edge not in unknown:
                raise ValueError("The order must return one of the remaining pairs")
            planned = (edge,)
        elif adaptive:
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
        if history is not None:
            history[i, j] = p
        won[i] += p
        won[j] += 2 - p
        high[i] -= 2 - p
        high[j] -= p
        losses[i] += 2 - p
        losses[j] += p
    winner = max(range(n), key=lambda i: w[i] * won[i])
    assert 0 <= first <= at <= len(pairs) * 2
    return winner, len(pairs) * 2, at, first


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


def fixed_methods(g, draw, points, ex):
    """Exact expectation over representatives and Grouped tie orders.

    Each value is expected EX, full calls, calls to either stop.
    """
    labels = list(dict.fromkeys(g))
    sizes = Counter(g)
    freq = Counter(g[i] for i in draw)
    assert len(labels) >= 1
    vote = g.index(max(labels, key=freq.__getitem__))
    res = {"vote": (ex[vote], 0, 0)}
    mass = prod(freq.values())
    options = [Counter(i for i in draw if g[i] == group) for group in labels]
    acc = cost = total = 0
    for assignment in product(*(t.items() for t in options)):
        chosen = sorted(i for i, _ in assignment)
        p = prod(x for _, x in assignment)
        total += p
        pairs = tuple(combinations(chosen, 2))
        high = {i: 2 * (len(chosen) - 1) for i in chosen}
        won = Counter()

        def key(i, v):
            return (v * freq[g[i]], freq[g[i]], -i)

        stop = None
        for k, e in enumerate(pairs + (None,)):
            if stop is None:
                a = max(chosen, key=lambda i: key(i, won[i]))
                if all(i == a or key(a, won[a]) > key(i, high[i]) for i in chosen):
                    stop = 2 * k
                    fixed = a
            if e:
                i, j = e
                x = points[e]
                won[i] += x
                won[j] += 2 - x
                high[i] -= 2 - x
                high[j] -= x
        a = max(chosen, key=lambda i: key(i, won[i]))
        assert stop is not None and a == fixed and high == dict((i, won[i]) for i in chosen)
        acc += p * ex[a]
        cost += p * stop
    assert total == mass
    res["weighted"] = (acc / mass, len(labels) * (len(labels) - 1), cost / mass)

    # Under the uniformly permuted group priority, a tied group precedes
    # each of its b rivals with probability 1/(1+b).
    edges = [(i, j) for i, j in points if g[i] != g[j]]
    remaining = Counter(g[i] for e in edges for i in e)
    wins = Counter()
    wait = 0.0
    for i, j in edges:
        top = max((wins[h], sizes[h]) for h in labels)
        upper = [(wins[h] + remaining[h], sizes[h]) for h in labels]
        settled = 0.0
        for k, h in enumerate(labels):
            low = wins[h], sizes[h]
            if low != top:
                continue
            highest = max((u for l, u in enumerate(upper) if l != k), default=(-1, 0))
            if low >= highest:
                settled += 1 / (1 + sum(u == low for l, u in enumerate(upper) if l != k))
        assert -1e-8 <= settled <= 1 + 1e-8
        wait += 2 * max(0, 1 - settled)
        p = points[i, j]
        remaining[g[i]] -= 1
        remaining[g[j]] -= 1
        if p != 1:
            wins[g[i] if p == 2 else g[j]] += 1
    best = max((wins[h], sizes[h]) for h in labels)
    finalists = [g.index(h) for h in labels if (wins[h], sizes[h]) == best]
    res["grouped"] = (
        sum(ex[i] for i in finalists) / len(finalists),
        len(edges) * 2,
        wait,
    )
    return res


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
