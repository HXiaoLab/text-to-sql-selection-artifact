"""Use publisher rows and the fixed three-ID roster to prepare a clean GPU generation repeat."""
import argparse,json
from pathlib import Path
from intake import data, prompt, save, sha

def main():
    parser=argparse.ArgumentParser();parser.add_argument("root",type=Path)
    parser.add_argument("--compare",action="store_true");a=parser.parse_args()
    root=a.root.resolve();roster=json.loads((Path(__file__).parent/"regeneration-subset.json").read_bytes())
    out=root/"repeat-three"
    if not a.compare:
        out.mkdir(exist_ok=False)
        qs=data(root/"sources/qa");ts={r["id"]:r for r in data(root/"sources/tables")}
        rebuilt=[]
        for entry in roster:
            i=entry["id"];q=qs[i];db=q["table_id"]
            raw=prompt(ts[db],q["question"]);expected=int(sha(f"identity-cost-v1|generation|{db}|{i}")[:8],16)
            assert entry["seed"]==expected and db==entry["db"] and sha(raw)==entry["prompt_sha"]
            rebuilt.append(entry|{"prompt":raw})
        save(out/"inputs-private.json",rebuilt)
        return
    orig={r["id"]:r for file in (root/"generation-seal.json",root/"confirmation/generation-seal.json")
          for r in json.loads(file.read_bytes())}
    resent=json.loads((out/"generation-seal.json").read_bytes());rows=[]
    for q,new in zip(roster,resent,strict=True):
        old=orig[q["id"]];assert new["id"]==old["id"] and new["input_token_sha"]==old["input_token_sha"]
        rows.append({"id":q["id"],"stratum":q["stratum"],"token_hash_match":True,
            "sql_sha":new["sql_sha"],"completion_sha":new["completion_sha"],
            "sql_matches":[x==y for x,y in zip(new["sql_sha"],old["sql_sha"],strict=True)],
            "completion_matches":[x==y for x,y in zip(new["completion_sha"],old["completion_sha"],strict=True)]})
    save(root/"regeneration-receipt.json",{"n":len(rows),"rows":rows,
        "sql_matches":sum(sum(q["sql_matches"]) for q in rows),
        "completion_matches":sum(sum(q["completion_matches"]) for q in rows)})
if __name__=="__main__":main()
