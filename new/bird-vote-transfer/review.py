"""Replay frozen G/R stopping policies from sanitized complete and native result labels."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE/"source"))
from voting import certificates, prepare


def read_tape():
    with gzip.open(HERE/"tape.jsonl.gz","rt") as f:
        rows = [json.loads(l) for l in f]
    assert [r["id"] for r in rows] == list(range(1534))
    assert len({r["db"] for r in rows}) == 11
    assert all(len(r["slots"]) == 8 for r in rows)
    return rows


def gzip_bytes(data):
    out = io.BytesIO()
    with gzip.GzipFile(filename="",fileobj=out,mode="wb",mtime=0) as f:
        f.write(data)
    return out.getvalue()


def full_vote(row, u):
    counts = Counter(u[i]["native"] for i in row["slots"] if u[i]["native"] >= 0)
    if not counts:
        return -1
    maxvotes = max(counts.values())
    return next(i for i in row["slots"] if counts[u[i]["native"]] == maxvotes)


def plan(row, method, rng):
    fields = [dict(v[method],shape=v["shape"],ordered=row["ordered"]) for v in row["u"]]
    rank = full_vote(row, fields)
    no_result = rank < 0
    delivered = rng.choice(row["slots"]) if no_result and method=="bird" else rank
    target = fields[delivered] if delivered >= 0 else None
    hashes = row["raw_hashes" if method=="bird" else "form_hashes"]
    text = hashes[delivered] if delivered >= 0 else hashlib.sha256(b"Error SQL").hexdigest()
    publisher_ok = text==row["publisher_raw" if method=="bird" else "publisher_form"]
    u, weights, reps = prepare({"u":fields,"slots":row["slots"]}, "lexical")
    n = len(u)
    assert set(row["slots"])==set(range(len(fields))) and sum(weights)==8
    assert rank<0 or rank in reps
    # Hidden labels enter certificates only via the observed keys. A guarded accessor
    # turns any unexpected lookup on an unpaid key into a failed reproducibility check.
    private = {"native", "native_rows", "width", "full", "rows", "status","fstatus","seq"}
    class Visible(dict):
        def __getitem__(self, key):
            if key in private and key not in self:
                raise AssertionError(("unpaid evidence", row["id"], key))
            return super().__getitem__(key)
    stops = {}
    def use(mask):
        if mask not in stops:
            partial = [v if mask & (1<<i) else Visible({k:x for k,x in v.items() if k not in private}) for i,v in enumerate(u)]
            stops[mask] = certificates(partial,weights,mask,row["clock"] or row["unordered_limit"])[1:]
        return stops[mask]
    cold = list(range(n))
    freq = sorted(cold, key=lambda i:(-weights[i],i))
    results=[]
    for order, indices in [("frequency",freq),("source",cold)]:
        for cache, initial in [("cold",0),("first",1),("full",(1<<n)-1)]:
            mask = initial
            cost = 0
            found = {}
            trace=[]
            while True:
                g,r = use(mask)
                for tag,pick in (("G",g),("R",r)):
                    if pick is None or tag in found:
                        continue
                    if pick < 0:
                        assert no_result and mask == (1<<n)-1
                        actual = delivered
                    else:
                        assert target is not None
                        actual = reps[pick]
                        if tag == "R" or row["clock"] or row["unordered_limit"] or fields[actual]["fstatus"]!="ok":
                            assert hashes[actual] == hashes[delivered]
                        elif hashes[actual]!=hashes[delivered]:
                            assert fields[actual]["full"] == target["full"] >= 0 and target["fstatus"]=="ok"
                    found[tag]=(cost,actual)
                if "R" in found:
                    break
                j = next(k for k in indices if not mask & (1<<k))
                trace.append(reps[j]);mask |= 1<<j;cost+=1
            assert "G" in found and found["G"][0] <= found["R"][0]
            results.append(dict(q=row["id"],db=row["db"],interface=method,order=order,cache=cache,
                                build=initial.bit_count(),keys=n,G=found["G"][0],R=found["R"][0],
                                G_pick=found["G"][1],R_pick=found["R"][1],exhaustive=delivered,
                                all_error=int(no_result),publisher_match=int(publisher_ok),
                                trace=" ".join(map(str,trace))))
    return results


def percentile(xs, p):
    pos = (len(xs)-1)*p
    lo = int(pos)
    frac = pos-lo
    return xs[lo]+frac*(xs[min(lo+1,len(xs)-1)]-xs[lo])


def describe(rows, clusters):
    dbs = sorted({r["db"] for r in rows})
    groups = defaultdict(list)
    for r in rows:
        groups[r["db"]].append(r)
    by = {}
    for db in dbs:
        subset = groups[db]
        by[db]=dict(n=len(subset), G=sum(r["G"] for r in subset), R=sum(r["R"] for r in subset),
                    affected=sum(r["R"]>r["G"] for r in subset))
        by[db]["delta"]=by[db]["R"]-by[db]["G"]
    n=[by[db]["n"] for db in dbs];d=[by[db]["delta"] for db in dbs]
    assert len(n)==11
    boot=[];macro=[]
    rate=[100*x/y for x,y in zip(d,n,strict=True)]
    for ids in clusters:
        boot.append(100*sum(d[i] for i in ids)/sum(n[i] for i in ids))
        macro.append(sum(rate[i] for i in ids)/11)
    def ci(values):
        values.sort()
        return [round(percentile(values,p),6) for p in (0.025,0.975)]
    leave=[100*(sum(d)-delta)/(sum(n)-count) for delta,count in zip(d,n,strict=True)]
    return dict(n=len(rows),dbs=len(dbs),G=sum(r["G"] for r in rows),R=sum(r["R"] for r in rows),
                build=sum(r["build"] for r in rows),delta=sum(d),affected=sum(by[db]["affected"] for db in dbs),
                affected_dbs=sum(x>0 for x in d),per100=round(100*sum(d)/sum(n),6),ci95=ci(boot),
                db_equal_per100=round(sum(rate)/11,6),db_equal_ci95=ci(macro),
                leave_one_db_out=[round(min(leave),6),round(max(leave),6)],
                by_db=by,delta_histogram=dict(sorted(Counter(r["R"]-r["G"] for r in rows).items())))


def run(out):
    if out.exists() and any(out.iterdir()):
        raise ValueError("Choose an empty output directory for independent replay.")
    rows = read_tape()
    rng = random.Random(42)
    ledger = [bill for row in rows for method in ("spider","bird") for bill in plan(row,method,rng)]
    assert len(ledger)==1534*12
    official = json.loads(gzip.decompress((HERE/"publisher-check.json.gz").read_bytes()))
    error_hash = hashlib.sha256(b"Error SQL").hexdigest()
    for bill in ledger:
        row = rows[bill["q"]]
        hashes = row["raw_hashes" if bill["interface"]=="bird" else "form_hashes"]
        original = hashes[bill["exhaustive"]] if bill["exhaustive"] >= 0 else error_hash
        assert original == official[bill["interface"]][bill["q"]]
    groups = defaultdict(list)
    for r in ledger:
        groups["/".join(r[k] for k in ("interface","order","cache"))].append(r)
    bootstrap=random.Random(20261202)
    clusters=[tuple(bootstrap.randrange(11) for _ in range(11)) for _ in range(20000)]
    summary={k:describe(v,clusters) for k,v in groups.items()}
    agreement={}
    for m in ("spider","bird"):
        cohort=groups[m+"/frequency/cold"]
        agreement[m] = {which:dict(n=len(subset),matched=sum(r["publisher_match"] for r in subset),
                                   mismatches=[r["q"] for r in subset if not r["publisher_match"]])
                        for which,subset in [("all",cohort),("success",[r for r in cohort if not r["all_error"]]),
                                             ("all_error",[r for r in cohort if r["all_error"]])]}
    cases=[]
    lookup={(r["interface"],r["order"],r["cache"],r["q"]):r for r in ledger}
    for row in rows:
        q=row["id"]
        bill=lookup["spider","frequency","cold",q]
        if bill["R"]>bill["G"]:
            other=lookup["spider","source","cold",q]
            cases.append(dict(q=q,db=row["db"],slots=row["slots"],G=bill["G"],R=bill["R"],
                              frequency_trace=bill["trace"],source_G=other["G"],source_R=other["R"],
                              G_pick=bill["G_pick"],R_pick=bill["R_pick"]))
    def statuses(method):
        return dict(Counter(u[method]["status"] for r in rows for u in r["u"]))
    work = dict(arrivals=len(rows),databases=11,slots=sum(len(r["slots"]) for r in rows),
                raw_texts=sum(len(r["u"]) for r in rows),cached_raw=sum(r["cached"] for r in rows),
                bounded_physical=sum(r["physical"].get("bounded",0) for r in rows),
                native_rechecks=sum(r["physical"].get("native_rechecks",0) for r in rows),
                spider_status=statuses("spider"),native_status=statuses("bird"),
                auditor_formatted_extra=sum(r["physical"].get("bounded",0)+r["cached"]-len(r["u"]) for r in rows),
                shape_revisions={r["id"]:r["shape_revisions"] for r in rows if r["shape_revisions"]},
                bounded_censor_ids=[r["id"] for r in rows if any(u["spider"]["status"] in ("cap","limit") for u in r["u"])],
                native_timeout_ids=[r["id"] for r in rows if any(u["bird"]["status"]=="limit" for u in r["u"])],
                clock=sum(r["clock"] for r in rows),unordered_limit=sum(r["unordered_limit"] for r in rows))
    cache_check=json.loads((HERE/"cache-validation.json").read_bytes())
    assert cache_check["checked"]==work["cached_raw"] and not cache_check["different"]
    work["single_engine_cache_checks"]=cache_check["checked"]
    work["physical_statements"]=work["bounded_physical"]+work["native_rechecks"]+cache_check["checked"]
    diagnoses={}
    for method in ("spider","bird"):
        cold=groups[method+"/frequency/cold"]
        cohorts=defaultdict(list)
        for row,b in zip(rows,cold,strict=True):
            assert b["q"]==row["id"]
            eligible=not (row["clock"] or row["unordered_limit"])
            cohorts["static_shortcuts_allowed" if eligible else "exact_text_guard"].append(b)
            cohorts["reference_all_error" if b["all_error"] else "successful_reference"].append(b)
            constrained=any(v[method]["status"] in ("cap","limit") or v[method]["fstatus"] in ("cap","limit") for v in row["u"])
            cohorts["censored_slot_present" if constrained else "no_censored_slots"].append(b)
            if b["publisher_match"]:
                cohorts["publisher_agrees"].append(b)
        diagnoses[method]={k:dict(n=len(v),G=sum(x["G"] for x in v),R=sum(x["R"] for x in v),
                                  delta=sum(x["R"]-x["G"] for x in v),affected=sum(x["R"]>x["G"] for x in v))
                        for k,v in cohorts.items()}
    summary=dict(work=work,publisher=agreement,conditions=summary,affected_spider_cold_frequency=cases,
                 cold_frequency_diagnostics=diagnoses)
    out.mkdir(exist_ok=True,parents=True)
    buf=io.StringIO(newline="")
    w=csv.DictWriter(buf, fieldnames=list(ledger[0]),lineterminator="\n")
    w.writeheader();w.writerows(ledger)
    payload={"bills.csv.gz":gzip_bytes(buf.getvalue().encode()),
             "summary.json":(json.dumps(summary,sort_keys=True,indent=2)+"\n").encode()}
    for name,data in payload.items():
        (out/name).write_bytes(data)
        if (HERE/"expected"/name).exists():
            if name.endswith(".gz"):
                assert gzip.decompress(data)==gzip.decompress((HERE/"expected"/name).read_bytes())
            else:
                assert data==(HERE/"expected"/name).read_bytes()
    print("Verified",len(rows),"questions and",len(ledger),"paired bills.")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output",required=True,type=Path)
    run(ap.parse_args().output)
