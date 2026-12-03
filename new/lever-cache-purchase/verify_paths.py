"""Independent transcript replay from released coordinates, exhaustive scores and results."""
from collections import defaultdict
import json
import math
import struct
from zipfile import ZipFile

def float32(x):
    return struct.unpack("f",struct.pack("f",x))[0]

def ulp(x):
    bits=struct.unpack("I",struct.pack("f",abs(x)))[0]
    return struct.unpack("f",struct.pack("I",bits+1))[0]-abs(x)

def verify_one(ref,meta,arm,certs,scores,observed):
    slots=ref["slots"]
    src=meta["slots"]
    targets=[(ref["db"],x["literal"]) for x in slots]
    prior=[x["prior"] for x in slots]
    tokens=[x["token"] for x in slots]
    def klass(j):
        key=targets[j]
        return ("result",slots[j]["result"]) if arm!="R" and key in certs and slots[j]["status"]=="ok" else key
    def purchase(j):
        assert targets[j] not in certs
        certs.add(targets[j])
        bought.append(j)
    bought=[]
    forwards=[]
    assert observed["prior_key_hits"]==sum(k in certs for k in set(targets))
    if arm=="U":
        for j,key in enumerate(targets):
            if key not in certs:purchase(j)
    known_before=set(scores)
    members=defaultdict(list)
    for j,k in enumerate(tokens): members[k].append(j)
    assert observed["score_hits"]==[items[0] for k,items in members.items() if k in known_before]
    while True:
        seen=[j for j,t in enumerate(tokens) if t in scores]
        floor=(-math.inf,-len(slots))
        possible=[]
        if seen:
            top=max(seen,key=lambda j:(float32(prior[j]+slots[j]["logp"]),-j))
            floor=(float32(prior[top]+slots[top]["logp"]),-top)
            possible=[top]
        for token,group in members.items():
            if token in scores:continue
            peak=max(prior[j] for j in group)
            eps=2*ulp(max(abs(peak),abs(floor[0]))) if seen else math.inf
            for pos,j in enumerate(group):
                earlier=[prior[k] for k in group[:pos]]
                if prior[j]>max(earlier,default=-math.inf) and peak-prior[j]<=eps and (prior[j],-j)>floor:
                    possible.append(j)
        out=min(possible)
        if len({klass(j) for j in possible})==1: break
        if arm=="S":
            first={}
            for j in sorted(possible):first.setdefault(targets[j],j)
            missing=[j for key,j in first.items() if key not in certs]
            existing=[j for key,j in first.items() if key in certs]
            views={src[j]["view"] for j in first.values()}
            agree=len({klass(j) for j in existing})<=1 and all(slots[j]["status"]=="ok" for j in existing)
            guarded=any(slots[j]["status"] in ("volatile","unordered_limit") for j in missing)
            if missing and len(missing)<=2-len(bought) and len(views)==1 and None not in views and agree and not guarded:
                for j in missing:purchase(j)
                if len({klass(j) for j in possible})==1:break
        j=max((j for j,t in enumerate(tokens) if t not in scores),key=lambda j:(prior[j],-j))
        scores.add(tokens[j])
        forwards.append(j)
    assert out==observed["slot"]
    assert bought==[c["slot"] for c in observed["captures"]]
    assert forwards==[p["slot"] for p in observed["forwards"]]

def replay(package,refs,allrows,builds):
    with ZipFile(package) as z:source=json.loads(z.read("input-coordinates.json"))
    assert [r["id"] for r in source]==sorted(refs)
    assert len({r["question"] for r in source})==100
    total=0
    for tag,rows in allrows.items():
        for state,b in builds[tag].items():
            captured=set()
            for q,log in zip(source,b["rows"],strict=state!="empty"):
                assert q["id"]==log["id"]
                x=[]
                for j,a in enumerate(q["slots"]):
                    assert a["literal"]==refs[q["id"]]["slots"][j]["literal"]
                    assert a["view_rows"] is None or a["view_rows"]<=5
                    k=(q["db"],a["literal"])
                    if k not in captured and (state=="all" or a["partial"]):
                        captured.add(k)
                        x.append(j)
                assert x==[i["slot"] for i in log["items"]]
            assert len(captured)==b["entries"]
            for arm in ("R","C","S","U"):
                certs=set(captured)
                scores=set()
                for q in source:
                    r=refs[q["id"]]
                    measured=rows[q["id"],state,arm]
                    verify_one(r,q,arm,certs,scores,measured["initial"])
                    verify_one(r,q,arm,set(certs),set(),measured["revisit"])
                    total+=2
    return total
