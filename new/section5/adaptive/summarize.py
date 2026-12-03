"""Compute paired bills, database-cluster uncertainty, branch use and planning times."""
from collections import defaultdict
import csv
import gzip
import json
from pathlib import Path
from random import Random
import sys


def quantile(a, p):
    x = p * (len(a)-1)
    k = int(x)
    return a[k] + (x-k) * (a[min(k+1,len(a)-1)]-a[k])


def interval(rows, delta):
    db = defaultdict(list)
    for row, d in zip(rows,delta):
        db[row["family"]].append(d)
    clusters = [(len(vals), sum(vals)) for _,vals in sorted(db.items())]
    rng = Random(61203)
    ratios = []
    for _ in range(10000):
        draws = rng.choices(clusters,k=len(clusters))
        ratios.append(100*sum(v for n,v in draws)/sum(n for n,v in draws))
    ratios.sort()
    return [quantile(ratios,.025),quantile(ratios,.975)]


def run(root):
    inputs = [json.loads(line) for line in gzip.open(root/"decisions.jsonl.gz","rt")]
    groups = defaultdict(list)
    for row in inputs:
        groups[(row["panel"],row["endpoint"])].append(row)
    tables, details = [], []
    for (panel,endpoint), rows in groups.items():
        marked = [r for r in rows if r["scored"]]
        arms = marked[0]["policies"]
        bills = {p:sum(len(r["policies"][p]["path"]) for r in marked) for p in arms}
        counts = {p:sum(r["policies"][p]["expected"] for r in marked) for p in ("adaptive","static")}
        different = sum(any(a != b for a,b in zip(r["policies"]["adaptive"]["path"],r["policies"]["pruned"]["path"]))
                        for r in marked)
        replans = sum(any(a != b for a,b in zip(r["policies"]["adaptive"]["path"][1:],r["policies"]["pruned"]["path"][1:]))
                      and r["policies"]["adaptive"]["path"][:1] == r["policies"]["pruned"]["path"][:1]
                      for r in marked)
        record = dict(panel=panel,endpoint=endpoint,arrivals=len(rows),scored=len(marked),databases=len({r["family"] for r in rows}),
                      measured_databases=len({r["family"] for r in marked}),unscored_known_zero=sum(r.get("known_zero",False) for r in rows),
                      certified={p:len(marked) for p in arms},calls=bills,modeled_calls=counts,
                      visited_branch_questions=sum(r["policies"]["adaptive"]["branches"]>0 for r in marked),
                      visited_branch_states=sum(r["policies"]["adaptive"]["branches"] for r in marked),
                      adaptive_actions=sum(len(r["policies"]["adaptive"]["path"]) for r in marked),
                      different_action_from_pruned_questions=different,same_first_later_different_from_pruned=replans,
                      comparisons={})
        for baseline in sorted(set(arms)-{"adaptive"}):
            delta = [len(r["policies"][baseline]["path"])-len(r["policies"]["adaptive"]["path"]) if r["scored"] else 0 for r in rows]
            record["comparisons"][baseline] = dict(gross_saved=sum(max(0,d) for d in delta),gross_added=sum(max(0,-d) for d in delta),
                  better=sum(d>0 for d in delta),worse=sum(d<0 for d in delta),equal=sum(d==0 for d in delta),
                  per_100=sum(delta)*100/len(rows),ci95_per_100=interval(rows,delta))
        tables.append(record)
    (root/"summary.json").write_text(json.dumps(tables,indent=2,sort_keys=True)+'\n')
    planning_times(json.loads((root/"timing.json").read_bytes()), root/"timing-summary.csv")
    archived = Path(__file__).with_name("archived-planning-clocks.json.gz")
    with gzip.open(archived, "rt") as stream:
        planning_times(json.load(stream), root/"archived-timing-summary.csv")


def planning_times(data, destination):
    details = []
    by_key = defaultdict(list)
    for panel,q,ep,n,policy,ns in data["rows"]:
        by_key[(panel,policy,0)].append(ns/1e6)
        by_key[("all",policy,n)].append(ns/1e6)
    for (panel,policy,n), times in sorted(by_key.items()):
        times.sort()
        details.append(dict(panel=panel,policy=policy,n=n or "all",count=len(times),
                     median_ms=quantile(times,.5),p95_ms=quantile(times,.95),max_ms=max(times)))
    with destination.open("w") as f:
        writer=csv.DictWriter(f,fieldnames=list(details[0]))
        writer.writeheader()
        writer.writerows(details)


if __name__ == "__main__":
    run(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent)
