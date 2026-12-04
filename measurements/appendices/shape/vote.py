"""Audit recorded OmniSQL voting panels. Offline, standard library, no SQL execution."""
import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

SHAPES = ("empty", "1x1", "1xmany", "manyx1", "manyxmany", "all_error", "delivery_error", "unknown")


def load_module(path):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("vote_certificate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_ledger(path, panel):
    with gzip.open(path, "rt") as stream:
        bills = {}
        for row in csv.DictReader(stream):
            if panel == "Spider":
                if (row["size"], row["cache"], row["plan"]) != ("7", "cold", "freq"):
                    continue
                key = int(row["question"])
                bill = (int(row["g_x"]), int(row["r_x"]))
            else:
                if (row["interface"], row["order"], row["cache"]) != ("spider", "frequency", "cold"):
                    continue
                key = int(row["q"])
                bill = (int(row["G"]), int(row["R"]))
            assert key not in bills
            bills[key] = (bill, row)
    return bills


def shape(rows, width):
    if rows == 0:
        return "empty"
    if rows < 0 or width < 1:
        raise ValueError((rows, width))
    return ("1" if rows == 1 else "many") + "x" + ("1" if width == 1 else "many")


def delivered(r, target, items):
    if target["fstatus"] != "ok":
        return "delivery_error", "failed", None, None
    witnesses = [(i, v) for i, v in enumerate(items)
                 if v["full"] == target["full"] and v["fstatus"] == v["status"] == "ok"
                 and v["safe"] and not r["clock"]]
    if not witnesses and "db" in r:
        # BIRD capture.py shares full-class dictionary between its two interfaces.
        # The native BIRD interface delivers its raw string, so its recorded
        # dimensions witness even a clock-sensitive capture with the same label.
        measured = {(v["bird"]["rows"], v["bird"]["width"]) for v in r["u"]
                    if v["bird"]["full"] == target["full"] and v["bird"]["fstatus"] == "ok"}
        if measured:
            assert len(measured) == 1
            rows, width = measured.pop()
            return shape(rows, width), "observed_cross_interface_full", rows, width
    if not witnesses:
        return "unknown", "unwitnessed", None, None
    dimensions = {(v["rows"], v["width"]) for _, v in witnesses}
    assert len(dimensions) == 1
    rows, width = dimensions.pop()
    return shape(rows, width), "own" if target["safe"] else "peer", rows, width


def classify(r, panel, receipt, cert):
    slots = r["slots"]
    items = r["u"]
    if panel == "BIRD":
        items = [dict(v["spider"], shape=v["shape"]) for v in items]
    for v in items:
        v["ordered"] = r["ordered"]
    assert len(slots) == 8
    mass = Counter(items[i]["native"] for i in slots if items[i]["native"] >= 0)
    winner = next((i for i in slots if mass and mass[items[i]["native"]] == max(mass.values())), -1)
    (g, exact), archived = receipt
    if panel == "Spider":
        assert r["native_rep"] == winner
    else:
        assert int(archived["exhaustive"]) == winner
    candidates, weight, reps = cert.prepare(dict(slots=slots, u=items), "lex")
    order = sorted(range(len(weight)), key=lambda i: (-weight[i], i))
    mask = 0
    found = {}
    for n in range(len(order) + 1):
        _, g_pick, r_pick = cert.certificates(candidates, weight, mask, r["unordered_limit"] or r["clock"])
        for arm, pick in (("G", g_pick), ("R", r_pick)):
            if pick is not None and arm not in found:
                found[arm] = n, pick
        if "R" in found:
            break
        mask |= 1 << order[n]
    assert (found["G"][0], found["R"][0]) == (g, exact)
    pick = found["G"][1]
    assert exact >= g
    if panel == "BIRD":
        assert ((reps[pick] if pick >= 0 else -1), [reps[i] for i in order[:exact]]) == (int(archived["G_pick"]), list(map(int, archived["trace"].split())))
    fields = dict(panel=panel, question=r["question"] if panel=="Spider" else r["id"],
                  db=r["cluster"] if panel=="Spider" else r["db"], G=g, R=exact,
                  gap=exact-g, positive=int(exact>g), shape="all_error", raw_shape="all_error",
                  shape_source="failed", rows=None, cols=None,
                  duplicate_raw_native=0, duplicate_form_native=0, duplicate_form_full=0,
                  duplicate_eligible_form_full=0, g_text_differs=0, earlier_unread=0,
                  earlier_unread_possible=0, earlier_unread_possible_matching=0,
                  possible_texts_at_g=0, late_modal_key=int(weight[0]<max(weight)),
                  paper_delivery_eligible=0, top_shape_unequal=0, ordered=int(r["ordered"]),
                  proof_empty_width=0, proof_nonempty_distinct=0, possible_unread_at_most_one=0)
    if winner < 0:
        return fields
    target = items[winner]
    assert target["status"] == "ok"
    fields["raw_shape"] = shape(target["rows"], target["width"])
    ds, reason, rows, width = delivered(r, target, items)
    fields.update(shape=ds, shape_source=reason, rows=rows, cols=width)
    peers = [v for v in items if v["native"] == target["native"]]
    complete = [v for v in items if v["full"] == target["full"] and v["fstatus"] == "ok"]
    duplicate_form_full = len({v["form"] for v in complete})>1
    eligible = not r["clock"] and not r["unordered_limit"] and target["fstatus"]=="ok"
    fields.update(duplicate_raw_native=int(len(peers)>1),
                  duplicate_form_native=int(len({v["form"] for v in peers})>1),
                  duplicate_form_full=int(duplicate_form_full),
                  duplicate_eligible_form_full=int(duplicate_form_full and eligible),
                  paper_delivery_eligible=int(eligible),
                  top_shape_unequal=int(len({shape(v["rows"], v["width"]) for v in peers})>1))
    seen = set(order[:g])
    opts = cert.completion_winners(candidates, weight, seen)
    assert pick >= 0 and all(j>=0 for j, _ in opts)
    earlier = {j for j in range(pick) if j not in seen and candidates[j]["form"] != candidates[pick]["form"]}
    possible = {j for j,k in opts}
    potential_earlier = possible & earlier
    fields.update(g_text_differs=int(candidates[pick]["form"] != target["form"]),
                  earlier_unread=int(bool(earlier)),
                  earlier_unread_possible=int(bool(potential_earlier)),
                  earlier_unread_possible_matching=int(any(
                      candidates[j]["full"] == target["full"] >= 0 for j in potential_earlier)),
                  possible_texts_at_g=len({candidates[j]["form"] for j in possible}))
    if exact > g:
        anchor = candidates[pick]
        assert pick in seen and anchor["native"] >= 0
        distinct_unseen = {(j,k) for j,k in opts if j not in seen
                           and candidates[j]["form"] != anchor["form"]
                           and candidates[j]["lexical"] != anchor["lexical"]}
        assert distinct_unseen and all(k == anchor["native"] for j,k in distinct_unseen)
        if anchor["native_rows"] == 0:
            assert all(candidates[j]["shape"][0] == anchor["width"] > 0 for j,k in distinct_unseen)
            fields["proof_empty_width"] = 1
        else:
            assert all(candidates[j]["shape"][2] for j,k in distinct_unseen)
            assert anchor["rows"] == anchor["native_rows"] and (not r["ordered"] or anchor["rows"]<=1)
            fields["proof_nonempty_distinct"] = 1
        fields["possible_unread_at_most_one"] = int(any(candidates[j]["shape"][1] for j,k in distinct_unseen))
    assert (fields["possible_texts_at_g"]>1)==bool(fields["positive"])
    return fields


def summary(rows):
    out = dict(n=len(rows), positive=sum(r["positive"] for r in rows), extra=sum(r["gap"] for r in rows),
               G=sum(r["G"] for r in rows), R=sum(r["R"] for r in rows))
    for attr in ("duplicate_raw_native","duplicate_form_native","duplicate_form_full",
                 "duplicate_eligible_form_full","earlier_unread","earlier_unread_possible",
                 "earlier_unread_possible_matching","g_text_differs","late_modal_key",
                 "paper_delivery_eligible","top_shape_unequal","proof_empty_width","proof_nonempty_distinct",
                 "possible_unread_at_most_one","ordered"):
        out[attr] = sum(r[attr] for r in rows)
        out["positive_with_"+attr] = sum(r["positive"]*r[attr] for r in rows)
        out["extra_with_"+attr] = sum(r["gap"]*r[attr] for r in rows)
    out["positive_rate"] = out["positive"]/out["n"] if rows else None
    return out


def save_csv(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def row_rate_difference(rows, include_empty):
    one = [r for r in rows if r["shape"].startswith("1x") or include_empty and r["shape"] == "empty"]
    many = [r for r in rows if r["shape"].startswith("many")]
    a, b = sum(r["positive"] for r in one), sum(r["positive"] for r in many)
    return dict(one_positive=a, one_n=len(one), many_positive=b, many_n=len(many),
                difference_pp=100*(a/len(one)-b/len(many)) if one and many else None)


def across_databases(rows):
    databases = sorted({r["db"] for r in rows})
    comparisons = {}
    for label, include_empty in [("one_vs_many", False), ("zero_or_one_vs_many", True)]:
        by_db = {db:row_rate_difference([r for r in rows if r["db"] == db], include_empty) for db in databases}
        contrasts = [v["difference_pp"] for v in by_db.values() if v["difference_pp"] is not None]
        leave_one_out = [row_rate_difference([r for r in rows if r["db"] != db], include_empty)["difference_pp"]
                         for db in databases]
        comparisons[label] = dict(
            pooled=row_rate_difference(rows, include_empty), by_db=by_db, databases_with_both=len(contrasts),
            higher=sum(v>0 for v in contrasts), tied=sum(v==0 for v in contrasts), lower=sum(v<0 for v in contrasts),
            equal_db_difference_pp=sum(contrasts)/len(contrasts), leave_one_db_range_pp=[min(leave_one_out),max(leave_one_out)])
    return comparisons


def run(artifact, out):
    b = artifact/"new/bird-vote-transfer"
    tapes = {"Spider":(artifact/"tapes/vote.jsonl.gz", artifact/"measurements/vote.csv.gz"),
             "BIRD":(b/"tape.jsonl.gz", b/"expected/bills.csv.gz")}
    policy = artifact/"policies/voting.py"
    cert = load_module(policy)
    rows = []
    witness = {}
    by_db = []
    results = {}
    counterexample = {}
    for panel, (tape, bills) in tapes.items():
        ledger = read_ledger(bills, panel)
        cohort = []
        with gzip.open(tape,"rt") as source:
            for line in source:
                r = json.loads(line)
                if panel == "Spider" and r["size"] != 7: continue
                key = r["question"] if panel == "Spider" else r["id"]
                receipt = ledger.pop(key)
                record = classify(r, panel, receipt, cert)
                cohort.append(record)
                if panel == "BIRD" and key == 916:
                    counterexample = dict(record=record, slots=r["slots"], frequency_trace=receipt[1]["trace"],
                        G_pick=int(receipt[1]["G_pick"]), R_pick=int(receipt[1]["R_pick"]),
                        candidates=[dict(key=j, votes=r["slots"].count(j), full=v["spider"]["full"],
                                         native=v["spider"]["native"], rows=v["spider"]["rows"],
                                         distinct_rows=v["spider"]["native_rows"], width=v["spider"]["width"],
                                         known_width_pre_execution=v["shape"][0]) for j,v in enumerate(r["u"])])
        assert not ledger
        totals = summary(cohort)
        expected = (2147,77,3698,3783) if panel=="Spider" else (1534,78,4453,4538)
        assert tuple(totals[v] for v in ("n","positive","G","R")) == expected and totals["extra"] == 85
        results[panel] = {"overall":totals, "database_robustness":across_databases(cohort)}
        for field in ("shape","raw_shape"):
            results[panel][field] = {value:summary([r for r in cohort if r[field]==value]) for value in SHAPES}
        witness[panel] = dict(Counter(r["shape_source"] for r in cohort))
        for db in sorted({r["db"] for r in cohort}):
            sub = [r for r in cohort if r["db"] == db]
            for value in ("all", *SHAPES):
                stats = summary(sub if value=="all" else [r for r in sub if r["shape"]==value])
                by_db.append(dict(panel=panel, db=db, shape=value, **stats))
        rows += cohort
    out.mkdir(exist_ok=True,parents=True)
    save_csv(out/"questions.csv",rows)
    save_csv(out/"by-db.csv",by_db)
    save_csv(out/"by-shape.csv", [dict(panel=panel, shape=shape, **numbers)
                                  for panel, bundle in results.items() for shape,numbers in bundle["shape"].items()])
    (out/"counterexample-bird-916.json").write_text(json.dumps(counterexample,indent=2)+"\n")
    (out/"results.json").write_text(json.dumps(dict(panels=results,shape_sources=witness),indent=2)+"\n")
    files = [policy, *[p for ab in tapes.values() for p in ab]]
    (out/"input-sha256.txt").write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(artifact)}\n" for p in files))
    for panel,p in results.items():
        print(panel, "shape | n | positive | extra | multi-text full match | positive with full match | earlier possible | earlier possible matching")
        for k,v in p["shape"].items():
            print(k, *(v[f] for f in ("n","positive","extra","duplicate_form_full","positive_with_duplicate_form_full","earlier_unread_possible","earlier_unread_possible_matching")))
    print("shape witnesses",witness)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, required=True, help="Unpacked reviewer artifact root")
    parser.add_argument("--out", type=Path, required=True, help="Audit output directory")
    args = parser.parse_args()
    run(args.artifact, args.out)
