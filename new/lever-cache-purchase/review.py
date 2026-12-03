"""Verify the preview-start LEVER purchase decisions and cost summaries offline."""
import argparse
import json
import math
from decimal import Decimal
from pathlib import Path
from statistics import mean, median
from zipfile import ZipFile

from audit import audited, f32, summaries
from short_previews import EXAMPLES


def compare(expected, observed, path="summary"):
    if isinstance(expected, dict) and isinstance(observed, dict) and expected.keys() == observed.keys():
        for key in expected:
            compare(expected[key], observed[key], f"{path}.{key}")
    elif isinstance(expected, list) and isinstance(observed, list) and len(expected) == len(observed):
        for i, (left, right) in enumerate(zip(expected, observed)):
            compare(left, right, f"{path}[{i}]")
    elif isinstance(expected, float) and isinstance(observed, (float, int)):
        if not math.isclose(expected, observed, rel_tol=1e-12, abs_tol=1e-10):
            raise ValueError(f"Changed numeric estimate at {path}")
    elif expected != observed:
        raise ValueError(f"Reconstruction differs at {path}")


def post_hoc_distribution(package):
    refs, rows, _, _, tags, _, _ = audited(package)
    paired = []
    for qid in sorted(refs):
        costs = {
            arm: mean(Decimal(str(rows[tag][qid, "empty", arm]["initial"]["ms"])) for tag in tags)
            for arm in ("S", "U")
        }
        paired.append({
            "id": qid, "db": refs[qid]["db"], "S_mean_ms": float(costs["S"]), "U_mean_ms": float(costs["U"]),
            "S_minus_U_ms": float(costs["S"] - costs["U"]),
        })
    differences = [q["S_minus_U_ms"] for q in paired]
    net = math.fsum(differences)
    top = sorted(paired, key=lambda q: q["S_minus_U_ms"], reverse=True)[:3]
    top_share = 100 * math.fsum(q["S_minus_U_ms"] for q in top) / net
    with ZipFile(package) as archive:
        positions = {row["id"]: row for row in json.loads(archive.read("input-coordinates.json"))}
    examples = json.loads(EXAMPLES.read_bytes())
    for accession, case in examples.items():
        qid = int(accession)
        slots = refs[qid]["slots"]
        coords = positions[qid]["slots"]
        errors = [j for j, slot in enumerate(coords) if slot["view"] is None]
        successful = [j for j, slot in enumerate(coords) if slot["view"] is not None]
        assert len(slots) == len(coords) == case["slots"]
        assert errors == [j for j, slot in enumerate(slots) if slot["status"] == "error"]
        assert len(errors) == case["errors"] == 1 and len(successful) == case["successful"]
        assert all(coords[j]["view_rows"] == 1 and slots[j]["status"] == "ok" for j in successful)
        assert len({slots[j]["result"] for j in successful}) == 1
        assert len({coords[j]["view"] for j in successful}) == case["heading_lists"]
        first = rows[tags[0]][qid, "empty", "S"]["initial"]["forwards"][0]["slot"]
        floor = f32(slots[first]["prior"] + slots[first]["logp"])
        error_bound = max(slots[j]["prior"] for j in errors)
        assert first in successful and error_bound < floor
        counts = {}
        for tag in tags:
            counts[tag] = {}
            for arm in ("S", "U"):
                service = rows[tag][qid, "empty", arm]["initial"]
                assert service["forwards"][0]["slot"] == first
                counts[tag][arm] = {
                    "sql_executions": sum(c["executed"] for c in service["captures"]),
                    "singleton_scores": len(service["forwards"]),
                }
        case.update(first_scored_slot=first, first_score_with_prior=floor, error_slot=errors[0],
                    error_prior_upper_bound=error_bound, purchases=counts,
                    S_minus_U_ms=next(row["S_minus_U_ms"] for row in paired if row["id"] == qid))
    both = math.fsum(case["S_minus_U_ms"] for case in examples.values())
    return {
        "state": "empty", "phase": "initial", "replicates": tags, "questions": len(paired),
        "mean_S_minus_U_ms": mean(differences), "paired_median_S_minus_U_ms": median(differences),
        "U_faster": sum(d > 0 for d in differences), "S_faster": sum(d < 0 for d in differences),
        "ties": differences.count(0), "net_S_minus_U_ms": net,
        "top_three": [{"id": q["id"], "S_minus_U_ms": q["S_minus_U_ms"],
                       "pct_of_net": 100 * q["S_minus_U_ms"] / net} for q in top],
        "top_three_pct_of_net": top_share, "q114_counts": examples["114"]["purchases"],
        "short_preview_examples": examples, "short_examples_ms": both,
        "short_examples_pct_of_net": 100 * both / net, "per_question": paired,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    here = Path(__file__).resolve().parent
    # JSON stringifies the integer horizon keys, as in the original release.
    raw = json.dumps(summaries(here / "records.zip"), indent=2, sort_keys=True) + "\n"
    rebuilt = json.loads(raw)
    compare(json.loads((here / "summary.json").read_bytes()), rebuilt)
    (output / "summary.json").write_text(raw, encoding="utf-8")
    arms = rebuilt["states"]["empty"]["arms"]
    upfront, exact, selective = (arms[k] for k in ("U", "R", "S"))
    ties = {
        k: (control["scale100_ms"] - upfront["scale100_ms"]) / (upfront["X_exec"] - control["X_exec"])
        for k, control in (("exact_text", exact), ("selective_purchase", selective))
    }
    if {k: round(v, 3) for k, v in ties.items()} != {"exact_text": 0.832, "selective_purchase": 0.723}:
        raise ValueError("Uniform SQL price sensitivities differ")
    (output / "per_sql_sensitivity_ms.json").write_text(json.dumps(ties, indent=2) + "\n")
    from latency_decomposition import summarize as timing_by_paid_scores
    groups = timing_by_paid_scores(here / "records.zip")
    assert set(groups) == {"same", "fewer"}
    assert groups["fewer"]["fewer_scores"] == 48
    (output / "latency-by-paid-scores.json").write_text(json.dumps(groups, indent=2) + "\n")
    n_questions = sum(group["questions"] for group in groups.values())
    price_lines = {arm: {"ms_per_request_at_local_cost": data["scale100_ms"] / n_questions,
                         "paid_SQL_runs_per_request": data["X_exec"] / n_questions}
                   for arm, data in arms.items() if arm in ("U", "S", "R")}
    (output / "local-price-lines.json").write_text(json.dumps(price_lines, indent=2) + "\n")
    distribution = post_hoc_distribution(here / "records.zip")
    compare(arms["S"]["delta_U"][0], distribution["mean_S_minus_U_ms"], "post_hoc.mean")
    (output / "post_hoc_s_minus_u.json").write_text(json.dumps(distribution, indent=2) + "\n")
    print(f"Replayed {rebuilt['independently_replayed_paths']} service paths, both SQL price sensitivities "
          f"and the post hoc S−U distribution across {distribution['questions']} questions.")
