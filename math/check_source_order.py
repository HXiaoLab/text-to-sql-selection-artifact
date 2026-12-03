"""Check source-order score bounds using the released ledgers and small finite games."""
import argparse
import json
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "pvldb-artifact" if (ROOT / "pvldb-artifact").is_dir() else ROOT
EVIDENCE = ARTIFACT / "new/gradesql-7b/evidence"


def structural_bounds(labels):
    size = len(labels)
    if size <= 1:
        return 0, 0
    last = labels[-1]
    last_rival = max((i for i, label in enumerate(labels, 1) if label != last), default=0)
    if last_rival == 0:
        return 1, size
    extra = int(last not in labels[:last_rival])
    return 0, size - last_rival - extra


def prefix_costs(labels, scores):
    size = len(scores)
    if size == 1:
        return 0, 0
    text_cost = next((i for i, score in enumerate(scores, 1) if score == 1), size)
    if len(set(labels)) == 1:
        return 0, text_cost
    for count in range(1, text_cost):
        leader = max(range(count), key=scores.__getitem__)
        if all(label == labels[leader] for label in labels[count:]):
            return count, text_cost
    return text_cost, text_cost


def families(prefix, size):
    """Enumerate every equality pattern once using canonical integer labels."""
    if len(prefix) == size:
        yield prefix
        return
    for value in range(max(prefix, default=-1) + 2):
        yield from families((*prefix, value), size)


def check_small_games():
    patterns = instances = 0
    for size in range(1, 6):
        vectors = tuple(product((0, 0.5, 1), repeat=size))
        feasible = defaultdict(set)
        for scores in vectors:
            winner = max(range(size), key=scores.__getitem__)
            for count in range(size + 1):
                feasible[scores[:count]].add(winner)
        for labels in families((), size):
            differences = []
            for scores in vectors:
                prefixes = [feasible[scores[:count]] for count in range(size + 1)]
                text_cost = next(t for t, winners in enumerate(prefixes) if len(winners) == 1)
                result_cost = next(t for t, winners in enumerate(prefixes)
                                   if len({labels[i] for i in winners}) == 1)
                assert prefix_costs(labels, scores) == (result_cost, text_cost)
                differences.append(text_cost - result_cost)
            assert structural_bounds(labels) == (min(differences), max(differences))
            patterns += 1
            instances += len(vectors)
    assert (patterns, instances) == (75, 14007)
    print(f"Small finite check: {patterns} partitions, {instances} score assignments.")
    return {"partitions": patterns, "partition_score_pairs": instances}


def check_ledger():
    enrolled = json.loads((EVIDENCE / "ledger.json").read_text())
    published = {row["q"]: row for row in json.loads((EVIDENCE / "paired.json").read_text())}
    groups = defaultdict(Counter)
    for row in enrolled:
        tier = max(slot["tier"] for slot in row["slots"])
        assert tier > 0
        representatives = {}
        for slot in row["slots"]:
            if slot["tier"] == tier:
                representatives.setdefault(slot["key"], slot)
        leading = list(representatives.values())
        assert len({s["text"] for s in leading}) == len(leading)
        scalar = {entry["key"]: entry["score"] for entry in row["verifications"]}
        scores = [scalar[s["key"]] for s in leading]
        expected = published[row["q"]]
        for guard in (False, True):
            labels = [
                ("text", s["text"]) if guard and not row["executions"][s["text"]]["conservative"]
                else ("result", s["result"]) for s in leading
            ]
            low, high = structural_bounds(labels)
            result, text = prefix_costs(labels, scores)
            assert text == expected["text_paid"]
            assert result == expected["strict_result_paid" if guard else "result_paid"]
            delta = text - result
            assert low <= delta <= high
            if all(score in (0, 1) for score in scores):
                last_different_from_first = max((i for i, label in enumerate(labels, 1)
                                                 if label != labels[0]), default=0)
                assert delta == max(0, text - last_different_from_first)
            group = groups[row["role"], guard]
            group.update(n=1, lower=low, observed=delta, upper=high, guaranteed=low>0,
                         impossible=high==0, positive=delta>0)
    numbers = {}
    for (role, guard), counts in groups.items():
        endpoint = "guarded" if guard else "materialized"
        numbers[f"{role}/{endpoint}"] = dict(counts)
        print(role, endpoint, dict(counts))
    return numbers


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write the finite check and historical table as JSON")
    args = parser.parse_args()
    report = {"finite_check": check_small_games(), "panels": check_ledger()}
    if args.output:
        args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
