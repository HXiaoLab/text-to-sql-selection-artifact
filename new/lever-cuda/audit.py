"""Independent remote replay of archived hashed identities, acquired values and timing statistics."""
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
from statistics import mean, median
import struct
import sys

def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]

def percentile(v, p):
    s = sorted(v)
    pos = (len(s)-1)*p
    low = math.floor(pos)
    return s[low] + (s[min(low+1, len(s)-1)]-s[low])*(pos-low)

def clusters(delta, qs):
    if not qs:
        return {}
    db = defaultdict(list)
    for q in qs:
        db[q["db"]].append(q[delta])
    units = [(sum(v),len(v)) for v in db.values()]
    rng = random.Random(20261201)
    distribution = []
    for _ in range(10000):
        resample = rng.choices(units, k=len(units))
        distribution.append(sum(a for a,n in resample)/sum(n for a,n in resample))
    vals = [q[delta] for q in qs]
    return {"n":len(qs),"dbs":len(db),"mean":mean(vals),"median":median(vals),
            "p95":percentile(vals,.95),"positive":sum(v>0 for v in vals),
            "cluster95":[percentile(distribution,.025),percentile(distribution,.975)]}

def analyze(folder):
    panel = json.loads((folder/"panel.json").read_bytes())
    env = json.loads((folder/"environment.json").read_bytes())
    recs = [json.loads(z) for z in (folder/"services.jsonl").read_text().splitlines()]
    assert len(recs)==5*len(panel) and len(set(q["id"] for q in panel))==len(panel)
    assert sorted(Counter(q["db"] for q in panel).values())==[3]+[4]*19
    qout, absnoise, refms = [], [], []
    times = defaultdict(list)
    counts = Counter()
    for pos,row in enumerate(panel):
        ref,*svc = recs[pos*5:pos*5+5]
        assert all(r["id"]==row["id"] and r["db"]==row["db"] for r in [ref,*svc])
        assert ref["kind"]=="exhaustive"
        slots = ref["header"]
        keys = [s["input"] for s in slots]
        logp = ref["logp"]
        assert len(logp)==len(slots) and all(math.isfinite(l) and l<=0 for l in logp)
        by_input = {}
        for k,p in zip(keys,logp,strict=True):
            assert by_input.setdefault(k,p)==p
        assert len(by_input)==ref["V"]==len(ref["forward_ms"])
        native = max(range(len(slots)),key=lambda j:f32(f32(slots[j]["prior"])+logp[j]))
        assert native==ref["target"]
        goal = slots[native]
        arms = defaultdict(list)
        for r in svc:
            assert r["kind"]=="clock" and r["X"]==0
            arm = r["arm"]
            d = slots[r["selected"]]
            same = d["sql"]==goal["sql"]
            assert same==r["same_literal"]
            assert same or (arm=="G" and d["output"][0]==goal["output"][0]=="ok" and d["output"]==goal["output"])
            trace = r["trace"]
            assert len(trace)==len(set(keys[j] for j in trace))==r["V"]==len(r["forward_ms"])
            assert [logp[j] for j in trace]==r["logp"]
            priority = sorted(range(len(slots)), key=lambda j:-slots[j]["prior"])
            order = list(dict.fromkeys(keys[j] for j in priority))
            assert [keys[j] for j in trace]==order[:len(trace)]
            arms[arm].append(r)
            times[arm].append(r["ms"])
            counts[arm+"_V"] += len(trace)
            counts["timed_matching_values"] += len(trace)
            counts["fidelity_checks"] += 1
        pattern = "".join(r["arm"] for r in svc)
        assert pattern == ("GRRG" if pos%2==0 else "RGGR")
        for arm,arr in arms.items():
            assert len(arr)==2 and arr[0]["trace"]==arr[1]["trace"] and arr[0]["selected"]==arr[1]["selected"]
            absnoise.append(abs(arr[0]["ms"]-arr[1]["ms"]))
        a,b = arms["G"],arms["R"]
        g,r = a[0]["V"],b[0]["V"]
        gms,rms = mean(z["ms"] for z in a),mean(z["ms"] for z in b)
        ans = {"id":row["id"],"db":row["db"],"order":pattern,"G":g,"R":r,
               "G_ms":gms,"R_ms":rms,"delta_V":r-g,"delta_ms":rms-gms,
               "different_path":a[0]["trace"]!=b[0]["trace"],
               "different_literal":not a[0]["same_literal"]}
        qout.append(ans)
        counts["changed_historical_winner"] += native!=ref["historical"]
        counts["alternate_sql_questions"] += ans["different_literal"]
        counts["slots"] += len(slots)
        counts["unique_sql_per_question"] += ref["sql_unique"]
        counts["unique_vectors_per_question"] += ref["V"]
        counts["successful_slots"] += sum(s["status"]=="ok" for s in slots)
        counts["opaque_slots"] += sum(s["output"][0]=="raw" for s in slots)
        counts["empty_slots"] += sum(s["rows"]==0 for s in slots)
        counts["historical_cache_disagreements"] += sum(not s["historical_output_equal"] for s in slots)
        counts["questions_with_cache_difference"] += any(not s["historical_output_equal"] for s in slots)
        counts["render_tokenize_ms"] += ref["prepare_ms"]
        counts["sql_cache_ms"] += ref["sql_cache_ms"]
        refms.append(ref["ms"])
    strata = {
        "all":qout, "same_path":[q for q in qout if not q["different_path"]],
        "different_path":[q for q in qout if q["different_path"]],
        "zero_start_advantage":[q for q in qout if q["R"]>q["G"]==0],
        "positive_start_advantage":[q for q in qout if q["R"]>q["G"]>0],
        "GRRG":qout[::2], "RGGR":qout[1::2],
    }
    return {"questions":qout,"counts":dict(counts),"environment":env,
            "elapsed_reference_ms":sum(refms),
            "arm":{k:{"requests":len(v),"mean_ms":mean(v),"median_ms":median(v),"p95_ms":percentile(v,.95)} for k,v in times.items()},
            "repeat_abs_ms":{"median":median(absnoise),"p95":percentile(absnoise,.95)},
            "strata":{k:{f:clusters(f,group) for f in ("delta_ms","delta_V")} for k,group in strata.items()},
            "hashes":{p:hashlib.sha256((folder/p).read_bytes()).hexdigest() for p in ["services.jsonl","environment.json","panel.json"]}}

if __name__=="__main__":
    folder=Path(sys.argv[1])
    (folder/"summary.json").write_text(json.dumps(analyze(folder),indent=2,sort_keys=True)+"\n",encoding="utf-8")
