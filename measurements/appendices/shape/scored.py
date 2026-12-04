"""Read only historical observations and scores. Reconstruct the fixed-order bills."""
import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import sys
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path

CATEGORIES = ["0 rows", "1x1", "1xmulti", "multix1", "multixmulti", "unknown"]
sys.dont_write_bytecode = True

def module(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj

def read(path):
    return json.loads(path.read_bytes())

def lines(path):
    with gzip.open(path, "rt") as f:
        yield from map(json.loads, f)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def shape(rows, width, good):
    if not good or not isinstance(rows, int) or rows < 0:
        return "unknown"
    if rows == 0:
        return "0 rows"
    if not isinstance(width, int) or width < 1:
        return "unknown"
    return ("1" if rows == 1 else "multi") + "x" + ("1" if width == 1 else "multi")

def gd(s):
    return ("ord", s["ord"]) if s["status"] == "ok" and not (s["volatile"] or s["unordered_limit"]) else ("text", s["sha"])

def alias_n(labels, texts, ref, eligible):
    return len({texts[i] for i in eligible if labels[i] == labels[ref]})

def rows_lever(artifact, schedule):
    scorer = module(artifact / "policies/individual.py")
    hist = artifact / "new/lever-5080/source/historical"
    with gzip.open(artifact/"measurements/lever.csv.gz", "rt") as f:
        recap = [r for r in csv.DictReader(f) if (r["score_key"],r["plan"]) == ("stable_token","prior")]
    extra = None
    if schedule:
        assert sha(schedule) == read(artifact / "new/section5/reference-digests.json")["lever/questions.csv"]
        with schedule.open() as f:
            extra = {int(r["question"]): r for r in csv.DictReader(f)}
        assert len(extra) == len(recap)
    raw_path = hist / "lever-tape.jsonl.gz"
    tok_path = hist / "lever-tokens.jsonl.gz"
    assert sha(raw_path) == "b3e5468f6c4e1d9add8443d21b40d78bd16677a26995a51cacdb65dba8962583"
    assert sha(tok_path) == "48a98ff62ac199ff649622143ad819b3ff437abbc8646ae6dc5afcb7a84468d2"
    for q, tok, prices in zip(lines(raw_path), lines(tok_path), recap, strict=True):
        assert q["id"] == tok["id"] == int(prices["question"]) - 1 and q["db"] == tok["db"]
        slots = q["slots"]
        prior = [scorer.f32(s["prior"]) for s in slots]
        keys = tok["tokens"]
        first = {}
        seen_h = defaultdict(list)
        for j, key in enumerate(keys):
            first.setdefault(key, slots[j]["logyes"])
            seen_h[key].append(j)
        values = [scorer.f32(a + first[k]) for a, k in zip(prior, keys, strict=True)]
        win = max(range(len(slots)), key=values.__getitem__)
        assert win == q["old_single"] and len(slots) == int(prices["slots"])
        if extra:
            archived = extra[int(prices["question"])]
            assert int(archived["exhaustive_slot"]) == win
        texts, labels = [s["sha"] for s in slots], [gd(s) for s in slots]
        decisions = {}
        for contract in ("G", "R"):
            slot, trace = scorer.shared(texts, labels, prior, keys, lambda j: first[keys[j]], contract)
            assert len(trace) == int(prices[contract.lower()+"_v"])
            if extra:
                assert (len(trace), slot) == (int(archived["prior/"+contract]), int(archived["prior/"+contract+"/slot"]))
            decisions[contract] = len(trace)
            assert labels[win] == labels[slot]
            if contract == "R":
                assert texts[win] == texts[slot]
        stops = []
        for members in seen_h.values():
            high = float("-inf")
            for j in members:
                if prior[j] > high:
                    stops.append(j)
                high = max(high, prior[j])
        s = slots[win]
        yield dict(dataset="LEVER", panel="all", guard="guarded", q=q["id"], db=q["db"], slot=win,
                   nrows=s.get("nrows"), width=s.get("arity"), shape=shape(s.get("nrows"),s.get("arity"),s["status"]=="ok"),
                   status=s["status"], can_substitute=gd(s)[0]=="ord", slots=len(slots), eligible_keys=len(first),
                   all_winner_texts=alias_n(labels,texts,win,range(len(slots))),
                   entry_winner_texts=alias_n(labels,texts,win,stops), total_eligible_texts=len({texts[i] for i in stops}),
                   G=decisions["G"],R=decisions["R"],gap=decisions["R"]-decisions["G"])

def grade_bills(row, guarded):
    slots = row["slots"]
    texts = [s["text"] for s in slots]
    runs = row["executions"]
    tiers = [s["tier"] for s in slots]
    eligible = [i for i in range(len(slots)) if tiers[i] == max(tiers)]
    keys = [s["key"] for s in slots]
    sequence = list(dict.fromkeys(keys[i] for i in eligible))
    scores = {e["key"]: e["score"] for e in row["verifications"]}
    def winner(values):
        return max(eligible, key=lambda j: values[keys[j]])
    ref = winner(scores)
    labels = [("result",s["result"]) if s["tier"] and (not guarded or runs[s["text"]]["conservative"]) else ("text",s["text"]) for s in slots]
    prices = {}
    entry = set()
    for n in range(len(sequence)+1):
        free = sequence[n:]
        viable = {winner({**scores, **dict(zip(free, combo))}) for combo in product((0.,1.), repeat=len(free))}
        assert ref in viable
        if n==0: entry=viable
        for c,v in (("R",texts),("G",labels)):
            if c not in prices and len({v[j] for j in viable}) == 1:
                prices[c] = n
        if len(prices) == 2: break
    return ref, prices, len(sequence), alias_n(labels,texts,ref,eligible), alias_n(labels,texts,ref,entry), len(set(texts[j] for j in entry))

def rows_grade(artifact, raw_vote):
    grade = artifact / "new/gradesql-7b"
    source = read(artifact / "source/omni/inputs.json")
    assert source["members"]["OmniSQL_eval_results/OmniSQL-7B_test_spider/sampling_.json"]["sha256"] == "e810d558baaeb275d4065ef537f88eedeea50cc24ecc7ad22e7a90617f8f8c40"
    assert source["yale_sha256"]=="00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b"
    raw = {q["id"]:q for q in lines(raw_vote)} if raw_vote else {}
    proj = {q["question"]-1:q for q in lines(artifact/"tapes/vote.jsonl.gz") if q["size"]==7}
    assert len(proj)==2147
    roster = read(grade/"roster.json")
    ledgers = read(grade/"evidence/ledger.json")
    balanced = [r["q"] for r in ledgers if r["role"]=="natural"]
    stress = [r["q"] for r in ledgers if r["role"]=="stress"]
    assert balanced==roster["natural"] and stress==[r["q"] for r in read(grade/"evidence/screen.json") if r["eligible"]]
    clusters = sorted(roster["population_by_db"])
    for q, paired in zip(ledgers,read(grade/"evidence/paired.json"),strict=True):
        idx=q["q"]
        p=proj[idx]
        assert idx==paired["q"] and q["family"]==paired["family"]==clusters[p["cluster"]-1] and q["role"]==paired["role"]
        assert p["slots"]==[s["text"] for s in q["slots"]]
        if raw:
            ar = raw[idx]
            assert (ar["db"],ar["slots"])==(q["family"],p["slots"])
        for t,(e,v) in enumerate(zip(q["executions"],p["u"],strict=True)):
            assert t==e["text"]
            assert (e["tier"] > 0) == (v["status"] == "ok")
            if e["tier"] > 0:
                assert e["rows"] == v["rows"]
            if raw:
                ov=ar["u"][t]
                assert e["sql_hash"]==ov["rawhash"] and (v["width"],v["status"],v["rows"])==(ov["width"],ov["status"],ov["rows"])
        for g in ("observed","guarded"):
            w,b,keys,ac,ec,et=grade_bills(q,g=="guarded")
            assert w==paired["reference_slot"]
            reference=q["executions"][q["slots"][w]["text"]]
            v=p["u"][p["slots"][w]]
            assert b["R"]==paired["text_paid"] and b["G"]==paired["result_paid" if g=="observed" else "strict_result_paid"]
            yield dict(dataset="GradeSQL", panel=q["role"],guard=g,q=idx,db=q["family"],slot=w,nrows=reference["rows"],
                       width=v["width"],shape=shape(reference["rows"],v["width"],reference["tier"]>0),status=v["status"],
                       can_substitute=bool(reference["tier"]) and (g=="observed" or reference["conservative"]),
                       slots=len(p["slots"]),eligible_keys=keys,all_winner_texts=ac,entry_winner_texts=ec,total_eligible_texts=et,
                       G=b["G"],R=b["R"],gap=b["R"]-b["G"])

def stats(rows):
    n=len(rows)
    positives=[r for r in rows if r["gap"]>0]
    return dict(n=n,positive=len(positives),zero=sum(r["gap"]==0 for r in rows),negative=sum(r["gap"]<0 for r in rows),
                pos_pct=round(100*len(positives)/n,4) if n else None,G=sum(r["G"] for r in rows),R=sum(r["R"] for r in rows),
                gap=sum(r["gap"] for r in rows),n_db=len({r["db"] for r in rows}),positive_db=len({r["db"] for r in positives}))

def write_csv(path,rows):
    with path.open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader();w.writerows(rows)

def analyze(rows, out):
    frames=defaultdict(list)
    for row in rows:
        frames[(row["dataset"],row["panel"],row["guard"])].append(row)
        assert row["gap"]>=0
        if row["gap"]>0: assert row["entry_winner_texts"]>=2 and row["can_substitute"]
    tables=[];strata=[];summary=[]
    for (name,panel,g),frame in frames.items():
        group={"dataset":name,"panel":panel,"guard":g}
        total=stats(frame);summary.append({**group,**total})
        for cat in CATEGORIES:
            by=[r for r in frame if r["shape"]==cat]
            st=stats(by)
            tables.append({**group,"shape":cat,**st,"pct_of_positive":round(100*st["positive"]/total["positive"],4) if total["positive"] else None,
                           "pct_of_gap":round(100*st["gap"]/total["gap"],4) if total["gap"] else None})
            for fld,levels,fn in [
                ("entry_winner_texts",("1","2","3-4","5+"),lambda r:"1" if r["entry_winner_texts"]==1 else "2" if r["entry_winner_texts"]==2 else "3-4" if r["entry_winner_texts"]<=4 else "5+"),
                ("can_substitute",("True","False"),lambda r:str(bool(r["can_substitute"]))),
                ("database",sorted({r["db"] for r in frame}),lambda r:r["db"])]:
                for lev in levels:
                    strata.append({**group,"shape":cat,"field":fld,"level":lev,**stats([r for r in by if fn(r)==lev])})
    assert [(s["n"],s["positive"],s["G"],s["R"],s["gap"]) for s in summary[:1]]==[(1032,260,2176,2786,610)]
    write_csv(out/"questions.csv", rows)
    write_csv(out/"shape.csv", tables)
    write_csv(out/"strata.csv", strata)
    write_csv(out/"totals.csv", summary)
    return summary

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", required=True, type=Path, help="Extracted published reviewer artifact root")
    parser.add_argument("--out", required=True, type=Path, help="Destination for numerical CSVs and read receipt")
    parser.add_argument("--schedule", type=Path, help="Optional independent Section 5 lever/questions.csv for per-slot fidelity")
    parser.add_argument("--raw-vote", type=Path, help="Optional original observed7.jsonl.gz for exact GradeSQL SQL-hash matches")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    inputs = ["policies/individual.py","measurements/lever.csv.gz","tapes/vote.jsonl.gz",
              "new/lever-5080/source/historical/lever-tape.jsonl.gz","new/lever-5080/source/historical/lever-tokens.jsonl.gz",
              "source/omni/inputs.json","new/gradesql-7b/roster.json","new/gradesql-7b/evidence/screen.json",
              "new/gradesql-7b/evidence/ledger.json","new/gradesql-7b/evidence/paired.json"]
    fingerprints = {name: sha(args.artifact/name) for name in inputs}
    rows = [*rows_lever(args.artifact,args.schedule),*rows_grade(args.artifact,args.raw_vote)]
    summary = analyze(rows,args.out)
    provenance = {"source_sha256": fingerprints, "optional_cross_checks": {
        "raw_vote_sha256": sha(args.raw_vote) if args.raw_vote else None,
        "section5_schedule_sha256": sha(args.schedule) if args.schedule else None},
        "all_source_rows_verified": True,"eligible_lever_winners":sum(r["can_substitute"] for r in rows if r["dataset"]=="LEVER"),
        "grade_distinct_executions_matched":sum(len(q["executions"]) for q in read(args.artifact/"new/gradesql-7b/evidence/ledger.json")),
        "panels":summary}
    (args.out/"provenance.json").write_text(json.dumps(provenance, indent=2)+"\n")
    print(json.dumps(summary))

if __name__=="__main__":
    main()
