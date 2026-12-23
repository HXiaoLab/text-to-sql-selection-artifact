"""Enumerate completions to check both stops, including the tie rule."""

from itertools import combinations, product

from .rules import multiplier, stops


def brute(g, w, won, rest):
    can = set()
    for awards in product(range(3), repeat=len(rest)):
        score = won.copy()
        for (a, b), x in zip(rest, awards, strict=True):
            score[a] += x
            score[b] += 2 - x
        can.add(max(range(len(g)), key=lambda i: w[i] * score[i]))
    return can


def hall(w, won, high, rest):
    # Test every potential SQL winner, without selecting a group or an outsider.
    possible = set()
    n = len(w)
    for i in range(n):
        bound = w[i] * high[i]
        others = [j for j in range(n) if i != j]
        slots = {j: (bound - int(j < i)) // w[j] - won[j] for j in others}
        if any(v < 0 for v in slots.values()):
            continue
        for k in range(2, n):
            bad = False
            for subset in combinations(others, k):
                demand = 2 * sum(a in subset and b in subset for a, b in rest)
                if demand > sum(slots[j] for j in subset):
                    bad = True
                    break
            if bad:
                break
        else:
            possible.add(i)
    assert possible
    return possible


def groups(n, partial=()):
    k = len(partial)
    if n == k:
        yield partial
    else:
        for gi in sorted(set(partial) | {k}):
            yield from groups(n, (*partial, gi))


def check_stops(g, w, won, high, rest, small):
    can = hall(w, won, high, rest)
    if small:
        assert can == brute(g, w, won, rest)
    expected = len(can) == 1, len({g[i] for i in can}) == 1
    got = stops(g, w, won, high, rest)
    assert got == expected, (g, w, won, high, rest, expected, got)


def states(n):
    pairs = list(combinations(range(n), 2))
    for entry in product((-1, 0, 1, 2), repeat=len(pairs)):
        rest = []
        won = [0] * n
        high = [0] * n
        for e, p in zip(pairs, entry, strict=True):
            a, b = e
            if p < 0:
                rest.append(e)
                high[a] += 2
                high[b] += 2
            else:
                won[a] += p
                won[b] += 2 - p
        yield won, [x + y for x, y in zip(won, high, strict=True)], rest


def check():
    count = 0
    for n in range(1, 5):
        for g in groups(n):
            draws = list(range(n)) + [0, 0, n - 1]
            for w in sorted(set(multiplier(g, draws).values())):
                for won, high, rest in states(n):
                    check_stops(g, w, won, high, rest, True)
                    count += 1
    return count
