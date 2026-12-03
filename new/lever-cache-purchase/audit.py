"""Rebuild all reported physical-service estimates from reduced public logs.

Run python3 audit.py records.zip . Requires only Python 3.10+ and NumPy.
"""
import argparse
import hashlib
from collections import Counter, defaultdict
import itertools
import json
import random
from pathlib import Path
import struct
from zipfile import ZipFile
import numpy as np

ARMS=("R","C","S","U")
STATES=("empty","partial","all")

def f32(value):
    return struct.unpack("<f",struct.pack("<f",value))[0]

def audited(package):
    with ZipFile(package) as z:
        manifest=dict(line.split("  ",1)[::-1] for line in z.read("SHA256SUMS").decode().splitlines())
        assert sorted(manifest)==sorted(n for n in z.namelist() if n!="SHA256SUMS")
        assert all(hashlib.sha256(z.read(n)).hexdigest()==v for n,v in manifest.items())
        def get(name): return json.loads(z.read(name))
        def lines(name): return [json.loads(line) for line in z.read(name).splitlines()]
        refs={r["id"]:r for r in lines("reference.jsonl")}
        assert len(refs)==100 and len(set(r["db"] for r in refs.values()))==19
        allrows={}
        builds={}
        flags={}
        attempts=sorted(n.split("-")[0] for n in z.namelist() if n.endswith("-integrity.json"))
        for tag in attempts:
            integrity=get(tag+"-integrity.json")
            flags[tag]=integrity
            groups=lines(tag+"-services.jsonl")
            assert len(groups)==1200
            expected=[]
            for q in sorted(refs):
                order=list(itertools.product(STATES,ARMS))
                random.Random(20261202+q).shuffle(order)
                if tag.startswith("r1"):order.reverse()
                expected.extend((q,s,a,pos) for pos,(s,a) in enumerate(order))
            assert [(r["id"],r["state"],r["arm"],r["position"]) for r in groups]==expected
            rows={}
            for row in groups:
                qid,arm,s=row["id"],row["arm"],row["state"]
                r=refs[qid]
                slots=r["slots"]
                w=max(range(len(slots)),key=lambda j:(f32(slots[j]["prior"]+slots[j]["logp"]),-j))
                assert w==r["winner"] and all(s["logp"]<=0 for s in slots)
                scorekeys=[s["token"] for s in slots]
                true=slots[w]
                for phase in ("initial","revisit"):
                    sv=row[phase]
                    sel=slots[sv["slot"]]
                    assert not sv["memo"] and sel["literal"]==sv["literal"]
                    faithful=(sel["literal"]==true["literal"] or (arm!="R" and sel["status"]==true["status"]=="ok" and sel["result"]==true["result"]))
                    assert faithful,(qid,tag,s,arm,phase)
                    assert all(p["logp"]==slots[p["slot"]]["logp"] for p in sv["forwards"])
                    assert len({scorekeys[p["slot"]] for p in sv["forwards"]})==len(sv["forwards"])
                    assert all(p["ms"]>=0 for p in sv["forwards"])
                    if arm in ("C","R"): assert not sv["captures"]
                    if arm=="S": assert len(sv["captures"])<=2
                    for p in sv["captures"]:
                        assert p["status"]==slots[p["slot"]]["status"]
                        assert p["cells"]==sum(p["types"])
                assert row["memo"]["memo"] and row["memo"]["literal"]==row["initial"]["literal"]
                key=qid,s,arm
                assert key not in rows
                rows[key]=row
            assert set(rows)==set(itertools.product(refs,STATES,ARMS))
            allrows[tag]=rows
            records=get(tag+"-build.json")
            for b in records:
                for q in b["rows"]:
                    for p in q["items"]:
                        assert p["status"]==refs[q["id"]]["slots"][p["slot"]]["status"]
            builds[tag]={b["state"]:b for b in records}
        chosen=[]
        for rep in (0,1):
            clean=[t for t in attempts if t.startswith(f"r{rep}") and not flags[t]["flags"]]
            if not clean: raise ValueError(f"replicate {rep} has no verified trial")
            chosen.append(clean[0])
        env=get("environment.json")
        gpu=lines("gpu.jsonl")
    return refs,allrows,builds,flags,chosen,env,gpu

def summaries(package):
    refs,allrows,builds,flags,tags,env,gpu=audited(package)
    from verify_paths import replay
    path_checks=replay(package,refs,allrows,builds)
    ids=sorted(refs)
    dbs=sorted(set(r["db"] for r in refs.values()))
    membership=np.array([[refs[q]["db"]==db for q in ids] for db in dbs],dtype=int)
    rng=np.random.default_rng(20261202)
    resampled=rng.integers(0,len(dbs),(10000,len(dbs)))
    weights=np.array([np.bincount(draw,minlength=len(dbs)) for draw in resampled]) @ membership
    totals=weights.sum(axis=1)
    def ci(values):
        values=np.asarray(values)
        return [float(values.mean()),*map(float,np.percentile((weights@values)/totals,[2.5,97.5]))]
    def fields(s,arm,phase,fn,which=None):
        return np.mean([[fn(allrows[t][q,s,arm][phase]) for q in ids] for t in (which or tags)],axis=0)
    def ms(s,arm,phase="initial",which=None):
        return fields(s,arm,phase,lambda o:o["ms"],which)
    def cohort_setup(s,which=None):
        arrays=[]
        for t in (which or tags):
            b=builds[t][s]
            qcost={x["id"]:x["ms"] for x in b["rows"]}
            residual=b["ms"]-sum(qcost.values())
            arrays.append([qcost.get(q,0)+residual/len(ids) for q in ids])
        return np.mean(arrays,axis=0)
    def num(v):return float(np.sum(v))
    def pool(s,a,phase):return [allrows[t][q,s,a][phase] for t in tags for q in ids]
    def mean_counts(s,a,phase,item):
        return num(fields(s,a,phase,lambda x:len(x[item])))
    first=ms("empty","R")
    results={}
    for state in STATES:
        arms={}
        for arm in ARMS:
            paid=ms(state,arm)
            steps=pool(state,arm,"initial")
            caps=[p for x in steps for p in x["captures"]]
            arms[arm]=dict(
                mean=float(paid.mean()),scale100_ms=num(paid),p50=float(np.median(paid)),
                p95=float(np.percentile(paid,95)),p99=float(np.percentile(paid,99)),
                V=mean_counts(state,arm,"initial","forwards"),X=mean_counts(state,arm,"initial","captures"),
                X_exec=sum(p["executed"] for p in caps)/len(tags),
                demand_ms=sum(p["ms"] for p in caps)/len(tags),
                material_bytes=sum(p["material_bytes"] for p in caps)/len(tags),
                entry_bytes=sum(p["entry_bytes"] for p in caps)/len(tags),
                status_counts={k:v/len(tags) for k,v in Counter(p["status"] for p in caps).items()},
                gates={k:sum(x["gates"].get(k,0) for x in steps)/len(tags) for k in {k for x in steps for k in x["gates"]}},
                memo_ms=num(ms(state,arm,"memo")),revisit_ms=num(ms(state,arm,"revisit")),
                revisit_V=mean_counts(state,arm,"revisit","forwards"),revisit_X=mean_counts(state,arm,"revisit","captures"),
                prior_cert_present=sum(x["prior_key_hits"] for x in steps)/len(tags),
                prior_score_present=sum(len(x["score_hits"]) for x in steps)/len(tags),
                delta_R=ci(paid-ms(state,"R")),delta_C=ci(paid-ms(state,"C")),
                delta_U=ci(paid-ms(state,"U")),delta_R0_allin=ci((paid-first)+(cohort_setup(state)-cohort_setup("empty"))),
                delta_U0_allin=ci((paid-ms("empty","U"))+(cohort_setup(state)-cohort_setup("empty"))),
                delta_U0_H2=ci((paid-ms("empty","U"))+(cohort_setup(state)-cohort_setup("empty"))
                               +(ms(state,arm,"revisit")-ms("empty","U","revisit"))),
                memo_hit_count=sum(x["memo"] for x in pool(state,arm,"memo"))/len(tags))
            horiz={}
            if arms[arm]["revisit_X"]==0:
                for h in (1,2,4,8,16,32,64,128):
                    net=(paid-first)+(cohort_setup(state)-cohort_setup("empty"))+(h-1)*(ms(state,arm,"revisit")-ms("empty","R","revisit"))
                    horiz[h]=ci(net)
            else:
                for h in (1,2):
                    net=(paid-first)+(cohort_setup(state)-cohort_setup("empty"))+(h-1)*(ms(state,arm,"revisit")-ms("empty","R","revisit"))
                    horiz[h]=ci(net)
            arms[arm]["H_netcost_CI"]=horiz
            arms[arm]["first_H_advantage"]=next((h for h,v in horiz.items() if v[2]<0),None)
        usage={}
        for t in tags:
            b=builds[t][state]
            items=[p for r in b["rows"] for p in r["items"]]
            usage[t]=dict(ms=b["ms"],entries=b["entries"],executed=sum(p["executed"] for p in items),
                          wire_bytes=sum(p["material_bytes"] for p in items),cache_bytes=sum(p["entry_bytes"] for p in items),
                          value_bytes=sum(p["value_bytes"] for p in items),rows=sum(p["rows"] for p in items),
                          cells=sum(p["cells"] for p in items),statuses=dict(Counter(p["status"] for p in items)))
        diff={}
        for t in tags:
            sq=allrows[t]
            diff[t]=dict(
                S_C_trace_diff=[q for q in ids if [r["slot"] for r in sq[q,state,"S"]["initial"]["forwards"]]!=[r["slot"] for r in sq[q,state,"C"]["initial"]["forwards"]]],
                S_C_output_diff=[q for q in ids if sq[q,state,"S"]["initial"]["literal"]!=sq[q,state,"C"]["initial"]["literal"]],
                S_bought=[q for q in ids if sq[q,state,"S"]["initial"]["captures"]],
                S_R_literal_diff=[q for q in ids if sq[q,state,"S"]["initial"]["literal"]!=sq[q,state,"R"]["initial"]["literal"]])
        results[state]=dict(arms=arms,setup=usage,differences=diff)
    lit=Counter()
    for q,r in refs.items():
        for k in {s["literal"] for s in r["slots"]}:lit[r["db"],k]+=1
    first_tags=["r0a0","r1a0"]
    valid=[s for s in gpu if "util_pct" in s]
    return dict(environment=env,independently_replayed_paths=path_checks,requests=len(ids),db_counts={d:sum(membership[i]).item() for i,d in enumerate(dbs)},
                slots=sum(len(r["slots"]) for r in refs.values()),alltags=flags,selected=tags,states=results,
                first_attempt_primary=ci(ms("empty","S",which=first_tags)-ms("empty","R",which=first_tags)),
                recurring_literal_keys=sum(n>1 for n in lit.values()),cross_question_literal_occurrences=sum(n-1 for n in lit.values()),
                gpu=dict(samples=len(valid),errors=len(gpu)-len(valid),other_compute=sum(r["other_compute"]>0 for r in valid),
                         util_range=[min(s["util_pct"] for s in valid),max(s["util_pct"] for s in valid)] if valid else None))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("package",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    data=json.dumps(summaries(args.package),indent=2,sort_keys=True)+"\n"
    if args.out: args.out.write_text(data,encoding="utf-8")
    else: print(data,end="")
