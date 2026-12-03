"""Retrospective database-held-out BIRD calibration and joint-score diagnostics."""
import argparse
from collections import Counter, defaultdict
from functools import cache
import json
from math import prod
from pathlib import Path

from planner import Planner, SUPPORT
from replay import ENDPOINTS, POLICIES, encode_decisions, read_inputs, serve, trainer
from summarize import interval


def category(score):
    return 0 if score == 0 else (2 if score == 1 else 1)


def regularize(counter, pseudocount):
    total = counter.total() + sum(pseudocount)
    return tuple((counter[k] + pseudocount[k]) / total for k in range(3))


def local_fitter(measured):
    @cache
    def fit(family, endpoint):
        ranked = defaultdict(Counter)
        shared_ranked = defaultdict(Counter)
        pooled = Counter()
        for r in measured:
            if r["family"] == family:
                continue
            labels = r["labels"][endpoint]
            for i, score in enumerate(r["scores"]):
                k = category(score)
                pooled[k] += 1
                ranked[i][k] += 1
                shared_ranked[(i,labels.count(labels[i]) > 1)][k] += 1
        global_p = regularize(pooled, (1,1,1))
        local_p = {}
        for i in range(8):
            rank_p = regularize(ranked[i], [6*p for p in global_p])
            for shared in (False, True):
                local_p[i,shared] = regularize(shared_ranked[i,shared], [6*p for p in rank_p])
        return local_p
    return fit


def joint_diagnostics(rows, primary_prior):
    out = {}
    for panel in ("natural","stress","bird"):
        selected = [r for r in rows if r["panel"] == panel and r["scores"]]
        actual = Counter(category(value) for r in selected for value in r["scores"])
        expected = [sum(p[k] for r in selected for p in primary_prior(r["family"])[:r["n"]])
                    for k in range(3)]
        out[panel] = dict(requests=len(selected),paid_leading_scores=actual.total(),
                observed_zero_interior_one=[actual[k] for k in range(3)],modeled_zero_interior_one=expected,
                observed_all_zero=sum(all(s==0 for s in r["scores"]) for r in selected),
                observed_all_one=sum(all(s==1 for s in r["scores"]) for r in selected),
                modeled_all_zero=sum(prod(p[0] for p in primary_prior(r["family"])[:r["n"]]) for r in selected),
                modeled_all_one=sum(prod(p[2] for p in primary_prior(r["family"])[:r["n"]]) for r in selected))
    return out


def branch_example(row, endpoint, probabilities, arms):
    labels = row["labels"][endpoint]
    p = Planner(labels, probabilities)
    state = p.start
    steps = []
    for i in arms["adaptive"]["path"]:
        alternatives = {str(score):p.adaptive(p.advance(state,i,score))[1]
                        for score in SUPPORT}
        steps.append(dict(purchase=i,actual_score=row["scores"][i],next_by_score=alternatives))
        state = p.advance(state,i,row["scores"][i])
    return dict(q=row["q"],family=row["family"],endpoint=endpoint,labels=labels,
                adaptive=steps,static=arms["static"]["path"],native=row["reference"])


def main(source,out):
    data,_,_ = read_inputs(source)
    bird = [r for r in data if r["panel"] == "bird"]
    measured = [r for r in bird if r["scores"]]
    fit = local_fitter(measured)
    diagnostics = joint_diagnostics(data,trainer(data))
    rows = []
    summary = {}
    for endpoint in ENDPOINTS:
        by_q = {}
        examples = {}
        for r in measured:
            labels = r["labels"][endpoint]
            model = fit(r["family"],endpoint)
            probs = [model[i,labels.count(label)>1] for i,label in enumerate(labels)]
            arms = {}
            for policy in POLICIES:
                value,_ = serve(labels,probs,policy,r["scores"].__getitem__)
                assert labels[value["chosen"]] == labels[r["reference"]]
                arms[policy] = value
            assert arms["adaptive"]["expected"] <= arms["static"]["expected"]+1e-9
            by_q[r["q"]] = arms
            difference = len(arms["static"]["path"])-len(arms["adaptive"]["path"])
            if difference:
                kind = "saved" if difference>0 else "added"
                if kind not in examples:
                    examples[kind] = branch_example(r,endpoint,probs,arms)
            rows.append(dict(q=r["q"],family=r["family"],endpoint=endpoint,policies=arms))
        table = {arm:sum(len(v[arm]["path"]) for v in by_q.values()) for arm in POLICIES}
        comparison = {}
        for baseline in POLICIES[:-1]:
            d = [len(by_q[r["q"]][baseline]["path"])-len(by_q[r["q"]]["adaptive"]["path"])
                 if r["q"] in by_q else 0 for r in bird]
            comparison[baseline] = dict(gross_saved=sum(max(0,x) for x in d),gross_added=sum(max(0,-x) for x in d),
                          better=sum(x>0 for x in d),worse=sum(x<0 for x in d),
                          per_100=100*sum(d)/len(d),ci95=interval(bird,d))
        summary[endpoint] = dict(calls=table,comparisons=comparison,first_examples=examples,
                      visited_branch_questions=sum(v["adaptive"]["branches"]>0 for v in by_q.values()),
                      visited_branch_states=sum(v["adaptive"]["branches"] for v in by_q.values()),
                      modeled_calls={p:sum(v[p]["expected"] for v in by_q.values()) for p in ("adaptive","static")})
    (out/"calibration-decisions.jsonl.gz").write_bytes(encode_decisions(rows))
    (out/"calibration.json").write_text(json.dumps(dict(primary_prior_diagnostics=diagnostics,
                              sensitivity=summary),sort_keys=True,indent=2)+'\n')


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("out",type=Path)
    args=p.parse_args()
    main(args.source,args.out)
