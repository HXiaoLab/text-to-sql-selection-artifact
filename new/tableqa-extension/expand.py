"""Input-only, nested 64-question confirmation extension after the original 96-question freeze."""
from collections import Counter,defaultdict
import argparse
import json
from pathlib import Path
from intake import data,enc,prompt,qkey,save,sha

def allocation(n,sizes):
    total=sum(sizes.values())
    result={s:n*v//total for s,v in sizes.items()}
    for s in sorted(sizes,key=lambda s:(-(n*sizes[s]%total),s))[:n-sum(result.values())]:
        result[s]+=1
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);args=p.parse_args()
    root=args.root;s=root/"sources";out=root/"confirmation";out.mkdir(exist_ok=True)
    sel=json.loads((root/"selection.json").read_bytes());inv=json.loads((root/"inventory.json").read_bytes())
    assert len(sel)==96 and sha((root/"selection.json").read_bytes())==inv["selection_sha"]
    qs=data(s/"qa");tables={t["id"]:t for t in data(s/"tables")}
    old=json.loads((s/"expected-generation-hashes.json").read_bytes())
    old_ids={int(r["id"]) for r in old};old_txt={qkey(qs[i]["question"]) for i in old_ids}
    by=defaultdict(list)
    for i,q in enumerate(qs):by[q["table_id"]].append(i)
    keys={db:sha(enc([t["header"],t["types"],t["rows"]])) for db,t in tables.items()}
    old_c={keys[r["db"]] for r in old}
    original=defaultdict(list)
    for db,ids in by.items():
        for i in sorted(ids,key=lambda i:sha(f"identity-cost-v1|{db}|{i}"))[:12]:
            if keys[db] not in old_c and i not in old_ids and qkey(qs[i]["question"]) not in old_txt:
                original[keys[db]].append(i)
    used_c={x["cluster"] for x in sel}
    used_q=old_txt|{qkey(qs[x["id"]]["question"]) for x in sel}
    strata=defaultdict(list)
    for c,ids in original.items():
        if c in used_c:continue
        if any(qkey(qs[i]["question"]) not in used_q for i in ids):
            bucket="1-2" if len(ids)<=2 else "3-4" if len(ids)<=4 else "5+"
            strata[bucket].append(c)
    sizes={s:len(cs) for s,cs in strata.items()}
    quota=allocation(64,sizes);fallback=allocation(32,sizes);first=[];second=[]
    for bucket in sorted(sizes):
        selected=0
        for c in sorted(strata[bucket],key=lambda cid:sha("tableqa-4x-v1|cluster|"+cid)):
            ids=sorted(original[c],key=lambda i:sha(f"tableqa-4x-v1|question|{c}|{i}"))
            i=next((j for j in ids if qkey(qs[j]["question"]) not in used_q),None)
            if i is None:continue
            used_q.add(qkey(qs[i]["question"]));db=qs[i]["table_id"]
            seed=int(sha(f"identity-cost-v1|generation|{db}|{i}")[:8],16)
            text=prompt(tables[db],qs[i]["question"])
            target=first if selected<fallback[bucket] else second
            target.append({"id":i,"db":db,"cluster":c,"stratum":bucket,"seed":seed,"prompt":text,"prompt_sha":sha(text)})
            selected+=1
            if selected==quota[bucket]:break
        assert selected==quota[bucket]
    rank=lambda r:sha("tableqa-4x-v1|visit|"+r["cluster"])
    rows=sorted(first,key=rank)+sorted(second,key=rank)
    union_ids=old_ids|{r["id"] for r in sel+rows}
    union_c=old_c|used_c|{r["cluster"] for r in rows}
    assert len(rows)==64 and len(first)==32 and len(union_ids)==192 and len(union_c)==176
    save(out/"inputs-private.json",rows)
    save(out/"selection.json",[{k:v for k,v in r.items() if k!="prompt"} for r in rows])
    save(out/"inventory.json",{"selection_sha":sha((out/"selection.json").read_bytes()),"remaining_strata":sizes,
        "first_stage_sha":inv["selection_sha"],"confirmation_n":64,"quota":quota,"nested32_quota":fallback,
        "cumulative_ids":len(union_ids),"cumulative_content_clusters":len(union_c),"overlap_first_or_old_clusters":0})
if __name__=="__main__":main()
