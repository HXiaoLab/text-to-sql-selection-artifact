"""Refit each policy on the other databases and compare its held-out decisions with the archive."""
import csv
import gzip
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "new/section5/lever"))
# The published scheduling module reads the paths supplied by its calling process.
import replay as historical
from planner import Planner
from probe import Inputs, Paid, all_menus, certificate, deploy, fit_fold, representatives, static_features
from records import model_record, probe_record
from score_model import Model, Pool, bank


def read_jsonl(path):
    with gzip.open(path, "rt") as stream:
        return list(map(json.loads, stream))


def prepare(question):
    fields = ("prior", "sha", "ord", "status", "volatile", "unordered_limit")
    visible = {"tokens": question["tokens"],
               "slots": [{field: slot[field] for field in fields} for slot in question["slots"]]}
    view = historical.Visible(visible)
    pool = Pool(visible)
    values = bank(question, pool)
    by_key = dict(zip(pool.keys, values, strict=True))
    reps = representatives(view)
    inputs = Inputs(view, reps, static_features(view, reps))
    scores = [historical.f32(prior + by_key[key]) for prior, key in zip(view.prior, view.keys, strict=True)]
    winner = max(view.source, key=scores.__getitem__)
    assert winner == question["old_single"]
    return inputs, pool, values, by_key


def check_route(inputs, by_key, contract, path, slot, winner):
    """Check that the archived sequence stops at the first real certificate."""
    paid = Paid({}, [], [])
    for key in path:
        assert certificate(inputs.view, contract, paid)[2] is None
        paid.buy(inputs.view, key, by_key.__getitem__)
    assert certificate(inputs.view, contract, paid)[2] == slot
    assert inputs.view.labels[contract][slot] == inputs.view.labels[contract][winner]


def run(out):
    tape = ROOT / "tapes/lever.jsonl.gz"
    assert hashlib.sha256(tape.read_bytes()).hexdigest() == historical.TAPE_SHA
    questions = read_jsonl(tape)
    expected = read_jsonl(HERE / "receipts.jsonl.gz")
    assert len(questions) == len(expected) == 1032
    inputs, pools, values, by_key = zip(*(prepare(q) for q in questions), strict=True)
    clusters = [q["cluster"] for q in questions]
    assert len(set(clusters)) == 20 and sum(map(len, by_key)) == 14213

    menus = all_menus(inputs, by_key)
    totals = {c: Counter() for c in historical.CONTRACTS}
    records = []
    for cluster in sorted(set(clusters)):
        train = [i for i, db in enumerate(clusters) if db != cluster]
        model = Model([(pools[i], values[i]) for i in train])
        fold = fit_fold(cluster, [(clusters[i], menus[i]) for i in train])
        assert set(fold["training_databases"]) == set(clusters) - {cluster}
        for i, db in enumerate(clusters):
            if db != cluster:
                continue
            q = questions[i]
            winner = q["old_single"]
            receipt = expected[i]
            assert (i + 1, db, winner) == (receipt["question"], receipt["cluster"], receipt["winner"])
            for c in historical.CONTRACTS:
                planner = Planner(pools[i], model, c)
                order, _ = planner.fixed()
                chosen = {"preorder": order}
                for arm in ("fixed", "adaptive"):
                    chosen[arm] = planner.run(order, values[i].__getitem__, arm)
                model_paths = model_record(chosen, pools[i].keys)
                assert model_paths == receipt[c]["model"], (i + 1, c, "model paths")
                assert model_paths[1][0][:1] == model_paths[2][0][:1]
                planner.state.cache_clear()
                row = {"question": i + 1, "cluster": db, "contract": c}
                for arm, (path, slot) in zip(("fixed", "adaptive"), model_paths[1:], strict=True):
                    check_route(inputs[i], by_key[i], c, path, slot, winner)
                    row[arm] = len(path)
                for depth in range(3):
                    charged = []

                    def lookup(key):
                        assert key not in charged
                        charged.append(key)
                        return by_key[i][key]

                    rule, prefix, _, _, suffix = deploy(inputs[i], c, depth, fold[c][str(depth)],
                                                       "visible", None, lookup)
                    entry = dict(choice={"visible": rule}, probe=prefix, prefix_slot=suffix["slot"],
                                 menu={rule: suffix})
                    rec = probe_record(entry)
                    assert rec == receipt[c]["probes"][depth], (i + 1, c, "probe", depth)
                    assert rec[2] == charged
                    check_route(inputs[i], by_key[i], c, charged, rec[3], winner)
                    row[f"probe_{depth}"] = len(charged)
                for name in ("fixed", "adaptive", "probe_0", "probe_1", "probe_2"):
                    totals[c][name] += row[name]
                records.append(row)
    names = ["fixed", "adaptive", "probe_0", "probe_1", "probe_2"]
    assert [totals["G"][k] for k in names] == [2156, 2140, 1896, 1898, 1921]
    assert [totals["R"][k] for k in names] == [2786] * 5
    with (out / "lever-bills.csv").open("w", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=["question", "cluster", "contract", *names])
        writer.writeheader()
        writer.writerows(sorted(records, key=lambda r: (r["question"], r["contract"])))
    summary = {"arrivals": len(questions), "databases": len(set(clusters)), "purchases": totals,
               "matched_policy_paths": len(records) * 5}
    (out / "lever-summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(f"LEVER: matched all {summary['matched_policy_paths']:,} held-out purchase paths and delivered slots.")


if __name__ == "__main__":
    run(Path(os.environ["SQL_IDENTITY_OUTPUT"]))
