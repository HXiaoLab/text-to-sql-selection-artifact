"""Independently price each delivered slot against full original eight-position votes."""
from collections import Counter
import hashlib,json
from pathlib import Path
from analyze import rows

def check(root):
    qs=rows(root/"new-96.jsonl")+rows(root/"confirmation/new-64.jsonl")
    selection=json.loads((root/"selection.json").read_bytes())+json.loads((root/"confirmation/selection.json").read_bytes())
    sealed=json.loads((root/"generation-seal.json").read_bytes())+json.loads((root/"confirmation/generation-seal.json").read_bytes())
    details=json.loads((root/"decisions.json").read_bytes())
    summary=json.loads((root/"results.json").read_bytes())["all_CUDA_160"]
    counts=Counter()
    for pos,(q,input_row,g) in enumerate(zip(qs,selection,sealed,strict=True)):
        assert q["question"]==input_row["id"]==g["id"]
        assert q["stratum"]==input_row["stratum"] and q["cluster"]==input_row["cluster"]==g["cluster"]
        assert g["prompt_sha"]==input_row["prompt_sha"] and g["seed"]==input_row["seed"]
        ids=list(dict.fromkeys(g["sql_sha"]))
        assert [ids.index(k) for k in g["sql_sha"]]==q["slots"] and len(g["sql_sha"])==len(g["completion_sha"])==len(g["lengths"])==len(g["ended"])==8
        assert q["blank"]==[i for i,s in enumerate(ids) if s==hashlib.sha256(b"").hexdigest()]
        for cell,arr in details.items():
            key,endpoint,order=cell.split("/")
            good={i for i in range(len(ids)) if q["status"][i]=="ok" and (endpoint=="native" or (q["width"][i]>0 and i not in q["blank"]))}
            ball=[(i,q["weak"][i]) for i in q["slots"] if i in good]
            if not ball:
                win=-1
            else:
                votes=Counter(z for _,z in ball)
                win=next(i for i,z in ball if votes[z]==max(votes.values()))
            a=arr[pos]
            assert win==a["reference"]==a["R"]["choice"]
            d=a["G"]["choice"]
            assert d==win or (d in good and win in good and q["full"][d]==q["full"][win])
            token=q["lexical"] if key=="lexical" else list(range(len(ids)))
            reps=list(dict.fromkeys(token))
            eligible_order=sorted(reps,key=lambda k:-sum(token[i]==k for i in q["slots"])) if order=="freq" else reps
            if endpoint=="strict_free_blanks":
                eligible_order=[k for k in eligible_order if token.index(k) not in q["blank"]]
            for arm in ("G","R"):
                path=a[arm]["reads"];purchased=[token[j] for j in path]
                assert len(set(purchased))==len(path) and purchased==eligible_order[:len(path)]
                counts["bills_and_deliveries"]+=1
            counts["positive/"+cell]+=len(a["R"]["reads"])>len(a["G"]["reads"])
        counts["max_length_draws"]+=sum(n==224 for n in g["lengths"])
        counts["eos_terminated"]+=sum(g["ended"])
        counts["generated_tokens"]+=sum(g["lengths"])
        counts["input_tokens_once_per_question"]+=g["token_count"]
        counts["sum_elapsed_ms"]+=g["ms"]
    for cell,r in summary["cells"].items():assert counts["positive/"+cell]==r["premium_questions"]
    return dict(counts)
if __name__=="__main__":
    import sys
    root=Path(sys.argv[1]);(root/"independent.json").write_text(json.dumps(check(root),sort_keys=True,indent=2)+"\n",encoding="utf-8")
