"""Describe every nonzero-price request using slot multiplicities and observed equivalence keys."""
from collections import Counter
import json
from pathlib import Path
from analyze import rows

def collect(root):
    qs=rows(root/"new-96.jsonl")+rows(root/"confirmation/new-64.jsonl")
    decisions=json.loads((root/"decisions.json").read_bytes())
    result=[]
    for i,q in enumerate(qs):
        cells={}
        for label,all_items in decisions.items():
            obs=all_items[i]
            g=obs["G"];r=obs["R"]
            if len(g["reads"])==len(r["reads"]):continue
            cells[label]={"G":g,"R":r,"exhaustive":obs["reference"]}
        if cells:
            result.append({"source_id":q["question"],"table_cluster":q["cluster"],"dynamic":q["dynamic"],
               "slots":q["slots"],"literal_multiplicities":dict(Counter(q["slots"])),
               "lexical_key_by_literal":q["lexical"],"native_group_by_literal":q["weak"],"full_group_by_literal":q["full"],
               "status":q["status"],"width":q["width"],"rows":q["nrows"],"blank":q["blank"],"cells":cells})
    return result

if __name__=="__main__":
    import sys
    root=Path(sys.argv[1]);(root/"premium-examples.json").write_text(json.dumps(collect(root),indent=2,sort_keys=True)+"\n",encoding="utf-8")
