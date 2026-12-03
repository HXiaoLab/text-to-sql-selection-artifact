"""Remote input-only frame construction, excluding every old table-content cluster and question."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sqlite3
import unicodedata

def data(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]
def enc(v):
    return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"))
def sha(s):
    return hashlib.sha256(s.encode() if isinstance(s,str) else s).hexdigest()
def save(path,obj):
    path.write_text(json.dumps(obj,sort_keys=True,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
def qkey(q):
    return sha(" ".join(unicodedata.normalize("NFKC",q).split()))
def prompt(t,q):
    visible="CREATE TABLE "+t["name"]+" ("+", ".join("col_"+str(i+1)+" "+typ for i,typ in enumerate(t["types"]))+");\nColumn names from the source table:\n"+"\n".join(f"col_{i+1} = {h}" for i,h in enumerate(t["header"]))
    return "Write one short, executable SQLite SELECT answering the question. Use the exact physical table and column identifiers from the schema. Return only a fenced SQL block.\n\n"+visible+"\n\nQuestion:\n"+q
def main():
    p=argparse.ArgumentParser();p.add_argument("root",type=Path); args=p.parse_args()
    root=args.root;s=root/"sources"
    manifest=json.loads((s/"expected-source-hashes.json").read_bytes())
    names=("qa","tables","db","ted","yang")
    for name in names: assert sha((s/name).read_bytes())==manifest[name]
    qs=data(s/"qa");tables={r["id"]:r for r in data(s/"tables")}
    assert len(qs)==len(data(s/"ted"))==len(data(s/"yang"))==4086
    hist=json.loads((s/"expected-generation-hashes.json").read_bytes())
    old_ids={int(r["id"]) for r in hist}
    old_q={qkey(qs[i]["question"]) for i in old_ids}
    clusters={db:sha(enc([t["header"],t["types"],t["rows"]])) for db,t in tables.items()}
    old_clusters={clusters[r["db"]] for r in hist}
    c=sqlite3.connect((s/"db").resolve().as_uri()+"?immutable=1&mode=ro",uri=True)
    native_names={n for (n,) in c.execute("select name from sqlite_master where type='table'")}
    groups=defaultdict(list)
    for i,q in enumerate(qs):
        groups[q["table_id"]].append(i)
    frame=[]
    missing_schema=0
    for db,ids in groups.items():
        ordered=sorted(ids,key=lambda i:sha(f"identity-cost-v1|{db}|{i}"))[:12]
        frame.extend(ordered)
        t=tables[db]
        if t["name"] not in native_names or len(t["header"])!=len(t["types"]) or not t["header"]:
            missing_schema+=len(ordered)
    c.close()
    assert len(frame)==4080 and old_ids.issubset(frame) and len(old_clusters)==16
    assert missing_schema==0 and all(qs[i]["question"].strip() for i in frame)
    available=defaultdict(list)
    for i in frame:
        db=qs[i]["table_id"]
        cid=clusters[db]
        if i not in old_ids and cid not in old_clusters and qkey(qs[i]["question"]) not in old_q:
            available[cid].append(i)
    bucket=lambda n:"1-2" if n<=2 else ("3-4" if n<=4 else "5+")
    strata=defaultdict(list)
    for cid,ids in available.items():strata[bucket(len(ids))].append(cid)
    k=96;den=len(available)
    allocation={a:k*len(b)//den for a,b in strata.items()}
    for a in sorted(allocation,key=lambda a:(-(k*len(strata[a])%den),a))[:k-sum(allocation.values())]:
        allocation[a]+=1
    rows=[];used_q=set(old_q)
    for a in sorted(strata):
        count=0
        for cid in sorted(strata[a],key=lambda c:sha("tableqa-4x-v1|cluster|"+c)):
            candidates=sorted(available[cid],key=lambda i:sha(f"tableqa-4x-v1|question|{cid}|{i}"))
            i=next((j for j in candidates if qkey(qs[j]["question"]) not in used_q),None)
            if i is None:continue
            used_q.add(qkey(qs[i]["question"]));db=qs[i]["table_id"]
            seed=int(sha(f"identity-cost-v1|generation|{db}|{i}")[:8],16)
            text=prompt(tables[db],qs[i]["question"])
            rows.append({"id":i,"db":db,"cluster":cid,"stratum":a,"seed":seed,"prompt":text,"prompt_sha":sha(text)})
            count+=1
            if count==allocation[a]:break
        assert count==allocation[a]
    rows.sort(key=lambda r:sha("tableqa-4x-v1|visit|"+r["cluster"]))
    assert len({r["cluster"] for r in rows})==len(rows)==96 and len(used_q)==len(old_q)+96
    save(root/"inputs-private.json",rows)
    save(root/"selection.json",[{k:v for k,v in r.items() if k!="prompt"} for r in rows])
    save(root/"inventory.json",{"official_records":len(qs),"archived_frame":len(frame),"two_public_predictions_per_question":len(frame),
         "named_tables":len(groups),"frame_content_clusters":len({clusters[qs[i]["table_id"]] for i in frame}),
         "old_ids":len(old_ids),"old_clusters":len(old_clusters),"eligible_clusters":den,
         "eligible_questions":sum(map(len,available.values())),"missing_schema":missing_schema,
         "normalised_old_text_matches":sum(qkey(qs[i]["question"]) in old_q for i in frame),
         "strata_population":{a:len(v) for a,v in strata.items()},"new_allocation":allocation,
         "selected_clusters":len(rows),"selected_ids_overlap_old":0,"selected_clusters_overlap_old":0,
         "source_hashes":{n:manifest[n] for n in names},"selection_sha":sha((root/"selection.json").read_bytes())})
if __name__=="__main__":main()
