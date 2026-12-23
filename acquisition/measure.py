"""One matched live serial prefix per arm. No labels or completed matrix at dispatch."""

import math
import random
from collections import Counter
from hashlib import sha256
from itertools import combinations
from time import perf_counter_ns as clock

from score_frequency import direct, evaluate

# The original rotation included other controls. Empty positions preserve its permutation.
ARMS = {
    "dpc": ("rep", "upper", None, "source", None),
    "ops": ("rep", "upper", None, None, None, None),
    "fresh": ("rep", "upper", None, "cop", "batch", None),
}


def seed(*k):
    return int.from_bytes(
        sha256("|".join(map(str, ("front21-v1", *k))).encode()).digest()[:8], "big"
    )


def decision(g, draw, identity, rep):
    # Same realization for all endpoints. Representatives are drawn uniformly from
    # eligible draws, so multiple occurrences of a candidate count separately.
    rng = random.Random(seed(identity, rep, "draws"))
    labels = list(dict.fromkeys(g))
    chosen = sorted(rng.choice([i for i in draw if g[i] == v]) for v in labels)
    rng.shuffle(labels)
    return chosen, labels


def ordering(panel, identity, rep):
    arms = list(ARMS[panel])
    random.Random(seed(identity, "arms")).shuffle(arms)
    k = rep % len(arms)
    return [a for a in arms[k:] + arms[:k] if a is not None]


def weight(g, draw):
    freq = Counter(g[i] for i in draw)
    return tuple(freq[x] for x in g)


def representative(g, draw, oracle, chosen):
    labels = chosen
    pairs = list(combinations(chosen, 2))
    freq = Counter(g[i] for i in draw)

    def node(i):
        return i

    def rank(i, v):
        return v * freq[g[i]], freq[g[i]], -i

    def pick(i):
        return i

    unit = 2
    remaining = Counter(node(i) for e in pairs for i in e)
    won = Counter()
    for pair in [*pairs, None]:
        best = max(labels, key=lambda i: rank(i, won[i]))
        if all(
            i == best or rank(best, won[best]) > rank(i, won[i] + unit * remaining[i])
            for i in labels
        ):
            return pick(best)
        assert pair is not None
        a, b = pair
        i, j = node(a), node(b)
        remaining[i] -= 1
        remaining[j] -= 1
        x = oracle[pair]
        won[i] += x
        won[j] += 2 - x
    raise AssertionError("unresolved after all comparisons")


class Oracle:
    def __init__(self, render, predict):
        self.render = render
        self.predict = predict
        self.trace = []
        self.chunks = []
        self.prep = 0
        self.forward = 0
        self.padded = 0
        self.tokens = 0
        self.ties = 0

    def ask(self, edges):
        if not edges:
            return {}
        t0 = clock()
        seqs = [s for i, j in edges for s in self.render(i, j)]
        t1 = clock()
        margin, chunks = self.predict(seqs)
        t2 = clock()
        self.prep += t1 - t0
        self.forward += t2 - t1
        assert len(margin) == len(seqs) == 2 * len(edges) and all(map(math.isfinite, margin))
        self.tokens += sum(map(len, seqs))
        self.ties += sum(k == 0 for k in margin)
        self.chunks += chunks
        cursor = 0
        for n in chunks:
            self.padded += n * max(map(len, seqs[cursor : cursor + n]))
            cursor += n
        assert cursor == len(seqs)
        result = {}
        for (i, j), a, b in zip(edges, margin[::2], margin[1::2], strict=True):
            x = int(a >= 0) + int(b < 0)
            self.trace.append([i, j, x])
            result[i, j] = x
        return result

    def __getitem__(self, e):
        return self.ask([e])[e]


def timed(g, draw, identity, rep, arm, render, predict):
    """Only a synchronous oracle can be passed here. Each .tolist() waits for the GPU."""
    assert g
    oracle = Oracle(render, predict)
    g_ns = None

    def first(_won, _high, _remaining, R, G):
        nonlocal g_ns
        if G and not R and g_ns is None:
            g_ns = clock() - t

    t = clock()
    if arm == "batch":
        pairs = [(i, j) for i, j in combinations(range(len(g)), 2) if g[i] != g[j]]
        w = weight(g, draw)
        points = oracle.ask(pairs)
        points.update({(i, j): 1 for i, j in combinations(range(len(g)), 2) if g[i] == g[j]})
        selected = direct(g, points, w, "split")
        r = c = 2 * len(pairs)
    elif arm == "rep":
        chosen, _ = decision(g, draw, identity, rep)
        selected = representative(g, draw, oracle, chosen)
        r = c = 2 * len(oracle.trace)
    else:
        assert arm in ("upper", "source", "cop")
        rule = "all" if arm == "cop" else "split"
        w = (1,) * len(g) if arm == "cop" else weight(g, draw)
        order = {"cop": "loss"}.get(arm, arm)
        selected, _, r, _, c = evaluate(g, oracle, w, rule, order, first)
    r_ns = clock() - t
    if g_ns is None:
        g_ns = r_ns
    assert r == len(oracle.trace) * 2 and 0 <= c <= r and 0 <= g_ns <= r_ns
    assert (g_ns == r_ns) == (c == r)
    if arm != "batch":
        assert all(z == 2 for z in oracle.chunks)
    return dict(
        arm=arm,
        rep=rep,
        sql=selected,
        R=r,
        G=c,
        r_ns=r_ns,
        g_ns=g_ns,
        prep_ns=oracle.prep,
        forward_ns=oracle.forward,
        batches=len(oracle.chunks),
        padded=oracle.padded,
        tokens=oracle.tokens,
        ties=oracle.ties,
        trace=oracle.trace,
    )


def exhaustive(g, draw, points, identity, rep, arm):
    chosen, priority = decision(g, draw, identity, rep)
    if arm == "rep":
        wins = Counter()
        f = Counter(g[i] for i in draw)
        for i, j in combinations(chosen, 2):
            wins[i] += points[i, j]
            wins[j] += 2 - points[i, j]
        return max(chosen, key=lambda i: (wins[i] * f[g[i]], f[g[i]], -i))
    return direct(
        g,
        points,
        (1,) * len(g) if arm == "cop" else weight(g, draw),
        "all" if arm == "cop" else "split",
    )


def complete(g, draw, identity, passes, render, predict):
    # First serial observation wins for a frozen completion. Static never supplies
    # evidence to a serial arm. Fill unused comparisons after all clocks stop.
    matrix = {}
    for d in passes:
        if d["arm"] != "batch":
            for i, j, x in d["trace"]:
                matrix.setdefault((i, j), x)
    oracle = Oracle(render, predict)
    for e in combinations(range(len(g)), 2):
        if e not in matrix:
            matrix[e] = oracle[e]
    digits = "".join(str(matrix[e]) for e in combinations(range(len(g)), 2))
    for d in passes:
        local = matrix.copy()
        local.update({(i, j): x for i, j, x in d["trace"]})
        assert len(d["trace"]) == len({(i, j) for i, j, x in d["trace"]})
        assert exhaustive(g, draw, local, identity, d["rep"], d["arm"]) == d["sql"]
    return digits, len(oracle.trace) * 2
