"""Compare newly generated hash-only seals with the released 1,280 completions and extracted SQLs."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
STAGES = (("first_96", Path("generation-seal.json"), 96),
          ("confirmation_64", Path("confirmation/generation-seal.json"), 64))
FIELDS = ("completion_sha", "sql_sha")
DIGEST = re.compile(r"[0-9a-f]{64}")
IDENTITY = ("cluster", "db", "seed", "prompt_sha", "input_token_sha")


def read_seal(path):
    data = json.loads(path.read_bytes())
    if not isinstance(data, list):
        raise ValueError(f"{path.name} must contain a list of question records")
    index = {}
    for row in data:
        qid = row["id"]
        if type(qid) is not int or qid in index:
            raise ValueError(f"{path.name} contains an invalid or duplicate question ID: {qid!r}")
        for name in FIELDS:
            hashes = row[name]
            if not isinstance(hashes, list) or len(hashes) != 8 or not all(
                isinstance(v, str) and DIGEST.fullmatch(v) for v in hashes
            ):
                raise ValueError(f"{path.name}, question {qid}: expected eight lowercase SHA-256 values in {name}")
        index[qid] = row
    return index


def compare(work):
    stages = {}
    differences = []
    total = Counter()
    for name, relative, expected_count in STAGES:
        released = read_seal(HERE / relative)
        fresh = read_seal(work / relative)
        if len(released) != expected_count:
            raise ValueError(f"released {name} roster length must be {expected_count}")
        missing = sorted(released.keys() - fresh.keys())
        extra = sorted(fresh.keys() - released.keys())
        for qid in missing:
            differences.append({"stage": name, "source_id": qid, "difference": "missing_question"})
        for qid in extra:
            differences.append({"stage": name, "source_id": qid, "difference": "unexpected_question"})
        counts = {f"{f}_matches": 0 for f in FIELDS}
        counts["matched_input_records"] = 0
        common = sorted(released.keys() & fresh.keys())
        for qid in common:
            old, new = released[qid], fresh[qid]
            identity_diffs = [key for key in IDENTITY if old[key] != new[key]]
            if identity_diffs:
                differences.append({"stage": name, "source_id": qid, "difference": "input_identity",
                                    "fields": identity_diffs})
            else:
                counts["matched_input_records"] += 1
            for field in FIELDS:
                for slot, (a, b) in enumerate(zip(old[field], new[field], strict=True)):
                    if a == b:
                        counts[f"{field}_matches"] += 1
                    else:
                        differences.append({"stage": name, "source_id": qid, "slot_zero_based": slot,
                                            "difference": field, "released_sha256": a, "fresh_sha256": b})
        counts.update(released_questions=len(released), fresh_questions=len(fresh), common_questions=len(common),
                      released_hashes_per_type=8*len(released), compared_hashes_per_type=8*len(common))
        stages[name] = counts
        total.update(counts)
    return {"match": not differences, "total": dict(total), "stages": stages, "differences": differences}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True, help="fresh generation directory containing both seals")
    parser.add_argument("--output", type=Path, required=True, help="destination JSON report")
    args = parser.parse_args()
    try:
        report = compare(args.work.resolve())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"Cannot compare the two complete seals: {exc}\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    counts = report["total"]
    n = counts["released_hashes_per_type"]
    print(f"Released-roster comparison: {counts['completion_sha_matches']}/{n} completion hashes and "
          f"{counts['sql_sha_matches']}/{n} SQL hashes match. "
          f"{len(report['differences'])} differences; details in {args.output}.")
    return 0 if report["match"] else 1


if __name__ == "__main__":
    sys.exit(main())
