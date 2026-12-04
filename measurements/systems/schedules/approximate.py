"""Out-of-database tuning of approximate score budgets for two exact-delivery contracts."""
import argparse
from collections import Counter, defaultdict
import math
import os
from pathlib import Path
import numpy as np
from common import intervals, lines, module, save_csv


def grid(family):
    if family=="topk":return [None,*range(50,0,-1)]
    return [None,0,.001,.003,.01,.03,.1,.3,1,3,10,float("inf")]


def paths(q,lib):
    """The prefix trace is built using only scores purchased at that prefix."""
    v=lib.Visible(q); values={key:q["slots"][slots[0]]["logyes"] for key,slots in v.members.items()}
    full=[lib.f32(v.prior[j]+values[k]) for j,k in enumerate(v.keys)]
    ref=max(v.source,key=lambda j:(full[j],-j));history=defaultdict(list)
    observed={}; exact={}
    for paid in range(len(v.members)+1):
        inc,viable=v.viable(observed);out=min(viable)
        for goal in ("G","R"):
            if goal in exact:continue
            labels=v.labels[goal]
            if all(labels[j]==labels[out] for j in viable):
                exact[goal]=(paid,out)
                assert labels[out]==labels[ref]
            elif inc is not None:
                remaining=[v.prior[j] for j in viable if j not in observed and labels[j]!=labels[inc]]
                assert remaining
                history[goal].append((paid,inc,max(remaining)-observed[inc]))
        if len(exact)==2:break
        i=v.next_slot("prior",viable,inc,observed)
        for j in v.members[v.keys[i]]:observed[j]=lib.f32(v.prior[j]+values[v.keys[i]])
    check,_=lib.serve(v,'prior',values.__getitem__)
    assert check==exact
    results={}
    for goal in "GR":
        for fam in ('topk','margin'):
            for param in grid(fam):
                ans=exact[goal]
                if param is not None:
                    for paid,slot,slack in history[goal]:
                        if (paid>=param if fam=="topk" else slack<=param):
                            ans=paid,slot
                            break
                results[goal,fam,param]=ans
    return v,ref,exact,results


def questions(artifact,bird,spider_gold,panel):
    if panel=="Spider":
        for q,g in zip(lines(artifact/"tapes/lever.jsonl.gz"),lines(spider_gold),strict=True):
            assert g["question"]==q["question"] and len(g["ex"])==len(q["slots"])
            yield q,g["db"],g["ex"],"ok"
    else:
        for q in lines(bird):
            yield q,q["db"],[s["ex"] for s in q["slots"]],q["gold_status"]


def run_panel(panel, qs,lib):
    record=[];calibration=[];metadata=[];counts=Counter()
    for q,db,ex,gold_status in qs:
        v,ref,exact,opts=paths(q,lib)
        counts["slots"]+=len(q["slots"]);counts["keys"]+=len(v.members)
        counts["gold_"+gold_status]+=1
        counts["all_failed"]+=all(s["status"]!="ok" for s in q["slots"])
        counts["errors"]+=sum(s["status"]!="ok" for s in q["slots"])
        for s in q["slots"]:counts['slot_'+s['status']]+=1
        record.append((q["question"],db,ex,v.labels,ref,exact,opts))
    dbs=sorted({r[1] for r in record});idx=np.array([dbs.index(r[1]) for r in record])
    decisions=[]
    for goal in "GR":
        def append(i,family,level,choice,action,train_loss=None,train_n=None):
            qid,db,ex,labels,ref,exact,_=record[i]
            paid,chosen=action;ref_ex=ex[ref];new_ex=ex[chosen]
            observed=int(ref_ex is not None and new_ex is not None)
            assert (ref_ex is None)==(new_ex is None)
            decisions.append(dict(panel=panel,question=qid,db=db,goal=goal,family=family,budget=level,
                   parameter="exact" if choice is None else str(choice), paid=paid,exact_paid=exact[goal][0],
                   saved=exact[goal][0]-paid,slot=chosen,ref_slot=ref,
                   G_miss=int(labels["G"][chosen]!=labels["G"][ref]),R_miss=int(labels["R"][chosen]!=labels["R"][ref]),
                   gold_scorable=observed,ref_EX="" if ref_ex is None else ref_ex,new_EX="" if new_ex is None else new_ex,
                   rescue=int(observed and new_ex>ref_ex),harm=int(observed and new_ex<ref_ex),
                   training_misses="" if train_loss is None else train_loss,training_n="" if train_n is None else train_n))
        for i,r in enumerate(record):append(i,"exact",0,None,r[5][goal])
        for family in ("topk","margin"):
            params=grid(family)
            losses=np.array([[r[3][goal][r[6][goal,family,p][1]]!=r[3][goal][r[4]] for p in params] for r in record])
            buys=np.array([[r[6][goal,family,p][0] for p in params] for r in record])
            for fold,db in enumerate(dbs):
                test=np.flatnonzero(idx==fold);train=idx!=fold;n=int(train.sum())
                totals=buys[train].sum(0);errs=losses[train].sum(0)
                for alpha in (1,5):
                    eligible=[j for j in range(len(params)) if 100*int(errs[j])<=alpha*n]
                    best=min(eligible,key=lambda j:(totals[j],errs[j],j))
                    choice=params[best]
                    calibration.append(dict(panel=panel,db=db,goal=goal,family=family,budget=alpha,n_train=n,n_test=len(test),
                              selected="exact" if choice is None else str(choice),train_purchases=int(totals[best]),
                              train_misses=int(errs[best]),test_misses=int(losses[test,best].sum())))
                    for i in test:
                        append(i,family,alpha,choice,record[i][6][goal,family,choice],int(errs[best]),n)
    if panel=="Spider":
        assert len(record)==1032
        assert tuple(sum(r[5][c][0] for r in record) for c in "GR")==(2176,2786)
    else:assert len(record)==500
    return decisions,calibration,dict(panel=panel,n=len(record),dbs=len(dbs),**counts)


def summarize(rows):
    grouped=defaultdict(list)
    for r in rows:grouped[r["panel"],r["goal"],r["family"],r["budget"]].append(r)
    summary=[]
    for (panel,goal,fam,budget),rs in grouped.items():
        n=len(rs);fields=["saved","G_miss","R_miss"]
        ci=intervals(rs,"db",fields)
        valid=[r for r in rs if r["gold_scorable"]]
        gains=sum(r["rescue"] for r in valid);losses=sum(r["harm"] for r in valid)
        ex_ci=intervals([dict(r,ex_delta=r["rescue"]-r["harm"]) for r in valid],"db",["ex_delta"])["ex_delta"]
        row=dict(panel=panel,goal=goal,family=fam,budget=budget,n=n,clusters=len({r["db"] for r in rs}),
                 paid=sum(r["paid"] for r in rs),exact_paid=sum(r["exact_paid"] for r in rs),
                 saved=sum(r["saved"] for r in rs),gold_n=len(valid),ref_EX=sum(r["ref_EX"] for r in valid),
                 new_EX=sum(r["new_EX"] for r in valid),rescue=gains,harm=losses,EX_change_pp=round(100*(gains-losses)/len(valid),5),
                 EX_lo=ex_ci[0],EX_hi=ex_ci[1])
        row["pct_saved"]=round(100*row["saved"]/row["exact_paid"],5)
        for k in fields:
            row[k+"_count"]=sum(r[k] for r in rs)
            row[k+"_per100"]=round(100*row[k+"_count"]/n,5)
            row[k+"_lo"],row[k+"_hi"]=ci[k]
        summary.append(row)
    return summary


def main(a,bird,spider_gold,out,panels):
    os.environ["SQL_IDENTITY_OUTPUT"]=str(out);os.environ["SQL_IDENTITY_ARTIFACT"]=str(a)
    lib=module(a/"new/section5/lever/replay.py","published_bounds")
    all_rows=[];folds=[];coverage=[]
    for panel in panels:
        r,f,c=run_panel(panel,questions(a,bird,spider_gold,panel),lib)
        all_rows+=r;folds+=f;coverage.append(c)
    out.mkdir(parents=True,exist_ok=True)
    save_csv(out/"approx-questions.csv.gz",all_rows)
    save_csv(out/"approx-folds.csv",folds)
    save_csv(out/"approx-summary.csv",summarize(all_rows))
    import json
    (out/"approx-coverage.json").write_text(json.dumps(coverage,indent=2,sort_keys=True)+"\n")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ('artifact','bird','spider_gold','out'):p.add_argument(name,type=Path)
    p.add_argument('--panels',nargs='+',default=['Spider','BIRD'])
    x=p.parse_args();main(x.artifact.resolve(),x.bird,x.spider_gold,x.out,x.panels)
