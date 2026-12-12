"""Compare frequency first with executing the candidate at position 1 first."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path
import random
from common import intervals, lines, module, save_csv

ORDERS = ("frequency","first_frequency")
PUBLIC = ("form","lexical","shape","safe","ordered","numeric")


def pools(a):
    base=module(a/"policies/voting.py","paper_vote").certificates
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
    for q in lines(a/"tapes/spider-five.jsonl.gz"):
        name="DPC-Qwen7B" if q["generator"]=="dpc" else "OmniSQL-7B"
        yield sqlite(f"Spider/{name}/5",q,q["u"],q["id"],q["db"])
    for q in lines(a/"tapes/bird-vote.jsonl.gz"):
        u=[dict(o["spider"],shape=o["shape"]) for o in q["u"]]
        yield sqlite("BIRD/OmniSQL-7B/8/spider",q,u,q["id"],q["db"])


def replay(pool, seed):
    panel,qid,db,cert,slots,obs,dynamic=pool
    weights=[slots.count(j) for j in range(len(obs))]
    native_mass=Counter(obs[j]["native"] for j in slots if obs[j]["native"]>=0)
    best=max(native_mass.values(),default=0)
    rep=next((j for j in slots if native_mass.get(obs[j]["native"],0)==best and best),-1)
    fallback=rep<0
    ref=rep
    first_wins=rep>=0 and obs[slots[0]]["native"]==obs[rep]["native"]
    public=[{k:o[k] for k in PUBLIC if k in o} for o in obs]
    @lru_cache(None)
    def stop(mask):
        gated=[o if mask&(1<<i) else public[i] for i,o in enumerate(obs)]
        return cert(gated,weights,mask,dynamic)[1:]
    freq=sorted(range(len(weights)),key=lambda j:(-weights[j],j))
    first=slots[0]
    result=[]
    for name,order in zip(ORDERS,[freq,[first]+[j for j in freq if j!=first]]):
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
                           G_pick=gs,R_pick=rs,G=g,R=r,gap=r-g,extra=int(r>g)))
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
                 extra_questions=sum(r["extra"] for r in rows),extra_first_wins=sum(r["first_win"]*r["extra"] for r in rows))
        for k in fields:
            row[k]=sum(r[k] for r in rows)
            row[k+"_per100"]=round(100*row[k]/len(rows),5)
            row[k+"_ci_lo"],row[k+"_ci_hi"]=ci[k]
        summary.append(row)
    assert len(summary)==12 and len(data)==2*(2147*5+1534)
    for row in summary:
        if row["panel"]=="BIRD/OmniSQL-7B/8/spider": assert row["fallback"]==7
    save_csv(out/"vote-summary.csv",summary)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("artifact",type=Path);p.add_argument("out",type=Path)
    args=p.parse_args();main(args.artifact.resolve(),args.out)
