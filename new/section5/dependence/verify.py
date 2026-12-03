"""Reconstruct empirical predictions and hard certificates; enumerate a tiny joint oracle."""
import argparse
from collections import Counter
from functools import cache
import gzip
from itertools import permutations, product
import json
from math import isclose, log, prod
from pathlib import Path

ENDPOINTS = ("materialized", "guarded", "text")


def eq(a, b):
    assert isclose(a, b, rel_tol=1e-10, abs_tol=1e-10), (a, b)


def winner(values):
    return max(range(len(values)), key=values.__getitem__)


def possible(partial):
    # All-unread-zero baseline, then each unread candidate alone set to one.
    base = tuple(0 if s is None else s for s in partial)
    choices = {winner(base)}
    for i, s in enumerate(partial):
        if s is None:
            choices.add(winner(base[:i]+(1,)+base[i+1:]))
    return choices


def raw(artifact):
    folder = artifact / "new/bird-purchase-order/evidence"
    with gzip.open(folder/"capture.json.gz","rt") as stream:
        arrivals = json.load(stream)
    measured = {r["q"]:{v["key"]:v["score"] for v in r["verifications"]}
                for r in json.loads((folder/"scores.json").read_text())}
    out=[]
    for r in arrivals:
        leading = max(s["tier"] for s in r["slots"])
        seen = set()
        labels = {ep:[] for ep in ENDPOINTS}
        score = []
        for s in r["slots"]:
            key = s["key"]
            if s["tier"] != leading or key in seen:
                continue
            seen.add(key)
            execution = r["executions"][s["text"]]
            assert execution["text"]==s["text"]
            literal = ("sql",execution["sql_hash"])
            rows = ("result",execution["result_hash"]) if leading else literal
            guard = leading>0 and execution["rows"]<=1 and execution["stable"] and not execution["hazard"]
            labels["materialized"].append(rows)
            labels["guarded"].append(rows if guard else literal)
            labels["text"].append(literal)
            if r["q"] in measured:
                score.append(measured[r["q"]][key])
        assert len(labels["text"])==len(set(labels["text"]))
        def trigger(labs):
            return len(labs)>=3 and sum(l!=labs[0] for l in labs)==1
        assert bool(score)==(trigger(labels["materialized"]) or trigger(labels["guarded"]))
        out.append(dict(q=r["q"], family=r["family"], labels=labels, score=score))
    return out


def direct_marginals(rows, endpoint):
    # Count the training observations by scanning the actual hash equivalence labels.
    events=[]
    for r in rows:
        labels = r["labels"][endpoint]
        for i, (s,l) in enumerate(zip(r["score"],labels)):
            events.append((i,labels.count(l)>1,0 if s==0 else 2 if s==1 else 1))
    def counts(events,prior,strength):
        n = Counter(k for i,sh,k in events)
        return [(n[k]+prior[k]*strength)/(sum(n.values())+strength) for k in range(3)]
    pooled = counts(events,[1/3]*3,3)
    model={}
    for i in range(8):
        local = [e for e in events if e[0]==i]
        rank = counts(local,pooled,6)
        for shared in (True,False):
            model[i,shared] = counts([e for e in local if e[1]==shared],rank,6)
    return model


def scoring_row(r,endpoint,model):
    labels = r["labels"][endpoint]
    p = tuple(model[i,labels.count(label)>1] for i,label in enumerate(labels))
    cats = tuple(0 if c==0 else 2 if c==1 else 1 for c in r["score"])
    return p,cats


def vector_mass(p, cats, w):
    # Written directly in terms of the matched marginal masses.
    numer = prod(z[k] - (w if k==0 else 0) for z,k in zip(p,cats))
    return numer/(1-w)**(len(cats)-1) + (w if all(k==0 for k in cats) else 0)


def check_forecasts(measured, endpoint, folds, records):
    for db,fold in folds.items():
        train = [r for r in measured if r["family"]!=db]
        test = [r for r in measured if r["family"]==db]
        assert len(train)==fold["training"] and len(test)==fold["n"]
        model = direct_marginals(train,endpoint)
        examples = [scoring_row(r,endpoint,model) for r in train]
        candidates = []
        for percent in range(100):
            t = percent/100
            candidates.append(sum(log(vector_mass(p,y,t*min(z[0] for z in p))) for p,y in examples))
        assert max(range(100),key=candidates.__getitem__)/100==fold["strength"]
        for r in test:
            p,cats = scoring_row(r,endpoint,model)
            row=records[r["q"],endpoint]
            assert row["all_zero"] == all(k==0 for k in cats)
            for name,t in (("independent",0),("dependent",fold["strength"])):
                w=t*min(z[0] for z in p)
                value=vector_mass(p,(0,)*len(cats),w)
                after=[vector_mass((p[0],p[i]),(cats[0],cats[i]),w)/p[0][cats[0]]
                       for i in range(1,len(cats))]
                eq(value,row["predictions"][name]["all_zero"])
                eq(-sum(map(log,after))/len(after),row["predictions"][name]["sibling_log_loss"])


def check_group(items, table):
    n=len(items)
    assert n==table["n"] and sum(r["all_zero"] for r in items)==table["actual_all_zero"]
    for name in ("dependent","independent"):
        predictions=[(r["predictions"][name],r["all_zero"]) for r in items]
        block=table["predictions"][name]
        eq(sum(p["all_zero"] for p,_ in predictions),block["expected_all_zero"])
        eq(sum((p["all_zero"]-y)**2 for p,y in predictions)/n,block["all_zero_brier"])
        eq(sum(p["sibling_log_loss"] for p,_ in predictions)/n,block["sibling_log_loss"])
    for name,total in table["calls"].items():
        assert sum(len(r["paths"][name]) for r in items)==total
        differences=[len(r["paths"][name])-len(r["paths"]["dependent_adaptive"]) for r in items]
        assert table["paired_vs_dependent_adaptive"][name] == {
            "saved":sum(max(d,0) for d in differences),"added":sum(max(-d,0) for d in differences),
            "saved_q":sum(d>0 for d in differences),"added_q":sum(d<0 for d in differences)}


def tiny_oracle():
    # Only this synthetic check imports a planner, as the object being tested.
    from replay import JointPlanner
    labels = ("a","a","b","a")
    p = ((0.6,0.1,0.3),(0.7,0.15,0.15),(0.53,0.2,0.27),(0.4,0.1,0.5))
    n=len(p)
    checked = Counter()
    for t in (0,0.6,0.99):
        w=t*min(m[0] for m in p)
        model=JointPlanner(labels,p,t)
        worlds={}
        for cats in product(range(3),repeat=n):
            worlds[tuple((0,0.5,1)[k] for k in cats)]=vector_mass(p,cats,w)
        eq(sum(worlds.values()),1)
        @cache
        def exact(prefix):
            matches=[(u,weight) for u,weight in worlds.items() if
                     all(x is None or u[i]==x for i,x in enumerate(prefix))]
            feasible={winner(u) for u,weight in matches}
            assert feasible==possible(prefix)
            state=model.start
            for i,x in enumerate(prefix):
                if x is not None:
                    state=model.advance(state,i,x)
            assert set(model.winners(state)) == feasible
            prob=sum(weight for u,weight in matches)
            done=len({labels[i] for i in feasible})==1
            costs=[]
            for i,x in enumerate(prefix):
                if x is not None:
                    continue
                probabilities=[sum(weight for u,weight in matches if u[i]==v)/prob for v in (0,0.5,1)]
                for a,b in zip(probabilities,model.prediction(state,i)):
                    eq(a,b)
                checked["conditional_distributions"]+=1
                children=[prefix[:i]+(v,)+prefix[i+1:] for v in (0,0.5,1)]
                costs.append(1+sum(q*exact(child) for q,child in zip(probabilities,children)))
            expected=0 if done else min(costs)
            eq(expected, model.adaptive(state)[0])
            checked["bellman_states"]+=1
            return expected
        blank=(None,)*n
        exact(blank)
        scored={}
        for order in permutations(range(n)):
            loss=0.0
            for u,weight in worlds.items():
                visible=[None]*n
                for i in order:
                    if len({labels[j] for j in possible(visible)})==1:
                        break
                    loss+=weight
                    visible[i]=u[i]
            scored[order]=loss
        value,order=model.static_order()
        eq(scored[order],min(scored.values()))
        eq(value,scored[order])
        checked["fixed_permutations"]+=len(scored)
    return dict(checked)


def audit(artifact, output):
    rows=raw(artifact)
    measured=[r for r in rows if r["score"]]
    data=list(map(json.loads,(output/"decisions.jsonl").read_text().splitlines()))
    trace={(r["q"],r["endpoint"]):r for r in data}
    assert len(data)==len(trace)==len(measured)*3==540
    summary=json.loads((output/"summary.json").read_text())
    assert (summary["measured"],summary["fallback"])==(len(measured),len(rows)-len(measured))
    checks=Counter()
    for ep in ENDPOINTS:
        block=summary["endpoints"][ep]
        check_forecasts(measured,ep,block["folds"],trace)
        assert block["fallback_zero"]==sum(not r["score"] and len(set(r["labels"][ep]))==1 for r in rows)
        for group,items in [(block,[x for x in data if x["endpoint"]==ep])]+[
            (fold,[x for x in data if x["endpoint"]==ep and x["family"]==db])
            for db,fold in block["folds"].items()]:
            check_group(items,group)
        for r in measured:
            gold=winner(r["score"])
            labels=r["labels"][ep]
            item=trace[r["q"],ep]
            assert item["family"]==r["family"]
            for path in item["paths"].values():
                observation=[None]*len(r["score"])
                for i in path:
                    assert len({labels[k] for k in possible(observation)})>1
                    assert observation[i] is None
                    observation[i]=r["score"][i]
                    checks["uncertified_prefixes"]+=1
                assert {labels[k] for k in possible(observation)}=={labels[gold]}
                checks["certified_trajectories"]+=1
    checks["held_out_forecasts_per_metric"]=len(trace)*2
    checks["independent_fold_fits"]=len(summary["endpoints"])*len(block["folds"])
    checks.update(tiny_oracle())
    (output/"verified.json").write_text(json.dumps(dict(checks),indent=2,sort_keys=True)+"\n")
    print(json.dumps(dict(checks),sort_keys=True))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--artifact",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    args=ap.parse_args()
    audit(args.artifact,args.output)
