"""Count how often a rule selects SQL that matches the reference on every copy.

Run from the package root, or give that root as the argument. The 163 questions are those on
which two candidates return the same rows and match the reference on the original database,
while only one of them matches it on all 30 copies. On 102 of them every candidate returns the
same rows, so only the SQL is left to choose. Section 6.3 uses these.
"""

import sys
from collections import Counter, defaultdict

import numpy as np

if len(sys.argv) > 1:
    sys.path.insert(0, sys.argv[1])

from candidate_lists import lists  # noqa: E402
from replay.common import OMNI, records  # noqa: E402
from replay.rules import fixed_methods  # noqa: E402

RESAMPLES = 10_000


def keeps_matching(q, i):
    return bool(q.images["original", 0][i].match) and all(q.matches(i).values())


def most_drawn_group(q):
    draws = Counter(q.groups[i] for i in q.draw)
    top = max(dict.fromkeys(q.groups.values()), key=draws.__getitem__)
    return [i for i, group in q.groups.items() if group == top]


def representative(q, judge, kept):
    """Average over the sampled representatives, as Table 1 does for EX."""
    ids, groups, draws, points = q._inputs(judge)
    return fixed_methods(groups, draws, points, [int(kept[i]) for i in ids])["weighted"][0]


def gradesql():
    """Selected statement and calls at the row stop (G) and at the SQL stop (R), first pass."""
    stops = {"G": {}, "R": {}}
    for question, repeat, stop, _, pick, scores in records("selection/grade.jsonl.gz"):
        if repeat == 1 and stop in stops:
            stops[stop][question] = pick, len(scores)
    return stops


def interval(difference, databases, whole):
    """Paired 95% interval in points. Resample questions within databases, or databases."""
    rng = np.random.default_rng(2026)
    names, where = np.unique(databases, return_inverse=True)
    if whole:
        share = np.full(len(names), 1 / len(names))
        weight = rng.multinomial(len(names), share, size=RESAMPLES)[:, where]
    else:
        weight = np.empty((RESAMPLES, len(where)))
        for k in range(len(names)):
            at = np.flatnonzero(where == k)
            share = np.full(len(at), 1 / len(at))
            weight[:, at] = rng.multinomial(len(at), share, size=RESAMPLES)
    return np.percentile(100 * (weight @ difference) / weight.sum(1), (2.5, 97.5))


def compare(name, value, baseline, databases):
    """Print one row. Return the sign of the difference where both intervals exclude zero."""
    difference = value - baseline
    ends = [interval(difference, databases, whole) for whole in (False, True)]
    text = "  ".join(f"[{low:.1f}, {high:.1f}]" for low, high in ends)
    moves = ""
    if set(baseline) <= {0, 1}:
        moves = f"  +{(difference > 0).sum()} -{(difference < 0).sum()}"
    counts = f"{baseline.sum():8.1f} {value.sum():6.0f}"
    print(f"{name:10} {counts} {100 * difference.mean():7.1f}  {text}{moves}")
    return int(all(low > 0 for low, _ in ends)) - int(all(high < 0 for _, high in ends))


def main():
    stops = gradesql()
    databases, single, missed, calls, kept_by = [], [], 0, 0, defaultdict(list)
    for q in lists(copies=True):
        if not any(q.contrasts()):
            continue
        kept = {i: keeps_matching(q, i) for i in q.groups}
        assert any(kept.values())
        databases.append(q.db)
        single.append(len(set(q.groups.values())) == 1)
        original = [q.images["original", 0][i].match for i in q.groups]
        final, spent = stops["R"][q.qid]
        if single[-1]:
            assert all(original) and stops["G"][q.qid] == (next(iter(q.groups)), 0)
            calls += spent
        missed += not all(original)
        group = most_drawn_group(q)
        kept_by["first"].append(kept[group[0]])
        kept_by["repeated"].append(kept[max(group, key=lambda i: (q.counts[i], -i))])
        kept_by["repeated, late ties"].append(kept[max(group, key=lambda i: (q.counts[i], i))])
        kept_by["gradesql"].append(kept[final])
        for judge in OMNI:
            choice = q.replay(judge, "all")
            assert not single[-1] or choice.row_calls == 0
            kept_by["copeland", judge].append(kept[choice.winner])
            kept_by["representative", judge].append(representative(q, judge, kept))
    every = {rule: np.array(x, dtype=float) for rule, x in kept_by.items()}
    single, databases = np.array(single), np.array(databases)
    one = {rule: x[single] for rule, x in every.items()}
    head = "Setting    baseline  final  points  intervals by question and by database"

    print(f"{single.sum()} questions with one result, against the preview (first statement)")
    print(head)
    where = databases[single]
    compare("GradeSQL", one["gradesql"], one["first"], where)
    signs = [compare(judge, one["copeland", judge], one["first"], where) for judge in OMNI]
    counts = [one["copeland", judge].sum() for judge in OMNI]
    draw, change = one["representative", OMNI[0]].sum(), one["gradesql"] - one["first"]
    print(f"Random draw {draw:.1f}, most repeated {one['repeated'].sum():.0f}")
    print(f"GradeSQL makes {calls} calls on these lists")
    assert (single.sum(), one["first"].sum(), one["gradesql"].sum()) == (102, 60, 60)
    assert ((change > 0).sum(), (change < 0).sum(), round(draw, 1)) == (14, 14, 61.5)
    assert (min(counts), max(counts)) == (44, 77)
    assert sorted(signs) == [-1, 0, 0, 0, 0, 1, 1, 1]

    print(f"\nAll {len(single)} questions, against Representative averaged over its draws")
    print(head)
    signs = [
        compare(judge, every["copeland", judge], every["representative", judge], databases)
        for judge in OMNI
    ]
    late = every["repeated, late ties"].sum()
    print(f"Vote {every['first'].sum():.0f}, most repeated {every['repeated'].sum():.0f}", end="")
    print(f" ({late:.0f} with late ties). Several results on {(~single).sum()}, of which")
    print(f"{missed} include a candidate that misses the reference on the original database")
    assert (len(single), (~single).sum(), missed, every["first"].sum()) == (163, 61, 58, 93)
    assert sorted(signs) == [-1, -1, 0, 0, 0, 1, 1, 1]
    print("\nThe counts in Section 6.3 agree.")


if __name__ == "__main__":
    main()
