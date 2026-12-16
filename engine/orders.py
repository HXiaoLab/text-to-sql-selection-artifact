"""Pair schedules on a common recorded tournament. See COMPARISONS.md.

The scheduling functions consume only requested edges. The independent prefix
checker uses a ceiling test for R and a capacity test restricted to one group
for G. It is checked against the original all-candidate test.
"""

from collections import Counter
from functools import lru_cache
from hashlib import sha256
from itertools import combinations
from random import Random

import numpy as np
import pandas as pd
from files import wins, writecsv
from replay import _edges, _matrix, _winner

TRIALS = 64
JUDGES = ("q7", "q14", "q32", "phi")


def beretta(n, k, lookup, *, swap=False, batch=1, stats=None):
    """Beretta et al., TKDE 2023. Algorithms 1/2 with memoization (4.4).

    A phase starts over, including logical replays of prior matches. Only
    newly required arcs consume calls. For k=2 multiply losses and the
    threshold by two, so no floating point arithmetic is needed (5.2).
    """
    if batch not in (1, 2, 4) or batch > 1 and (swap or k != 1):
        raise ValueError("use binary outcomes and source order for parallel tournaments")
    edges = _edges(n)
    index = {e: i for i, e in enumerate(edges)}
    seen, dispatch = {}, []

    def play(ids):
        fresh = [e for e in ids if e not in seen]
        if fresh:
            dispatch.append(tuple(fresh))
            for e in fresh:
                seen[e] = lookup(e)

    alpha = 1
    fresh_elimination = fresh_verification = visits = 0
    while True:
        alive = list(range(n))
        used = set()
        loss = [0] * n
        limit = k * alpha
        width = batch
        while len(alive) > (2 if batch == 1 else 6) * alpha:
            if batch > 1:
                while len(alive) < 2 * width + 2 * alpha:
                    width //= 2
                assert width > 0
            # BuildBatch tentatively gives both endpoints a loss.
            temp = loss.copy()
            ids = []
            for u, v in combinations(alive, 2):
                e = index[min(u, v), max(u, v)]
                if e in used or temp[u] >= limit or temp[v] >= limit:
                    continue
                ids.append(e)
                used.add(e)
                temp[u] += k
                temp[v] += k
                if len(ids) == width:
                    break
            assert len(ids) == width
            visits += len(ids)
            fresh_elimination += sum(e not in seen for e in ids)
            play(ids)
            for e in ids:
                u, v = edges[e]
                for winner in seen[e]:
                    loss[u + v - winner] += 1
                for player in (u, v):
                    if loss[player] >= limit:
                        if swap:
                            i = alive.index(player)
                            alive[i] = alive[-1]
                            alive.pop()
                        else:
                            alive.remove(player)
        # Full degrees in the original tournament, not in the induced subgraph.
        remaining = [
            e for e, (u, v) in enumerate(edges) if e not in seen and (u in alive or v in alive)
        ]
        fresh_verification += len(remaining)
        visits += sum(u in alive or v in alive for u, v in edges)
        for start in range(0, len(remaining), batch):
            play(remaining[start : start + batch])
        points = Counter(v for vote in seen.values() for v in vote)
        champion = max(alive, key=lambda u: (points[u], -u))
        if k * (n - 1) - points[champion] < limit:
            if stats is not None:
                assert fresh_elimination + fresh_verification == len(seen)
                stats.update(
                    threshold=alpha,
                    survivors=len(alive),
                    elimination=k * fresh_elimination,
                    verification=k * fresh_verification,
                    cached=k * (visits - len(seen)),
                    last_check=k * len(remaining),
                )
            return champion, dispatch
        alpha *= 2
        assert alpha < 2 * n


@lru_cache(maxsize=5000)
def _groups(labels):
    """List subsets of a single group and the internal-edge bit set of each."""
    groups = {}
    n = len(labels)
    lookup = {e: (1 << i) for i, e in enumerate(_edges(n))}
    for label in dict.fromkeys(labels):
        members = tuple(i for i, g in enumerate(labels) if g == label)
        others = tuple(i for i, g in enumerate(labels) if g != label)
        sets = []
        for size in range(2, len(members) + 1):
            for part in combinations(members, size):
                sets.append((part, sum(lookup[e] for e in combinations(part, 2))))
        groups[label] = members, others, sets
    return tuple(groups[g] for g in labels)


def _group_fixed(group, low, high, unseen, k, n):
    """Can an outsider beat the group with the highest ceiling?

    Give every remaining cross-group point to outsiders, with the best
    outsider taking all its own wins. Only internal points in this group
    are forced. The group is certain if any subset cannot fit those points.
    """
    members, others, subsets = group
    best = max(high[i] for i in others)
    if any(low[i] > best for i in members):
        return True
    for part, mask in subsets:
        need = (unseen & mask).bit_count() * k
        if need and sum((best - low[i]) // n for i in part) < need:
            return True
    return False


class Prefix:
    """Only a recorded prefix enters a check. Higher numbers win, then earlier SQL."""

    def __init__(self, labels, votes, k):
        self.n = n = len(labels)
        self.k = k
        self.groups = _groups(labels)
        self.count = len(set(labels))
        self.records = []
        for e, ((i, j), pair) in enumerate(zip(_edges(n), votes, strict=True)):
            a = pair.count(i)
            self.records.append((i, j, n * a, n * (k - a), 1 << e))
        self.ceiling = [k * (n - 1) * n - i for i in range(n)]

    def first(self, order):
        n, k = self.n, self.k
        if n == 1:
            return 0, 0
        # Scores are encoded as n * wins - source rank to include tie priority.
        low = list(range(0, -n, -1))
        high = self.ceiling.copy()
        unseen = (1 << len(self.records)) - 1
        g = 0 if self.count == 1 else None
        for pos, e in enumerate(order, 1):
            i, j, ai, aj, bit = self.records[e]
            low[i] += ai
            low[j] += aj
            high[i] -= aj
            high[j] -= ai
            unseen ^= bit
            top = max(high)
            t = high.index(top)
            high[t] = -n
            second = max(high)
            high[t] = top
            if low[t] > second:
                return k * pos, k * pos if g is None else g
            if (
                g is None
                and self.count < n
                and len(self.groups[t][0]) > 1
                and _group_fixed(self.groups[t], low, high, unseen, k, n)
            ):
                g = k * pos
        raise AssertionError("order exhausted without a winning SQL")


def batch_losses(n, lookup, size):
    remaining = set(range(len(_edges(n))))
    loss = [0] * n
    batches = []
    while remaining:
        rank = [(loss[i], i) for i in range(n)]
        chosen = sorted(remaining, key=lambda e: sorted(rank[i] for i in _edges(n)[e]))[:size]
        remaining.difference_update(chosen)
        batches.append(tuple(chosen))
        for e in chosen:
            i, j = _edges(n)[e]
            loss[i + j - lookup(e)[0]] += 1
    return batches


def flatten(dispatch):
    return [e for chunk in dispatch for e in chunk]


def paid(dispatch, limit):
    if not limit:
        return 0, 0
    used = 0
    for b, edges in enumerate(dispatch, 1):
        used += len(edges)
        if used >= limit:
            return used, b
    raise AssertionError("insufficient dispatches")


def random_orders(q):
    key = f"paired-orders-v1/{q.panel}/{q.qid}".encode()
    gen = Random(int.from_bytes(sha256(key).digest(), "big"))
    items = list(range(len(q.pairs)))
    return [gen.sample(items, len(items)) for _ in range(TRIALS)]


def orders(q, model, k, randoms):
    draws = len(q.draws)
    labels, two = _matrix(q, wins(q, model), draws)
    n = len(labels)
    votes = tuple(pair[:k] for pair in two)
    judge = votes.__getitem__
    prefix = Prefix(labels, votes, k)
    outcome = _winner(n, votes)
    losses = k * (n - 1) - sum(v.count(outcome) for v in votes)
    row = dict(panel=q.panel, qid=q.qid, model=model, k=k, winner=outcome, defeats=losses)
    row["match_R"], row["match_G"] = prefix.first(range(len(votes)))
    for name, swap in (("beretta", False), ("swap", True)):
        winner, parts = beretta(n, k, judge, swap=swap, stats=None if swap else row)
        seq = flatten(parts)
        assert winner == outcome and len(set(seq)) == len(seq)
        row[name] = k * len(seq)
        row[name + "_R"], row[name + "_G"] = prefix.first(seq)
        assert row[name + "_G"] <= row[name + "_R"] <= row[name] <= k * len(votes)
    if k == 1:
        for width in (2, 4):
            winner, parts = beretta(n, k, judge, batch=width)
            assert winner == outcome
            for name, batches in (("beretta", parts), ("loss", batch_losses(n, judge, width))):
                seq = flatten(batches)
                assert len(set(seq)) == len(seq) and all(0 < len(s) <= width for s in batches)
                a = name + str(width)
                row[a], row[a + "_batches"] = len(seq), len(batches)
                for c, limit in zip("RG", prefix.first(seq)):
                    row[a + "_" + c], row[a + "_" + c + "_batches"] = paid(batches, limit)
            row[f"full{width}_batches"] = (len(votes) + width - 1) // width
    vals = np.asarray([prefix.first(seq) for seq in randoms], dtype=np.int16)
    row["random_R"], row["random_G"] = vals.mean(axis=0)
    return row, vals


def matrix(root):
    a = pd.concat(
        [pd.read_csv(f) for f in sorted((root / "ledgers").glob("matrix-*/*-questions.csv"))]
    )
    a["k"] = np.where(a.prompts == "dual", 2, 1)
    a["main"] = (a.panel.eq("ops") & a.draws.eq(8)) | (a.panel.eq("dpc") & a.old.eq(0))
    a["suite"] = np.select(
        [a.panel.eq("ops") & a.draws.eq(8), a.panel.eq("ops"), a.old.eq(0)],
        ["OmniSQL-8", "OmniSQL-5", "DPC-new"],
        "DPC-original",
    )
    return a


def summarize_orders(t, keys):
    arm = [
        "Full",
        "source_R",
        "source_G",
        "cross_R",
        "cross_G",
        "loss_R",
        "loss_G",
        "cross_loss_R",
        "cross_loss_G",
        "beretta",
        "beretta_R",
        "beretta_G",
        "swap",
        "swap_R",
        "swap_G",
        "random_R",
        "random_G",
    ]
    records = []
    for values, x in t.groupby(keys, sort=True):
        item = dict(zip(keys, values))
        item.update(lists=len(x), databases=x.db.nunique(), **x[arm].sum().to_dict())
        for c in ("R", "G"):
            for comp in ("beretta", "beretta_" + c, "swap_" + c, "random_" + c):
                diff = x["loss_" + c] - x[comp]
                key = "loss_" + c + "_vs_" + comp
                omit = diff.sum() - diff.groupby(x.db).sum()
                item.update(
                    {
                        key + "_more": (diff > 0).sum(),
                        key + "_less": (diff < 0).sum(),
                        key + "_omit_min": omit.min(),
                        key + "_omit_max": omit.max(),
                    }
                )
        records.append(item)
    return records


def switch(q, root):
    x = q.copy()
    x["switch"] = np.where(x.groups == 2, x.cross_loss_G, x.loss_G)
    assert (x.switch <= x.Full).all()
    assert (x[x.groups == 1].switch == 0).all()
    assert (x.loc[x.stratum != "mixed", "switch"] == x.loc[x.stratum != "mixed", "loss_G"]).all()
    rows = []
    for values, s in x.groupby(["suite", "model", "k"]):
        for tag, t in [
            ("all", s),
            ("mixed", s[s.stratum == "mixed"]),
            ("all_success", s[s.all_success == 1]),
        ]:
            item = dict(zip(["suite", "model", "k"], values))
            item.update(
                subset=tag,
                lists=len(t),
                loss=t.loss_G.sum(),
                priority=t.cross_loss_G.sum(),
                switch=t.switch.sum(),
            )
            for other, base in [("loss", t.loss_G), ("priority", t.cross_loss_G)]:
                diff = t.switch - base
                omit = diff.sum() - diff.groupby(t.db).sum()
                item.update(
                    {
                        other + "_more": (diff > 0).sum(),
                        other + "_less": (diff < 0).sum(),
                        other + "_omit_min": omit.min(),
                        other + "_omit_max": omit.max(),
                    }
                )
            rows.append(item)
    writecsv(root / "diagnostics/switch.csv", rows)


def build(root, panels):
    q = matrix(root)
    switch(q, root)
    total = {}
    rows = []
    for panel in ("dpc", "ops"):
        for item in panels[panel].values():
            if item.old:
                continue
            rand = random_orders(item)
            for model in JUDGES:
                for k in (1, 2):
                    key = (panel, model, k)
                    if key not in total:
                        total[key] = np.zeros((TRIALS, 2), dtype=np.int64)
                    row, values = orders(item, model, k, rand)
                    rows.append(row)
                    total[key] += values
        print("  " + panel + " external schedules checked", flush=True)
    main = q[q.main]
    keys = ["panel", "qid", "model", "k", "winner"]
    z = pd.DataFrame(rows).merge(main, on=keys, validate="1:1")
    assert len(z) == len(main) == len(rows) == 15216
    assert (z.source_R == z.match_R).all() and (z.source_G == z.match_G).all()
    assert (z.random_G <= z.random_R).all() and (z.random_R <= z.Full).all()
    z["unbeaten"] = z.defeats == 0
    columns = list(rows[-1]) + [k for k in rows[0] if k not in rows[-1]]
    z[columns].to_csv(root / "diagnostic-rows/orders.csv", index=False)
    group = ["panel", "model", "k"]
    writecsv(root / "diagnostics/orders.csv", summarize_orders(z, group))
    writecsv(root / "diagnostics/champions.csv", summarize_orders(z, group + ["unbeaten"]))
    cols = [
        "Full",
        "elimination",
        "verification",
        "last_check",
        "cached",
        "beretta",
        "beretta_R",
        "beretta_G",
        "loss_R",
        "loss_G",
    ]
    assert (z.elimination + z.verification == z.beretta).all()
    assert (z.threshold * z.k > z.defeats).all()
    z["lists"] = 1
    z["all_pairs"] = (z.Full == z.beretta).astype(int)
    z.groupby(group + ["n", "threshold"])[["lists", "all_pairs"] + cols].sum().to_csv(
        root / "diagnostics/phases.csv"
    )
    batch = [
        s for s in z if s.startswith(("beretta2", "beretta4", "loss2", "loss4", "full2", "full4"))
    ]
    z[z.k == 1].groupby(["panel", "model"])[["Full"] + batch].sum().astype(int).to_csv(
        root / "diagnostics/batches.csv"
    )
    trials = []
    for (panel, model, k), v in sorted(total.items()):
        for j, (r, g) in enumerate(v):
            trials.append(dict(panel=panel, model=model, k=k, trial=j, R=r, G=g))
    writecsv(root / "diagnostics/random.csv", trials)
