"""Summarize the LEVER comparison on common database and winner multiplicity strata."""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

def groups(rows, columns):
    result = defaultdict(list)
    for row in rows:
        result[tuple(row[col] for col in columns)].append(row)
    return result

def counts(rows):
    return dict(n=len(rows), pos=sum(r["gap"]>0 for r in rows), scores=sum(r["gap"] for r in rows))

def comparison(rows):
    a = [r for r in rows if r["compact"]]
    b = [r for r in rows if not r["compact"]]
    return {"empty_or_single_cell":counts(a), "other":counts(b)}

def deltas(rows):
    a,b=comparison(rows).values()
    return (a["pos"]/a["n"]-b["pos"]/b["n"], a["scores"]/a["n"]-b["scores"]/b["n"])

def standardized(rows, columns, minimum):
    grouped = groups(rows, columns)
    rate = gap = n = count = 0
    for members in grouped.values():
        compact_n = sum(r["compact"] for r in members)
        if min(compact_n,len(members)-compact_n) < minimum:
            continue
        d1,d2 = deltas(members)
        rate += len(members)*d1
        gap += len(members)*d2
        n += len(members)
        count += 1
    return dict(grouping=columns,minimum_each=minimum,n=n,groups_total=len(grouped),groups_with_overlap=count,
                diff_pp=round(100*rate/n,4),diff_scores_per_question=round(gap/n,6))

def run(out):
    with (out/"questions.csv").open() as f:
        rows = [r for r in csv.DictReader(f) if r["dataset"]=="LEVER"]
    for r in rows:
        r["gap"] = int(r["gap"])
        a = int(r["entry_winner_texts"])
        r["aliases"] = "1" if a==1 else "2" if a==2 else "3-4" if a<=4 else "5+"
        r["compact"] = r["shape"] in ("0 rows","1x1")
    results = {"description":"Unplanned descriptive grouping of empty or one-cell winners versus all other winning shapes. Strata require observations on each side and are weighted by total common-support count. No causal interpretation."}
    results["standardized"] = [standardized(rows,c,m) for c in [[],["aliases"],["db"],["db","aliases"]] for m in ([1,3] if c else [1])]
    results["drop_one_db"] = []
    results["within_db"] = []
    for (db,),members in groups(rows,["db"]).items():
        keep = [r for r in rows if r["db"]!=db]
        rd,gd = deltas(keep)
        results["drop_one_db"].append(dict(db=db,rate_diff_pp=round(100*rd,4),gap_diff=round(gd,6)))
        rd,gd = deltas(members)
        results["within_db"].append(dict(db=db,rate_diff_pp=round(100*rd,4),gap_diff=round(gd,6),**comparison(members)))
    results["all"] = comparison(rows)
    results["entry_more_than_one_winner_text"] = comparison([r for r in rows if r["aliases"]!="1"])
    results["by_entry_alias_band"] = {k[0]:comparison(v) for k,v in groups(rows,["aliases"]).items()}
    (out/"support.json").write_text(json.dumps(results,indent=2)+"\n")
    print(results["standardized"])

if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True,help="Output directory containing audit.py's questions.csv")
    run(parser.parse_args().out)
