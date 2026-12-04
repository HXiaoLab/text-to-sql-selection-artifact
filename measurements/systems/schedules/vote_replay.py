"""Compare charged source, multiplicity, and first-key then multiplicity on every voting panel."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path
import random
from common import intervals, lines, module, save_csv

ORDERS = ("frequency","first_frequency","source")
PUBLIC = ("form","lexical","shape","safe","ordered","numeric")


def pools(a):
    base=module(a/"policies/voting.py","paper_vote").certificates
    table=module(a/"new/tableqa-extension/certificates.py","table_vote").certificates
    du=module(a/"new/third-vote/certificates.py","du_vote").certificates
    def sqlite(panel, q, u, i, db):
        reps={}
        for j in q["slots"]:
            reps.setdefault(u[j]["lexical"],j)
            old=u[reps[u[j]["lexical"]]]
            assert (old["native"],old["full"]) == (u[j]["native"],u[j]["full"])
        keys={k:i for i,k in enumerate(reps)}
        slots=[keys[u[j]["lexical"]] for j in q["slots"]]
        return panel,i,db,base,slots,[dict(u[j],ordered=q["ordered"]) for j in reps.values()],q["clock"] or q["unordered_limit"]
    for q in lines(a/"tapes/vote.jsonl.gz"):
        yield sqlite(f"Spider/OmniSQL-{q['size']}B/8",q,q["u"],q["question"],q["cluster"])
    for q in lines(a/"new/dpc-cross-generator/observations.jsonl.gz"):
        name="DPC-Qwen7B" if q["generator"]=="dpc" else "OmniSQL-7B"
        yield sqlite(f"Spider/{name}/5",q,q["u"],q["id"],q["db"])
    for q in lines(a/"new/bird-vote-transfer/tape.jsonl.gz"):
        for view in ["spider","bird"]:
            u=[dict(o[view],shape=o["shape"]) for o in q["u"]]
            yield sqlite(f"BIRD/OmniSQL-7B/8/{view}",q,u,q["id"],q["db"])
    def external(q,panel):
        obs=[]
        for i,status in enumerate(q["status"]):
            ok=status=="ok"
            one=dict(form=i,lexical=i,shape=q["shape"][i],safe=True,ordered=q["order_sensitive"],
                     native=q["weak"][i] if ok else -1, full=q["full"][i] if ok else -1,
                     native_rows=q["nweak"][i] if ok else 0, rows=q["nrows"][i],width=q["width"][i])
            if "numeric" in q:
                one["numeric"]=q["numeric"][i]
            obs.append(one)
        return panel,q["question"],q["cluster"],du if "numeric" in q else table,q["slots"],obs,q["dynamic"]
    for q in lines(a/"tapes/external.jsonl.gz"):
        yield external(q,{"TableQA":"TableQA/two-submissions","TableQA-8":"TableQA/MLX-32","Spider2":"Spider2Lite/OmniSQL-7B/8"}[q["panel"]])
    for rel in ["new-96.jsonl","confirmation/new-64.jsonl"]:
        for q in lines(a/"new/tableqa-extension"/rel):
            yield external(q,"TableQA/CUDA-160")
    for q in json.loads((a/"new/third-vote/recorded/execution.json").read_bytes()):
        yield external(q,"DuSQL/48")


def replay(pool, seed):
    panel,qid,db,cert,slots,obs,dynamic=pool
    weights=[slots.count(j) for j in range(len(obs))]
    native_mass=Counter(obs[j]["native"] for j in slots if obs[j]["native"]>=0)
    best=max(native_mass.values(),default=0)
    rep=next((j for j in slots if native_mass.get(obs[j]["native"],0)==best and best),-1)
    fallback=rep<0
    ref=seed.choice(slots) if fallback and panel.endswith("/bird") else rep
    first_wins=rep>=0 and obs[slots[0]]["native"]==obs[rep]["native"]
    public=[{k:o[k] for k in PUBLIC if k in o} for o in obs]
    @lru_cache(None)
    def stop(mask):
        gated=[o if mask&(1<<i) else public[i] for i,o in enumerate(obs)]
        return cert(gated,weights,mask,dynamic)[1:]
    freq=sorted(range(len(weights)),key=lambda j:(-weights[j],j))
    first=slots[0]
    result=[]
    for name,order in zip(ORDERS,[freq,[first]+[j for j in freq if j!=first],list(range(len(obs)))]):
        mask=0
        decisions={}
        for step in range(len(order)+1):
            for endpoint,pick in zip("GR",stop(mask)):
                if pick is None or endpoint in decisions:continue
                if pick<0:
                    assert fallback and mask==(1<<len(obs))-1
                    identity=ref
                else:
                    assert not fallback
                    identity=pick
                    assert (obs[pick]["form"]==obs[ref]["form"] or
                            (endpoint=="G" and not dynamic and obs[pick]["full"]==obs[ref]["full"]>=0)), (panel,qid)
                decisions[endpoint]=(step,identity)
            if "R" in decisions:break
            mask |= 1<<order[step]
        g,gs=decisions["G"];r,rs=decisions["R"]
        assert 0<=g<=r and (not first_wins or name=="frequency" or r==g), (panel,qid)
        result.append(dict(panel=panel,question=qid,cluster=db,order=name,slots=len(slots),keys=len(obs),
                           first=first,first_win=int(first_wins),all_fail=int(fallback),exhaustive_slot=ref,
                           G_pick=gs,R_pick=rs,G=g,R=r,gap=r-g,premium=int(r>g)))
    for row in result:
        row["G_change"]=row["G"]-result[0]["G"]
        row["R_change"]=row["R"]-result[0]["R"]
    return result


def main(a,out):
    groups=defaultdict(list);rng=random.Random(42);data=[]
    for pool in pools(a):
        rows=replay(pool,rng)
        for r in rows:groups[r['panel'],r['order']].append(r)
        data.extend(rows)
    out.mkdir(exist_ok=True,parents=True)
    save_csv(out/"vote-questions.csv.gz",data)
    summary=[]
    for (panel,order),rows in groups.items():
        fields=["G","R","gap","G_change","R_change"]
        ci=intervals(rows,"cluster",fields)
        row=dict(panel=panel,order=order,n=len(rows),clusters=len({r["cluster"] for r in rows}),
                 first_wins=sum(r["first_win"] for r in rows),fallback=sum(r["all_fail"] for r in rows),
                 premium_q=sum(r["premium"] for r in rows),premium_first_wins=sum(r["first_win"]*r["premium"] for r in rows))
        for k in fields:
            row[k]=sum(r[k] for r in rows)
            row[k+"_per100"]=round(100*row[k]/len(rows),5)
            row[k+"_ci_lo"],row[k+"_ci_hi"]=ci[k]
        summary.append(row)
    save_csv(out/"vote-summary.csv",summary)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("artifact",type=Path);p.add_argument("out",type=Path)
    args=p.parse_args();main(args.artifact.resolve(),args.out)
