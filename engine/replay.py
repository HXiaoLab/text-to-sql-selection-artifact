"""Counterfactual calls from a frozen matrix. Never reports service latency.

All candidate indexes are zero-based. A group ID is its earliest index.
Both prompt directions are revealed atomically under the dual protocol.
Candidate identity is represented by a SHA-256 digest.
"""

from collections import Counter, defaultdict
from functools import cache, lru_cache
from itertools import combinations

from files import check
from possible import feasible

ORDERS = ("source", "cross", "loss", "cross_loss")
CALLS = tuple(f"{name}_{target}" for name in ORDERS for target in ("R", "G"))
DIRECT = ("direct_Full", "direct_R", "direct_G", "direct_sql_change", "direct_group_change")
# Second minus first. Pair within questions before omitting a database.
CONTRASTS = {
    "fixed_R": ("source_R", "cross_R"),
    "fixed_G": ("source_G", "cross_G"),
    "adaptive_R": ("loss_R", "cross_loss_R"),
    "adaptive_G": ("loss_G", "cross_loss_G"),
    "loss_vs_source_R": ("source_R", "loss_R"),
    "loss_vs_source_G": ("source_G", "loss_G"),
    "loss_vs_cross_G": ("cross_G", "loss_G"),
    "cross_loss_vs_cross_R": ("cross_R", "cross_loss_R"),
    "cross_loss_vs_cross_G": ("cross_G", "cross_loss_G"),
}


@cache
def _edges(n):
    return tuple(combinations(range(n), 2))


def _matrix(q, wins, draws):
    """Recover first-five edges by endpoint, since they need not form a contiguous block."""
    m = len(q.texts)
    if draws not in (5, 8) or not 1 <= m <= 8 or len(q.labels) != m or len(set(q.texts)) != m:
        raise ValueError("expected distinct candidates and one result group per candidate")
    n = q.first5 if draws == 5 else m
    if not 1 <= n <= min(draws, m):
        raise ValueError("invalid prefix")
    pairs = {}
    for p, result in zip(q.pairs, wins, strict=True):
        edge = p["i"], p["j"]
        if (
            edge in pairs
            or len(result) != 2
            or any(type(v) is not int or v not in edge for v in result)
        ):
            raise ValueError("invalid pair, winner or prompt count")
        pairs[edge] = tuple(result)
    if set(pairs) != set(_edges(m)):
        raise ValueError("incomplete pair matrix")
    labels = tuple(q.labels.index(x) for x in q.labels[:n])
    return labels, tuple(pairs[e] for e in _edges(n))


@cache
def _small(n, width):
    """Packed wildcard table for n <= 5, following the released evidence replay.

    Each digit counts wins for the first endpoint, or width+1 if unseen.
    A byte is a bitset of possible winners under fixed tie priority.
    """
    edges = _edges(n)
    base = width + 2
    powers = [base**k for k in range(len(edges))]
    table = bytearray(base ** len(edges))
    scores = [0] * n

    def complete(k, index):
        if k == len(edges):
            table[index] = 1 << scores.index(max(scores))
            return
        i, j = edges[k]
        for s in range(width + 1):
            scores[i] += s
            scores[j] += width - s
            complete(k + 1, index + powers[k] * s)
            scores[i] -= s
            scores[j] -= width - s

    complete(0, 0)
    for step in powers:
        for start in range(0, len(table), step * base):
            for a in range(start, start + step):
                b = table[a] | table[a + step]
                if width == 2:
                    b |= table[a + 2 * step]
                table[a + (width + 1) * step] = b
    return table, powers


@lru_cache(maxsize=32768)
def _larger(n, width, scores, pending):
    """Bounded cache shared by prefix checks on longer lists."""
    return feasible(n, scores, (e for e in pending for _ in range(width)))


def _winner(n, votes):
    counts = Counter(v for pair in votes for v in pair)
    return max(range(n), key=counts.__getitem__)


def _schedule(labels, votes, width, name, trace=None):
    """Only expose outcomes after scheduling. No argument supplies a target winner."""
    n = len(labels)
    scores = [0] * n
    losses = [0] * n
    edges = _edges(n)
    pending = dict.fromkeys(edges)
    indexes = {e: k for k, e in enumerate(edges)}
    state = 0
    if n <= 5:
        table, powers = _small(n, width)
        state = len(table) - 1

    def observe(edge, winners):
        nonlocal state
        i, j = edge
        pending.pop(edge)
        if n <= 5:
            state -= powers[indexes[edge]] * (width + 1 - winners.count(i))
        for v in winners:
            scores[v] += 1
            losses[j if v == i else i] += 1

    if name == "direct":
        # Give each matching endpoint one point and never inspect these calls.
        for edge in edges:
            if labels[edge[0]] == labels[edge[1]]:
                observe(edge, edge)
    use_cross = name in ("cross", "cross_loss")
    use_loss = name in ("loss", "cross_loss")

    def priority(edge):
        i, j = edge
        a = (losses[i] if use_loss else 0, i)
        b = (losses[j] if use_loss else 0, j)
        return use_cross and labels[i] == labels[j], min(a, b), max(a, b)

    g = None
    cost = 0
    while True:
        if n <= 5:
            bits = table[state]
            options = tuple(i for i in range(n) if bits & (1 << i))
        else:
            options = _larger(n, width, tuple(scores), tuple(pending))
        if g is None and len({labels[i] for i in options}) == 1:
            g = cost, options[0]
        if len(options) == 1:
            return (cost, options[0]), g
        edge = min(pending, key=priority)
        if trace is not None:
            trace.append(edge)
        observe(edge, votes[indexes[edge]])
        cost += width


def _costs(row, name, labels, width, votes, winner):
    trace = []
    (r, ri), (g, gi) = _schedule(labels, votes, width, name, trace)
    if name in ORDERS:
        # Label edges only after scheduling. Full's identity never enters priority().
        assert len(trace) * width == r and len(set(trace)) == len(trace)
        row[name + "_winner_calls"] = width * sum(winner in edge for edge in trace)
        if name == "loss" and width == 1:
            # Count rival losses directly at the R stop. This is independent of
            # the gap calculated from the total calls in mechanisms.py.
            answers = dict(zip(_edges(len(labels)), votes, strict=True))
            observed = Counter(i + j - answers[i, j][0] for i, j in trace)
            n = len(labels) - 1
            assert row["loss_winner_calls"] == n
            d = observed[winner]
            if d:
                excess = [observed[i] - d - int(i < winner) for i in range(n + 1) if i != winner]
                assert min(excess) >= 0 and r == (n * d + winner) + d + sum(excess)
            else:
                assert r - n == sum(winner not in edge for edge in trace)
        if name in ("loss", "cross_loss"):
            assert g % width == 0
            row[name + "_G_within"] = width * sum(
                labels[i] == labels[j] for i, j in trace[: g // width]
            )
    if not 0 <= g <= r <= row["direct_Full" if name == "direct" else "Full"]:
        raise ValueError("invalid stopping costs")
    if ri != winner or labels[gi] != labels[winner]:
        raise ValueError("certificate disagrees with exhaustive reference")
    row[name + "_R"] = r
    row[name + "_G"] = g
    row[name + "_R_winner"] = ri
    row[name + "_G_winner"] = gi


def _base(q, labels, draws, width):
    n, groups = len(labels), len(set(labels))
    kind = (
        "single"
        if n == 1
        else "unanimous"
        if groups == 1
        else "distinct"
        if groups == n
        else "mixed"
    )
    return dict(
        qid=q.qid,
        db=q.db,
        old=int(q.old),
        draws=draws,
        n=n,
        groups=groups,
        stratum=kind,
        prompts="single" if width == 1 else "dual",
        all_success=int(all(q.success[:n])) if hasattr(q, "success") else None,
    )


def analyze(q, wins, draws):
    """Return one flat row per prompt protocol, with exhaustive and stopped outputs."""
    labels, pairs = _matrix(q, wins, draws)
    n = len(labels)
    matching = [labels[i] == labels[j] for i, j in _edges(n)]
    rows = []
    for width in (1, 2):
        votes = tuple(pair[:width] for pair in pairs)
        ref = _winner(n, votes)
        row = _base(q, labels, draws, width)
        row.update(
            Full=width * len(pairs),
            winner=ref,
            group=labels[ref],
            pairs=len(pairs),
            flips=sum(a != b for a, b in pairs),
            matching=sum(matching),
            order_changes=int(matching != sorted(matching)),
        )
        for name in ORDERS:
            _costs(row, name, labels, width, votes, ref)
        for name, (a, b) in CONTRASTS.items():
            row[name + "_delta"] = row[b] - row[a]
        row["opposite"] = int(row["fixed_R_delta"] > 0 > row["fixed_G_delta"])
        row["adaptive_opposite"] = int(row["adaptive_R_delta"] > 0 > row["adaptive_G_delta"])
        row.update(
            {
                k: None
                for k in (
                    *DIRECT,
                    "direct_winner",
                    "direct_group",
                    "direct_R_winner",
                    "direct_G_winner",
                )
            }
        )
        if width == 2:
            credited = tuple(
                edge if same else paid
                for edge, same, paid in zip(_edges(n), matching, votes, strict=True)
            )
            w = _winner(n, credited)
            row.update(
                direct_Full=2 * (len(pairs) - sum(matching)),
                direct_winner=w,
                direct_group=labels[w],
                direct_sql_change=int(w != ref),
                direct_group_change=int(labels[w] != labels[ref]),
            )
            _costs(row, "direct", labels, width, votes, w)
        rows.append(row)
    return rows


def summarize(rows):
    """Aggregate questions by database and report ranges under one-database omissions.

    Optional model and panel columns prevent accidental pooling. The old/new
    split pertains only to the DPC sample. Single-prompt rows repeat both-order
    flip metadata for convenience. Never pool flips over protocols.
    """
    groups = defaultdict(list)
    seen = set()
    for row in rows:
        key = (row.get("model", ""), row.get("panel", ""), row["draws"], row["prompts"])
        unit = (*key, row["db"], row["qid"])
        if unit in seen:
            raise ValueError("duplicate question in one replay panel")
        seen.add(unit)
        cohorts = ("all",) if key[1] == "ops" else ("all", "old" if row["old"] else "new")
        for cohort in cohorts:
            for stratum in ("all", row["stratum"]):
                groups[(*key, cohort, stratum)].append(row)

    output = []
    for (model, panel, draws, prompts, cohort, stratum), sample in sorted(groups.items()):
        by_db = defaultdict(Counter)
        result = dict(
            model=model,
            panel=panel,
            draws=draws,
            prompts=prompts,
            cohort=cohort,
            stratum=stratum,
            questions=len(sample),
        )
        fields = (
            "Full",
            "pairs",
            "matching",
            "flips",
            "order_changes",
            "opposite",
            "adaptive_opposite",
            *CALLS,
        )
        for row in sample:
            for name in CONTRASTS:
                by_db[row["db"]][name] += row[name + "_delta"]
        result["databases"] = len(by_db)
        for k in fields:
            result[k] = sum(x[k] for x in sample)
        for k in DIRECT:
            result[k] = sum(x[k] for x in sample) if prompts == "dual" else None
        for name, (a, b) in CONTRASTS.items():
            delta = result[b] - result[a]
            values = [delta - counter[name] for counter in by_db.values()] if len(by_db) > 1 else []
            result[name + "_delta"] = delta
            result[name + "_saving_pct"] = -100 * delta / result[a] if result[a] else None
            result[name + "_omit_min"] = min(values, default=None)
            result[name + "_omit_max"] = max(values, default=None)
        result["reversal"] = int(result["fixed_R_delta"] > 0 > result["fixed_G_delta"])
        result["adaptive_reversal"] = int(
            result["adaptive_R_delta"] > 0 > result["adaptive_G_delta"]
        )
        output.append(result)
    return output


def score(rows, ex):
    grouped = defaultdict(list)
    for row in rows:
        p = row["panel"]
        q = int(row["qid"])
        n = int(row["n"])
        labels = [ex[p, q, k] for k in range(n)]
        w = int(row["winner"])
        check(0 <= w < n, "winner")
        for cohort in ["all"] if p == "ops" else ["all", "old" if int(row["old"]) else "new"]:
            key = (row["model"], p, cohort, int(row["draws"]), row["prompts"])
            ref = labels[w]
            check(all((x is None) == (ref is None) for x in labels), "partial EX")
            outcomes = dict(
                Full=ref, first=labels[0], oracle=max(labels) if ref is not None else None
            )
            for col, val in row.items():
                if not col.endswith("_winner") or val is None or val == "":
                    continue
                index = int(val)
                check(0 <= index < n, "bad index")
                if col.endswith("_R_winner") and not col.startswith("direct"):
                    check(index == w, "R mismatch")
                outcomes[col.removesuffix("_winner")] = labels[index]
            for rule, outcome in outcomes.items():
                grouped[(*key, rule)].append((ref, outcome))
    output = []
    for (model, panel, cohort, draws, prompts, rule), pairs in sorted(grouped.items()):
        eligible = [(a, b) for a, b in pairs if a is not None]
        good = sum(b for a, b in eligible)
        output.append(
            dict(
                model=model,
                panel=panel,
                cohort=cohort,
                draws=draws,
                prompts=prompts,
                rule=rule,
                total=len(pairs),
                eligible=len(eligible),
                correct=good,
                missing=len(pairs) - len(eligible),
                EX_pct=100 * good / len(eligible) if eligible else None,
                rescues_vs_Full=sum(int(b > a) for a, b in eligible),
                harms_vs_Full=sum(int(b < a) for a, b in eligible),
            )
        )
    return output


def audit(panels, root):
    from files import wins, writecsv

    ex = {
        (name, q.qid, i): v
        for name, cohort in panels.items()
        for q in cohort.values()
        for i, v in enumerate(q.ex)
    }
    accuracy = []
    total = 0
    for model in ("phi", "q14", "q32", "q7"):
        out = root / ("matrix-" + model)
        out.mkdir()
        for name, cohort in panels.items():
            rows = []
            for q in cohort.values():
                results = wins(q, model)
                total += 2 * len(results)
                for draws in [5] if name == "dpc" else [5, 8]:
                    for r in analyze(q, results, draws):
                        rows.append(dict(**r, panel=name, model=model))
            writecsv(out / (name + "-questions.csv"), rows)
            writecsv(out / (name + "-summary.csv"), summarize(rows))
            accuracy.extend(score(rows, ex))
        print("  " + model + " exhaustive replay complete", flush=True)
    check(total == 213648, "directed judgments")
    writecsv(root / "execution-accuracy.csv", accuracy)
