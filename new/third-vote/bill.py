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
            "safe":True,"numeric":q["numeric"][i],"native":q["weak"][i] if allowed else -1,"full":q["full"][i] if allowed else -1,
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

