"""Audit paired A100 native service clocks, delivery, and held-out Spider routing."""
import argparse
import gzip
import json
import struct
from collections import defaultdict
from pathlib import Path
from statistics import mean

import numpy as np


ROOT = Path(__file__).resolve().parent
ARMS = ("Zero", "S", "U")
MS = 1_000_000


def f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def cluster(values, dbs, seed=20261210, draws=50_000):
    """Each database contributes all of its questions with both passes paired."""
    by_db = defaultdict(list)
    for db, value in zip(dbs, values, strict=True):
        by_db[db].append(value)
    sums = np.array([(sum(by_db[k]), len(by_db[k])) for k in sorted(by_db)])
    ix = np.random.default_rng(seed).integers(len(sums), size=(draws, len(sums)))
    totals = sums[ix].sum(axis=1)
    quantiles = np.quantile(totals[:, 0] / totals[:, 1], [0.025, 0.975])
    return dict(mean_ms=mean(values), db95_ms=quantiles.tolist())


def route(rows, features):
    """Use out-of-database prices and counts for prediction, then score the choices."""
    assert set(features) == set(rows)
    qids = sorted(rows)
    actual, fixed, hindsight = [], [], []
    hits = agreements = 0
    for q in qids:
        train = [i for i in qids if rows[i]["db"] != rows[q]["db"]]
        def distance(i):
            return sum((x-y)**2 for x, y in zip(features[q], features[i], strict=True))
        neighbors = sorted(train, key=lambda i: (distance(i), i))[:12]
        def total(arm, key):
            return sum(rows[i][arm][key] for i in neighbors)
        cx = total("U", "acq") / max(1, total("U", "reads"))
        cv = total("Zero", "verify") / max(1, total("Zero", "calls"))
        # Use identical non-database overhead across arms. It cancels at argmin.
        def cost(i, a):
            return rows[i][a]["reads"] * cx + rows[i][a]["calls"] * cv
        choice = min(ARMS, key=lambda a: mean(cost(i, a) for i in neighbors))
        known = min(ARMS, key=lambda a: cost(q, a))
        reference = min(ARMS, key=lambda a: rows[q][a]["latency"])
        times = [min(ARMS, key=lambda a: rows[q][a]["passes"][r]) for r in (0, 1)]
        agreements += int(times[0] == times[1])
        hits += int(choice == reference)
        for bill, arm in ((actual, choice), (fixed, "S"), (hindsight, known)):
            bill.append(rows[q][arm]["latency"] - rows[q][reference]["latency"])
    excess = [x-y for x, y in zip(actual, fixed)]
    return dict(questions=len(rows), correct=hits, same_fastest_on_both_passes=agreements,
                regret_ms=mean(actual), known_counts_regret_ms=mean(hindsight),
                fixed_S_regret_ms=mean(fixed),
                routed_minus_S=cluster(excess, [rows[q]["db"] for q in qids],
                                       seed=20261204, draws=10_000))


def audit(panel, engine):
    rows = {}
    substitutions, mismatches, drift, status_change = 0, 0, 0, 0
    example = []
    for q in panel:
        i = q["id"]
        assert i not in rows
        rows[i] = {"db": q["db"]}
        texts, keys = q["texts"], q["keys"]
        assert len(texts) == len(keys) == len(q["priors"]) == len(q["logp"])
        target = max(range(len(texts)), key=lambda j: f32(q["priors"][j] + q["logp"][j]))
        assert target == q["winner"] and len(q[engine]) == 2
        status_change += int(q[engine][0]["labels"] != q[engine][1]["labels"])
        for arm in ARMS:
            clocks = defaultdict(list)
            for repeat in q[engine]:
                labels = repeat["labels"]
                assert len(labels) == len(texts) and set(repeat["services"]) == set(ARMS)
                service = repeat["services"][arm]
                chosen = service["slot"]
                exact = texts[target] == texts[chosen]
                same = exact or (labels[target] is not None and labels[target] == labels[chosen])
                assert (exact, same) == (service["exact"], service["same_result"])
                substitutions += int(not exact)
                mismatches += int(not (exact if arm == "Zero" else same))
                assert len(service["reads"]) <= {"Zero": 0, "S": 2, "U": len(texts)}[arm]
                for slot, ran, wall, sql, hashing, matched in service["reads"]:
                    assert ran in {0, 1} and wall >= 0 and 0 <= slot < len(texts)
                    drift += 1 - matched
                    if q["db"] == "codebase_community" and i == 639 and slot == 1 and arm == "U":
                        example.append((wall/MS, sql/MS))
                for token, logp, wall, forward in service["scores"]:
                    assert keys[token] == token and logp == q["logp"][token] and wall > 0
                acq = sum(r[2] for r in service["reads"])
                verify = sum(s[2] for s in service["scores"])
                assert service["ns"] >= acq + verify
                clocks["latency"].append(service["ns"]/MS)
                clocks["acq"].append(acq/MS)
                clocks["verify"].append(verify/MS)
                clocks["calls"].append(len(service["scores"]))
                clocks["reads"].append(sum(x[1] for x in service["reads"]))
            rows[i][arm] = {k: mean(v) for k, v in clocks.items()}
            rows[i][arm]["passes"] = clocks["latency"]
    assert not mismatches
    qids = sorted(rows)
    dbs = [rows[q]["db"] for q in qids]
    arms = {}
    for a in ARMS:
        def total(field):
            return sum(rows[q][a][field] * 2 for q in qids)
        latency = [item for q in qids for item in rows[q][a]["passes"]]
        arms[a] = dict(mean_ms=mean(latency), p50_ms=float(np.median(latency)),
                       p95_ms=float(np.quantile(latency, .95)),
                       reads=int(total("reads")), scores=int(total("calls")),
                       acquisition_ms=total("acq"), verification_ms=total("verify"))
    u, s, zero = arms["U"], arms["S"], arms["Zero"]
    added = u["reads"] - s["reads"]
    saved = s["scores"] - u["scores"]
    contrasts = {}
    for a, b in (("U","S"), ("U","Zero"), ("S","Zero")):
        contrasts[a + "-" + b] = cluster([rows[q][a]["latency"] - rows[q][b]["latency"]
                                          for q in qids], dbs)
    results = dict(questions=len(rows), databases=len(set(dbs)), timed_services=6*len(rows),
                   contract_mismatches=mismatches, text_substitutions=substitutions,
                   repeat_label_changes=status_change, read_reference_differences=drift,
                   policies=arms, contrasts=contrasts, extra_reads=added, saved_scores=saved,
                   reads_per_saved_score=added/saved,
                   cX_ms=u["acquisition_ms"]/u["reads"], cV_ms=zero["verification_ms"]/zero["scores"],
                   acquisition_per_saved_score_ms=(u["acquisition_ms"]-s["acquisition_ms"])/saved)
    if example:
        assert len(example) == 2
        results["q639_second_slot_acquisition_ms"] = mean(x[0] for x in example)
        results["q639_second_slot_sql_fetch_ms"] = mean(x[1] for x in example)
    return results, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Enable Python assertions")
    data = json.loads(gzip.decompress((ROOT/"ledger.json.gz").read_bytes()))
    features = {int(k): v for k, v in json.loads((ROOT/"features.json").read_text()).items()}
    results = {}
    for suite in ("bird", "spider"):
        if suite == "spider":
            for q in data[suite]:
                assert features[q["id"]][:3] == [len(q["texts"])/30, len(set(q["texts"]))/24,
                                                 len(set(q["keys"]))/24]
        for engine in ("pg", "duck"):
            cell, rows = audit(data[suite], engine)
            assert (cell["questions"], cell["databases"]) == ((132,11) if suite == "bird" else (100,19))
            if suite == "spider":
                cell["routing"] = route(rows, features)
                rt = cell["routing"]
                assert (rt["correct"], rt["same_fastest_on_both_passes"]) == (
                    (35, 50) if engine == "pg" else (31, 58))
            assert (cell["extra_reads"], cell["saved_scores"]) == {
                ("bird", "pg"): (1098, 138), ("bird", "duck"): (1098, 152),
                ("spider", "pg"): (3556, 44), ("spider", "duck"): (3556, 70)
            }[suite, engine]
            results[f"{suite}_{engine}"] = cell
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, sort_keys=True, indent=2, allow_nan=False) + "\n")
    print("Checked 2,784 native deliveries across four engine panels.")


if __name__ == "__main__":
    main()
