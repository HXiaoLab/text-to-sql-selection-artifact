"""Verify all three question rosters offline using the anonymous IDs and frozen content hashes."""
from collections import Counter,defaultdict
import gzip,json
from pathlib import Path
from intake import sha
from expand import allocation

def verify(folder):
    rows=[json.loads(line) for line in gzip.decompress((folder/"source-index.jsonl.gz").read_bytes()).splitlines()]
    dbs=defaultdict(list)
    for q in rows:dbs[q["db"]].append(q)
    previous=json.loads((folder/"old-inputs.json").read_bytes())
    old_ids={int(q["id"]) for q in previous}
    old_c={rows[i]["cluster"] for i in old_ids}
    used_text={rows[i]["text_hash"] for i in old_ids}
    assert len(rows)==4086 and len(old_c)==16
    admitted=[]
    for d,p in dbs.items():
        admitted.extend(sorted(p,key=lambda q:sha(f"identity-cost-v1|{d}|{q['id']}"))[:12])
    assert len(admitted)==4080 and len({q["cluster"] for q in admitted})==1066
    groups=defaultdict(list)
    for q in admitted:
        if q["id"] not in old_ids and q["cluster"] not in old_c and q["text_hash"] not in used_text:
            groups[q["cluster"]].append(q)
    assert len(groups)==1050 and sum(map(len,groups.values()))==4024
    used_clusters=set(old_c)
    full=[]
    for phase,count in [("first",96),("confirmation",64)]:
        by=defaultdict(list)
        for c,v in groups.items():
            if c in used_clusters or not any(q["text_hash"] not in used_text for q in v):continue
            size="1-2" if len(v)<=2 else ("3-4" if len(v)<=4 else "5+")
            by[size].append(c)
        sizes={k:len(v) for k,v in by.items()}
        totals=allocation(count,sizes);nested=allocation(32,sizes)
        former,latter=[],[]
        for size in sorted(by):
            n=0
            for c in sorted(by[size],key=lambda c:sha("tableqa-4x-v1|cluster|"+c)):
                cands=sorted(groups[c],key=lambda q:sha(f"tableqa-4x-v1|question|{c}|{q['id']}"))
                q=next((q for q in cands if q["text_hash"] not in used_text),None)
                if q is None:continue
                used_text.add(q["text_hash"]);used_clusters.add(c)
                (former if phase=="first" or n<nested[size] else latter).append(q["id"])
                n+=1
                if n==totals[size]:break
            assert n==totals[size]
        key=lambda i:sha("tableqa-4x-v1|visit|"+rows[i]["cluster"])
        derived=sorted(former,key=key)+sorted(latter,key=key)
        path=folder/"selection.json" if phase=="first" else folder/"confirmation/selection.json"
        measured=json.loads(path.read_bytes())
        assert derived==[q["id"] for q in measured] and len(derived)==count
        full.extend(measured)
    assert len(used_clusters)==176 and len(set(q["id"] for q in full)|old_ids)==192
    repeat=json.loads((folder/"regeneration-subset.json").read_bytes())
    expected=[min((q for q in full if q["stratum"]==s),
                  key=lambda q:(sha("tableqa-4x-v1|cluster|"+q["cluster"]),q["id"])) for s in sorted({q["stratum"] for q in full})]
    assert expected==repeat
    return {"official_records":len(rows),"existing_frame":len(admitted),"new_questions":len(full),
            "new_clusters":len(used_clusters)-len(old_c),"combined_ids":192,"combined_clusters":len(used_clusters)}
