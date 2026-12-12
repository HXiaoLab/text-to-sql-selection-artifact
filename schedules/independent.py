"""Rebuild LEVER prefix decisions/folds independently and verify recorded voting decisions."""
import argparse
import csv
from collections import Counter,defaultdict
import gzip
import json
import math
from pathlib import Path
import struct
from common import lines


def csv_rows(path):
    with gzip.open(path,"rt") as f:return list(csv.DictReader(f))


def f32(x):return struct.unpack("f",struct.pack("f",x))[0]


def slack_ulp(x):
    i=struct.unpack("I",struct.pack("f",abs(x)))[0]
    return 2*(struct.unpack("f",struct.pack("I",i+1))[0]-abs(x))


def solve(q):
    priors=[f32(x["prior"]) for x in q["slots"]]; keys=q["tokens"]; uu=list(dict.fromkeys(keys))
    members={key:[j for j,k in enumerate(keys) if k==key] for key in uu}
    score={k:q["slots"][ls[0]]["logyes"] for k,ls in members.items()}
    values=[f32(p+score[k]) for p,k in zip(priors,keys)]
    labels={"R":[x["sha"] for x in q["slots"]],"G":[("answer",s["ord"]) if s["status"]=="ok" and not s["unordered_limit"] and not s["volatile"] else ("text",s["sha"]) for s in q["slots"]]}
    n=len(keys);ref=max(range(n),key=lambda j:(values[j],-j))
    order=list(dict.fromkeys(keys[j] for j in sorted(range(n), key=lambda j:(-priors[j],j))))
    prefixes={"G":[],"R":[]}
    for i in range(len(order)+1):
        paid=set(order[:i])
        seen=[j for j,k in enumerate(keys) if k in paid]
        inc=max(seen,key=lambda j:(values[j],-j),default=None)
        possible=[inc] if inc is not None else []
        for k in order[i:]:
            group=members[k]
            top=max(priors[j] for j in group)
            tol=math.inf if inc is None else slack_ulp(max(abs(values[inc]),abs(top)))
            for offset,j in enumerate(group):
                if any(priors[earlier]>=priors[j] for earlier in group[:offset]):continue
                if top-priors[j]>tol:continue
                if inc is not None and (priors[j],-j)<=(values[inc],-inc):continue
                possible.append(j)
        for g,labs in labels.items():
            if prefixes[g] and prefixes[g][-1][2]:continue
            done=len({labs[j] for j in possible})==1
            pick=min(possible) if done else inc
            margin=None if done or inc is None else max(priors[j] for j in possible if j!=inc and labs[j]!=labs[inc])-values[inc]
            prefixes[g].append((i,pick,done,margin))
        if all(v[-1][2] for v in prefixes.values()):break
    return labels,ref,prefixes


def options(seq,g,family):
    params=[None,*range(50,0,-1)] if family=="topk" else [None,0,.001,.003,.01,.03,.1,.3,1,3,10,math.inf]
    answers={}
    for order,param in enumerate(params):
        name="exact" if param is None else str(param)
        for paid,who,exact,slack in seq[g]:
            if exact or (paid and param is not None and (paid>=param if family=="topk" else slack<=param)):
                answers[name]=(paid,who,order)
                break
    return answers


def verify_approx(a,results,inputs):
    records=csv_rows(results/"approx-questions.csv.gz")
    folds=list(csv.DictReader((results/"approx-folds.csv").open()))
    outcomes={}
    for panel,file in [("Spider",a/"tapes/lever.jsonl.gz"),("BIRD",inputs/"bird-transfer.jsonl.gz")]:
        gold=list(lines(inputs/"spider-gold.jsonl.gz")) if panel=="Spider" else None
        for j,q in enumerate(lines(file)):
            db=q["db"] if gold is None else gold[j]["db"]
            ex=[s["ex"] for s in q["slots"]] if gold is None else gold[j]["ex"]
            tags,ref,sequence=solve(q)
            opts={(g,f):options(sequence,g,f) for g in ("G",) for f in ("topk","margin")}
            outcomes[panel,str(q["question"])]=(db,tags,ref,opts,ex)
    for r in records:
        db,labels,ref,opts,ex=outcomes[r["panel"],r["question"]];g=r["goal"]
        family=r["family"] if r["family"]!="exact" else "topk"
        p,who,_=opts[g,family][r["parameter"]]
        assert (db,p,who,ref)==(r["db"],int(r["paid"]),int(r["slot"]),int(r["ref_slot"]))
        assert all(int(r[c+"_miss"])==(labels[c][who]!=labels[c][ref]) for c in "GR")
        assert r["new_EX"]==("" if ex[who] is None else str(ex[who]))
        assert r["ref_EX"]==("" if ex[ref] is None else str(ex[ref]))
    # Independent aggregations, no test labels used in model selection.
    cells=defaultdict(lambda:defaultdict(lambda:[0,0,0]))
    for (panel,_),(db,labels,ref,opts,ex) in outcomes.items():
        for (g,f),choices in opts.items():
            for param,(paid,s,rank) in choices.items():
                for group in (db,None):
                    cell=cells[panel,group,g,f][param]
                    cell[0]+=paid;cell[1]+=int(labels[g][s]!=labels[g][ref]);cell[2]=rank
    for r in folds:
        panel,db,g,f=(r[k] for k in ("panel","db","goal","family"))
        fitting={}
        for param,(all_p,all_e,rank) in cells[panel,None,g,f].items():
            p,e,_=cells[panel,db,g,f][param]
            if (all_e-e)*100<=int(r["budget"])*int(r["n_train"]):
                fitting[param]=(all_p-p,all_e-e,rank)
        best=min(fitting,key=fitting.get);assert best==r["selected"]
        assert fitting[best][:2]==(int(r["train_purchases"]),int(r["train_misses"]))
    return dict(question_decisions=len(records),LODO_selections=len(folds),pools=len(outcomes))


def verify_vote(a,results):
    vote={(r["panel"],r["question"],r["order"]):r for r in csv_rows(results/"vote-questions.csv.gz")}
    counts=Counter()
    def check(panel,q,order,g,r):
        row=vote[panel,str(q),order]
        assert (int(row["G"]),int(row["R"]))==(g,r),(panel,q,order,g,r)
        counts[panel]+=1
    for r in csv_rows(a/"tapes/vote-expected.csv.gz"):
        check(r["panel"], r["question"], r["order"], int(r["G"]), int(r["R"]))
    assert sum(counts.values()) == 15950 and len(vote)==24538
    return dict(source_ledger_matches=sum(counts.values()),by_panel=dict(counts),rows=len(vote))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("artifact", "results", "inputs"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    report = {"approx": verify_approx(args.artifact, args.results, args.inputs),
              "voting": verify_vote(args.artifact, args.results)}
    (args.results / "independent.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
