"""Compact public table derived on the worker from its checked numerical receipt."""
import collections
import json
from pathlib import Path
from statistics import mean
import sys

def table(folder, s):
    raw = [json.loads(v) for v in (folder/"services.jsonl").read_text().splitlines()]
    qrows = s["questions"]
    dbs = sorted({q["db"] for q in qrows})
    by_db = []
    for db in dbs:
        q = [r for r in qrows if r["db"]==db]
        by_db.append({"database":db,"questions":len(q),"G":sum(r["G"] for r in q),
                      "R":sum(r["R"] for r in q),"mean_R_minus_G_ms":mean(r["delta_ms"] for r in q)})
    statuses = collections.Counter(z["status"] for r in raw if r["kind"]=="exhaustive" for z in r["header"])
    output = {"counts":s["counts"],"arm":s["arm"],"strata":s["strata"],"noise":s["repeat_abs_ms"],
              "reference_ms":s["elapsed_reference_ms"],"environment":s["environment"],
              "per_database":by_db, "status_by_slot":dict(statuses),
              "within_question_counts":{"G_zero":sum(q["G"]==0 for q in qrows),
                                        "R_zero":sum(q["R"]==0 for q in qrows)}}
    return output
