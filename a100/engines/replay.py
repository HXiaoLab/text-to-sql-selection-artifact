"""Verify A100 preview retrieval on PostgreSQL and DuckDB."""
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


def audit(panel, engine):
    rows = {}
    substitutions, mismatches, drift, status_change = 0, 0, 0, 0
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
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Enable Python assertions")
    data = json.loads(gzip.decompress((ROOT/"ledger.json.gz").read_bytes()))
    results = {}
    for suite in ("bird", "spider"):
        for engine in ("pg", "duck"):
            cell = audit(data[suite], engine)
            assert (cell["questions"], cell["databases"]) == ((132,11) if suite == "bird" else (100,19))
            assert (cell["extra_reads"], cell["saved_scores"]) == {
                ("bird", "pg"): (1098, 138), ("bird", "duck"): (1098, 152),
                ("spider", "pg"): (3556, 44), ("spider", "duck"): (3556, 70)
            }[suite, engine]
            results[f"{suite}_{engine}"] = cell
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as f:
        json.dump(results, f, sort_keys=True, indent=2, allow_nan=False)
        f.write("\n")
    print("Checked 2,784 native deliveries across four engine panels.")


if __name__ == "__main__":
    main()
