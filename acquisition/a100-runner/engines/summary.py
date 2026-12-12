"""Recompute contracts and per-cell service clocks from the completed blocks."""
from collections import defaultdict
import math
from statistics import mean
from assets import decoded
from native import identity


def percentile(values, p):
    ordered = sorted(values)
    pos = (len(ordered)-1)*p
    i = math.floor(pos)
    return ordered[i] + (pos-i)*(ordered[math.ceil(pos)]-ordered[i])


def summarize(root, stage):
    import policy
    cells, durations = defaultdict(list), defaultdict(list)
    repeats = {}
    if stage=="native":
        for suite in ("bird","spider"):
            for db in sorted((root/suite).iterdir()):
                oracle = {q["id"]:q for q in decoded(db/"oracle.json.gz")}
                for prefix in ("duck","pg"):
                    for path in sorted(db.glob(prefix+"-*.json.gz")):
                        block = decoded(path)
                        eng = block["engine"]
                        for qid, values in block["references"].items():
                            for sql, cert in values.items():
                                repeats.setdefault((suite,eng,db.name,qid,sql),[]).append(identity(cert))
                        for r in block["services"]:
                            q = oracle[r["id"]]
                            slots = q["slots"]
                            target = max(range(len(slots)), key=lambda j:(policy.f32(slots[j]["logp"]+slots[j]["prior"]),-j))
                            expected = block["references"][str(r["id"])]
                            literal = slots[r["slot"]]["literal"]
                            ref_literal = slots[target]["literal"]
                            a, b = expected[literal], expected[ref_literal]
                            exact = literal == ref_literal
                            same = exact or (a["status"] == "ok" and identity(a)==identity(b))
                            if (r["oracle_winner"],r["literal"],r["exact"],r["same_result"]) != (target,literal,exact,same):
                                raise ValueError("Native exhaustive-reference replay mismatch")
                            score_map = {s["token"]:s["logp"] for s in slots}
                            deviated=sum(s["logp"]!=score_map[s["token"]] for s in r["scores"])
                            key=suite,eng,r["arm"],1
                            cells[key].append((r["ns"],r["exact"],r["same_result"],len(r["scores"]),
                                sum(c["executed"] for c in r["reads"]),
                                sum(identity(c)!=identity(expected[c["literal"]]) for c in r["reads"]),deviated))
                            durations[key].append(r["ns"])
    result=[]
    for (suite,engine,arm,load),rows in sorted(cells.items()):
        ns, exact, same, scores, sql, cd, sd = zip(*rows)
        result.append(dict(suite=suite, engine=engine,
            arm=arm, load=load,n=len(rows),p50_ms=percentile(ns,.5)/1e6,p95_ms=percentile(ns,.95)/1e6,
            mean_ms=mean(ns)/1e6,throughput_qps=len(rows)*1e9/sum(durations[suite,engine,arm,load]),
            exact=sum(exact),same_result=sum(same),contract_mismatches=len(rows)-sum(exact if arm=="R" else same),
            score_calls=sum(scores),sql_executions=sum(sql),
            capture_differences=sum(cd),score_differences=sum(sd)))
    return dict(cells=result, repeat_reference_changes=sum(any(x!=c[0] for x in c[1:]) for c in repeats.values()),
                repeated_reference_literals=sum(len(c)>1 for c in repeats.values()))
