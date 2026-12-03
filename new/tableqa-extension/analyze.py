"""Cold bills, complete delivery, exact rare-event bounds and within-stratum cluster uncertainty."""
from collections import Counter, defaultdict
from functools import lru_cache
import json
from math import comb, floor
from pathlib import Path
import random
from statistics import mean
from certificates import certificates

def rows(path):
    return [json.loads(s) for s in path.read_bytes().splitlines()]

def bill(q, key, endpoint, order):
    raw=list(range(len(q["weak"])))
    mapping=raw if key=="literal" else q["lexical"]
    keys=list(dict.fromkeys(mapping))
    original=[mapping.index(k) for k in keys]
    pool=[keys.index(mapping[i]) for i in q["slots"]]
    weights=[pool.count(j) for j in range(len(keys))]
    observations=[]
    blanks=set(q["blank"])
    for j,i in enumerate(original):
        allowed=q["status"][i]=="ok" and (endpoint=="native" or (i not in blanks and q["width"][i]>0))
        observations.append({"form":j,"lexical":j,"ordered":q["order_sensitive"],"shape":q["shape"][i],
            "safe":True,"native":q["weak"][i] if allowed else -1,"full":q["full"][i] if allowed else -1,
            "native_rows":q["nweak"][i] if allowed else 0,"rows":q["nrows"][i],"width":q["width"][i]})
    # Compute full vote by original positions as an independent reference for the two endpoints.
    native_groups=Counter(observations[i]["native"] for i in pool if observations[i]["native"]>=0)
    best=max(native_groups.values(),default=0)
    winner=next((i for i in pool if observations[i]["native"]>=0 and native_groups[observations[i]["native"]]==best),-1)
    mask=sum(1<<j for j,i in enumerate(original) if i in blanks and endpoint=="strict_free_blanks")
    visit=list(range(len(keys)))
    if order=="freq":visit.sort(key=lambda j:-weights[j])
    paid=[];certs={}
    while True:
        _,g,r=certificates(observations,weights,mask,q["dynamic"])
        for arm,which in (("G",g),("R",r)):
            if which is None or arm in certs:continue
            equivalent=(winner>=0 and which>=0 and observations[winner]["full"]==observations[which]["full"])
            assert which==winner or (arm=="G" and equivalent)
            certs[arm]={"reads":list(paid),"choice":original[which] if which>=0 else -1}
        if "R" in certs:break
        j=next(j for j in visit if not (mask & (1<<j)))
        paid.append(original[j]);mask|=1<<j
    return {"reference":original[winner] if winner>=0 else -1,**certs}

def qtil(xs,p):
    s=sorted(xs);at=(len(s)-1)*p;l=floor(at)
    return s[l]+(s[min(l+1,len(s)-1)]-s[l])*(at-l)

def binomial_cdf(k,n,p):
    return sum(comb(n,i)*p**i*(1-p)**(n-i) for i in range(k+1))

@lru_cache(None)
def exact_interval(k,n):
    def inv_cdf(j,v):
        a,b=0.0,1.0
        for _ in range(55):
            m=(a+b)/2
            if binomial_cdf(j,n,m)>v:a=m
            else:b=m
        return (a+b)/2
    return [0.0 if k==0 else inv_cdf(k-1,.975),1.0 if k==n else inv_cdf(k,.025)]

def stratified_ci(questions,delta):
    # Each sampled table-content cluster supplies all its questions together.
    by=defaultdict(lambda:defaultdict(list))
    for q,d in zip(questions,delta,strict=True):
        by[q.get("stratum","previous")][q["cluster"]].append(d)
    blocks={a:[(len(ds),sum(ds),sum(x>0 for x in ds)) for ds in per.values()] for a,per in sorted(by.items())}
    if max(delta)==min(delta):
        return [[float(delta[0])]*2,[float(delta[0]>0)]*2]
    rng=random.Random(20261201)
    means=[];rates=[]
    for _ in range(10000):
        samples=[x for arrays in blocks.values() for x in rng.choices(arrays,k=len(arrays))]
        n=sum(z[0] for z in samples)
        means.append(sum(z[1] for z in samples)/n);rates.append(sum(z[2] for z in samples)/n)
    return [[qtil(x,p) for p in (.025,.975)] for x in (means,rates)]

def panel(questions,old=False):
    assert len({q["question"] for q in questions})==len(questions)
    details={};stats=Counter()
    for q in questions:
        slots=q["slots"];blanks=set(q["blank"])
        assert len(slots)==8
        stats["draws"]+=len(slots);stats["distinct_sql_per_question"]+=len(q["status"])
        stats["positive_width_deliverable_questions"]+=any(q["status"][i]=="ok" and q["width"][i]>0 and i not in blanks for i in slots)
        stats["native_cursor_success_questions"]+=any(q["status"][i]=="ok" for i in slots)
        for i in slots:
            stats["status_"+q["status"][i]]+=1
            stats["blank_or_missing_extraction"]+=i in blanks
            stats["positive_width_success"]+=q["status"][i]=="ok" and q["width"][i]>0
            stats["zero_width_success"]+=q["status"][i]=="ok" and q["width"][i]==0
            stats["positive_width_zero_rows"]+=q["status"][i]=="ok" and q["width"][i]>0 and q["nrows"][i]==0
    summary={}
    for key in ("literal","lexical"):
        for endpoint in ("native","strict_attempt","strict_free_blanks"):
            for order in ("source","freq"):
                name="/".join((key,endpoint,order))
                recs=[bill(q,key,endpoint,order) for q in questions]
                details[name]=recs
                gs=[len(r["G"]["reads"]) for r in recs];rs=[len(r["R"]["reads"]) for r in recs]
                diff=[r-g for r,g in zip(rs,gs,strict=True)]
                assert min(diff)>=0
                positive=[(q["question"],d) for d,q in zip(diff,questions,strict=True) if d>0]
                n=len(questions);k=len(positive)
                di,ri=stratified_ci(questions,diff)
                summary[name]={"G":sum(gs),"R":sum(rs),"mean_R_minus_G":mean(diff),"mean_cluster95":di,
                  "premium_questions":k,"denominator":n,"proportion":k/n,"proportion_cluster95":ri,
                  "exact_binomial95":exact_interval(k,n) if not old else None,
                  "premium_source_indices_and_deltas":positive,"full_vote_missing":sum(r["reference"]<0 for r in recs),
                  "full_vote_blank":sum(r["reference"] in q["blank"] for r,q in zip(recs,questions,strict=True)),
                  "full_delivery_checks":2*n}
    return {"n":len(questions),"clusters":len({q["cluster"] for q in questions}),
            "counts":dict(stats),"cells":summary},details

def compute(root):
    first=rows(root/"new-96.jsonl");confirm=rows(root/"confirmation/new-64.jsonl");old=rows(root/"old-32.jsonl")
    assert len(first)==96 and len(confirm)==64 and len(old)==32
    new=[q|{"stratum":stage+"/"+q["stratum"]} for stage,part in [("first",first),("confirmation",confirm)] for q in part]
    assert len({q["cluster"] for q in new})==160 and len({q["question"] for q in new})==160
    a,detail=panel(new)
    b,_=panel(old,True)
    assert b["cells"]["literal/strict_free_blanks/freq"]["G"]==45
    assert b["cells"]["literal/strict_free_blanks/freq"]["R"]==46
    assert b["cells"]["lexical/strict_free_blanks/freq"]["G"]==b["cells"]["lexical/strict_free_blanks/freq"]["R"]==42
    return {"all_CUDA_160":a,"first_CUDA_96":panel(first)[0],"confirmation_CUDA_64":panel(confirm)[0],"old_MLX":b},detail

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);args=p.parse_args()
    s,d=compute(args.root)
    for name,v in [("results.json",s),("decisions.json",d)]:
        (args.root/name).write_text(json.dumps(v,indent=2,sort_keys=True)+"\n",encoding="utf-8")
