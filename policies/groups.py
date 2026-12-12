"""Flash-SQLite with complete results. Each group keeps its earliest representative."""
from collections import Counter
import csv
import gzip
import json


def score_counts(q):
    active = [g for g, ok in zip(q["native"], q["complete"], strict=True) if ok]
    sizes = Counter(active)
    recorded = dict(q["scores"])
    assert set(recorded) == sizes.keys()
    assert all(q["native"].index(i) == i for i in sizes)
    # Full skips the verifier with no successful group or a unique successful group.
    if len(sizes) < 2:
        assert all(v is None for v in recorded.values())
        return 0, 0, 0
    assert all(0 <= p <= 1 for p in recorded.values())
    assert len({q["full"][i] for i in sizes}) == len(sizes)

    def rank(i, probability):
        return sizes[i] * probability, sizes[i], -i

    reference = max(sizes, key=lambda i: rank(i, recorded[i]))
    order = sorted(sizes, key=lambda i: (-sizes[i], i))
    observed = {}
    for i in order:
        observed[i] = recorded[i]
        winner = max(observed, key=lambda j: rank(j, observed[j]))
        # All other possible representatives have an upper bound of one.
        if all(rank(winner, observed[winner]) > rank(j, 1) for j in sizes if j not in observed):
            assert winner == reference
            # Distinct groups have distinct complete results, so R and G stop together.
            return len(sizes), len(observed), len(observed)
    raise AssertionError("Exhausted all representatives without a winner")


def replay(root):
    with gzip.open(root/'tapes/flash-expected.csv.gz', 'rt') as stream:
        expected = {(r["panel"], int(r["question"])): r for r in csv.DictReader(stream)}
    counts = []
    with gzip.open(root/'tapes/flash.jsonl.gz', 'rt') as stream:
        for q in map(json.loads, stream):
            ref = expected.pop((q['panel'], q['question']))
            full, r, g = score_counts(q)
            assert (r, g, q["cluster"]) == tuple(int(ref[k]) for k in ('r_v', 'g_v', 'cluster'))
            counts.append((full, r, g))
    assert not expected and len(counts) == 540
    full, r, g = zip(*counts)
    return dict(questions=len(full), Full=sum(full), R=sum(r), G=sum(g), zero_G=g.count(0))
