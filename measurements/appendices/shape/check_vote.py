"""Independent winner and shape tabulation using the two published tapes and bills only."""
import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

def check(root, out):
    b = root / "new/bird-vote-transfer"
    output = list(csv.DictReader((out/"questions.csv").open()))
    check_rows = {(r["panel"],int(r["question"])):r for r in output}
    summarized = json.loads((out/"results.json").read_text())["panels"]
    report = []
    for panel,tape,bill in [
        ("Spider",root/"tapes/vote.jsonl.gz",root/"measurements/vote.csv.gz"),
        ("BIRD",b/"tape.jsonl.gz",b/"expected/bills.csv.gz")]:
        cold = {}
        s = panel == "Spider"
        with gzip.open(bill, "rt") as stream:
            for row in csv.DictReader(stream):
                matches = (row["size"],row["plan"])==("7","freq") if s else (row["interface"],row["order"])==("spider","frequency")
                if matches and row["cache"]=="cold":
                    key = int(row["question" if s else "q"])
                    cold[key] = int(row["g_x" if s else "G"]),int(row["r_x" if s else "R"])
        account = defaultdict(Counter)
        with gzip.open(tape, "rt") as stream:
            for line in stream:
                q = json.loads(line)
                if s and q["size"] != 7: continue
                key = q["question"] if s else q["id"]
                it = q["u"] if s else [v["spider"] for v in q["u"]]
                slots = q["slots"]
                ranks = defaultdict(list)
                for p,j in enumerate(slots):
                    if it[j]["status"]=="ok":
                        ranks[it[j]["native"]].append(p)
                if ranks:
                    positions = min(ranks.values(),key=lambda z:(-len(z),z[0]))
                    winner = it[slots[positions[0]]]
                    # On BIRD, use independently recorded raw-interface executions
                    # that demonstrably produced this complete result when available.
                    widths = set() if s else {(v["bird"]["rows"],v["bird"]["width"]) for v in q["u"]
                             if v["bird"]["fstatus"]=="ok" and v["bird"]["full"]==winner["full"]}
                    if not widths:
                        assert winner["safe"] and not q["clock"] and winner["status"]==winner["fstatus"]=="ok"
                        widths.add((winner["rows"],winner["width"]))
                    assert len(widths)==1
                    n,w = widths.pop()
                    category = "empty" if n==0 else f"{'1' if n==1 else 'many'}x{'1' if w==1 else 'many'}"
                    distinct_full=len({cand["form"] for cand in it if cand["fstatus"]=="ok" and cand["full"]==winner["full"]})>1
                else:
                    category = "all_error"
                    n,w = None,None
                    distinct_full = False
                row = check_rows.pop((panel,key))
                g,r = cold.pop(key)
                assert (row["shape"],row["rows"],row["cols"],int(row["G"]),int(row["R"])) == (category,str(n) if n is not None else "",str(w) if w is not None else "",g,r)
                assert int(row["duplicate_form_full"]) == int(distinct_full)
                for k in [category,"overall"]:
                    account[k].update(n=1,G=g,R=r,positive=int(r>g),extra=r-g)
        assert not cold
        for cat,total in account.items():
            reference = summarized[panel]["overall"] if cat=="overall" else summarized[panel]["shape"][cat]
            assert all(reference[k]==v for k,v in total.items())
        report.append({"panel":panel,"checked":dict(account["overall"]),"shape_strata":len(account)-1})
    assert not check_rows
    result = json.dumps(report,indent=2)+"\n"
    (out/"independent-check.json").write_text(result)
    print(result,end="")


if __name__ == "__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--artifact",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    args=ap.parse_args()
    check(args.artifact,args.out)
