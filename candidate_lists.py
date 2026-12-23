"""Read a BIRD candidate list, try a rule or comparison order, and score a selection."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations, groupby
from math import fsum
from typing import NamedTuple

from replay.common import DPC, OMNI, read, records
from replay.rules import evaluate, fixed_methods, multiplier


class Result(NamedTuple):
    state: str
    typed: int | None
    bag: int | None
    set_group: int | None
    match: bool | None


class Selection(NamedTuple):
    winner: int
    full_calls: int
    sql_calls: int
    row_calls: int


@dataclass
class CandidateList:
    panel: str
    qid: int
    db: str
    draw: tuple[int, ...]
    groups: dict[int, int]
    judgments: dict[str, dict[tuple[int, int], int]]
    ex: dict[int, bool | None]
    images: dict[tuple[str, int], dict[int, Result]]

    @property
    def counts(self):
        return Counter(self.draw)

    def _inputs(self, judge):
        ids = tuple(self.groups)
        groups = tuple(self.groups.values())
        draws = tuple(ids.index(i) for i in self.draw)
        points = {
            (a, b): self.judgments[judge][ids[a], ids[b]]
            for a, b in combinations(range(len(ids)), 2)
        }
        return ids, groups, draws, points

    def replay(self, judge, rule="split", weights="unit", order="source"):
        """Score a fixed rule. A custom order sees only unanswered IDs and past outcomes."""
        ids, groups, draws, points = self._inputs(judge)
        if rule not in ("all", "split", "omit"):
            raise ValueError("Expected all, split or omit")
        if isinstance(weights, str):
            w = multiplier(groups, draws)[weights]
        else:
            w = tuple(weights[i] for i in ids)
            if any(type(x) is not int or x <= 0 for x in w):
                raise ValueError("Use positive integer weights")
        if callable(order):

            def next_pair(remaining, seen):
                pairs = tuple((ids[a], ids[b]) for a, b in remaining)
                history = {(ids[a], ids[b]): x for (a, b), x in seen.items()}
                chosen = order(pairs, history)
                if chosen not in pairs:
                    raise ValueError("Return a pair from remaining")
                return remaining[pairs.index(chosen)]
        elif order in ("source", "cross", "loss", "cross_loss", "upper"):
            next_pair = order
        else:
            raise ValueError("Unknown comparison order")
        i, full, sql, rows = evaluate(groups, points, w, rule, next_pair)
        return Selection(ids[i], full, sql, rows)

    def play(self, judge, policy):
        """Run a custom policy(groups, counts, ask) and charge each distinct pair once."""
        outcomes = self.judgments[judge]
        asked = set()

        def ask(a, b):
            if a == b or a not in self.groups or b not in self.groups:
                raise ValueError("Choose two different candidate IDs from this list")
            pair = min(a, b), max(a, b)
            asked.add(pair)
            wins = outcomes[pair]
            return wins if a < b else 2 - wins

        winner = policy(self.groups.copy(), self.counts, ask)
        if winner not in self.groups:
            raise ValueError("Return a candidate ID from this list")
        return winner, 2 * len(asked)

    def matches(self, candidate):
        """Reference match by changed image. An empty mapping means no copies were loaded."""
        if candidate not in self.groups:
            raise KeyError(candidate)
        return {k: image[candidate].match for k, image in self.images.items() if k[0] != "original"}

    def contrasts(self):
        """Yield pairs in source order. One matches on every changed image and one does not."""
        if not self.images:
            raise ValueError("Load OmniSQL with copies=True")
        always = {}
        for i in self.groups:
            matches = tuple(self.matches(i).values())
            if self.images["original", 0][i].match and None not in matches:
                always[i] = all(matches)
        for i, j in combinations(always, 2):
            if self.groups[i] == self.groups[j] and always[i] != always[j]:
                yield i, j


def _images():
    rows = read("selection/bird_copies.csv.gz")
    for q, items in groupby(rows, lambda x: int(x["qid"])):
        images = defaultdict(dict)
        for r in items:
            key = (r["family"], int(r["copy"]))
            i = int(r["id"])
            assert i not in images[key]
            labels = [int(r[t]) if r[t] else None for t in ("typed", "bag", "set_group")]
            match = {"": None, "0": False, "1": True}[r["match"]]
            images[key][i] = Result(r["state"], *labels, match)
        yield q, dict(images)


def lists(panel="OmniSQL", *, copies=False):
    """Iterate in question order. IDs always refer to the original, deduplicated source."""
    if panel not in ("OmniSQL", "DPC") or (panel == "DPC" and copies):
        raise ValueError("Choose OmniSQL or DPC. Only OmniSQL has changed images.")
    images = _images() if copies else None
    for r in records("selection/bird.jsonl.gz"):
        if r["panel"] != panel:
            continue
        groups = {i: g for i, g in enumerate(r["groups"]) if g is not None}
        if not groups:
            continue
        draw = tuple(i for i in r["draw"] if i in groups)
        ex = {i: None if r["ex"][i] is None else bool(r["ex"][i]) for i in groups}
        edges = tuple(combinations(groups, 2))
        points = {j: dict(zip(edges, map(int, v), strict=True)) for j, v in r["points"].items()}
        assert tuple(dict.fromkeys(draw)) == tuple(groups)
        assert set(points) == set(OMNI if panel == "OmniSQL" else DPC)
        assert all(set(v) <= set("012") for v in r["points"].values())
        outcomes = {}
        if copies:
            q, outcomes = next(images)
            assert q == r["qid"] and len(outcomes) == 31
            assert all(set(v) == {-1, *groups} for v in outcomes.values())
        yield CandidateList(panel, r["qid"], r["db"], draw, groups, points, ex, outcomes)
    if images is not None:
        assert next(images, None) is None


def baselines():
    """Table 1 for the first 7B adapter. Average randomized rules analytically."""
    results = defaultdict(list)
    scored = 0
    for q in lists():
        ids, groups, draws, points = q._inputs("lora")
        ex = [int(q.ex[i] or 0) for i in ids]
        scored += None not in q.ex.values()
        methods = fixed_methods(groups, draws, points, ex)
        for key, label in (
            ("vote", "Vote"),
            ("weighted", "Representative"),
            ("grouped", "Grouped"),
        ):
            match, full, stop = methods[key]
            results[label].append((match, full, stop, stop))
        for label, rule, weight in (
            ("Omit", "omit", "unit"),
            ("Split", "split", "unit"),
            ("Weighted Split", "split", "draws"),
            ("Copeland", "all", "unit"),
            ("Weighted Copeland", "all", "draws"),
        ):
            i, full, sql, rows = q.replay("lora", rule, weight)
            results[label].append((int(q.ex[i] or 0), full, sql, rows))
    assert scored == 1527
    for label, values in results.items():
        assert len(values) == 1528
        hits, full, sql, rows = map(fsum, zip(*values, strict=True))
        yield label, 100 * hits / scored, full, sql, rows


def check_images(q):
    families = ("deletion", "repeat", "record", "tie", "update", "missing")
    keys = {(f, k) for f in families for k in range(5)}
    assert set(q.images) == keys | {("original", 0)}
    for image in q.images.values():
        ref = image[-1]
        assert ref.match is None
        for i, result in image.items():
            if i != -1:
                assert result.state == ref.state == "ok"
                assert result.match == (result.set_group == ref.set_group)
    original = q.images["original", 0]
    for i, group in q.groups.items():
        if q.ex[i] is not None:
            assert q.ex[i] == original[i].match
        for j, other in q.groups.items():
            assert (group == other) == (original[i].typed == original[j].typed)


def main():
    print("OmniSQL, first 7B adapter, source order")
    print(f"{'Rule':20} {'EX (%)':>8} {'Full':>9} {'SQL stop':>10} {'Row stop':>10}")
    for label, ex, full, sql, rows in baselines():
        print(f"{label:20} {ex:8.2f} {full:9,.0f} {sql:10,.0f} {rows:10,.0f}")
    expected = {"OmniSQL": (1528, 8154, 336112), "DPC": (343, 1232, 15040)}
    for panel, totals in expected.items():
        count = candidates = calls = different = unanimous = 0
        for q in lists(panel, copies=panel == "OmniSQL"):
            count += 1
            candidates += len(q.groups)
            calls += 2 * sum(len(x) for x in q.judgments.values())
            if q.images:
                check_images(q)
            if q.images and any(q.contrasts()):
                different += 1
                unanimous += len(set(q.groups.values())) == 1
        assert (count, candidates, calls) == totals
        print(f"{panel}: {count:,} lists, {candidates:,} candidates, {calls:,} calls")
        if panel == "OmniSQL":
            print(f"Contrasts on {different} questions, including {unanimous} unanimous lists.")


if __name__ == "__main__":
    main()
