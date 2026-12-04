"""Secondary pre-timing diagnostics; actual held-out bills are reserved for a hindsight oracle."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean

from analysis import ARMS, boot, read, store, unique


def rows(path):
    with path.open() as source:
        return list(csv.DictReader(source))


def summarize_prediction(group):
    return {
        'questions':len(group),
        'dbs':len(set(p['db'] for p in group)),
        'model_top1':sum(int(p['correct']) for p in group),
        'fixed_top1':sum(int(p['fixed_correct']) for p in group),
        'model_regret_ms':mean(float(p['regret_ms']) for p in group),
        'fixed_regret_ms':mean(float(p['fixed_regret_ms']) for p in group),
    }


def main():
    parser=argparse.ArgumentParser()
    for name in ['records','reference','tables']:
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    cohort=rows(args.tables/'questions.csv')
    preds=rows(args.tables/'predictions.csv')
    gold={q['id']:q for q in read(args.reference)}
    slots=read(args.records/'exhaustive-scores.json')['slots']
    questions=defaultdict(list)
    for v in cohort:
        questions[v['engine'],v['revision'],v['id']].append(v)
    groups=defaultdict(list)
    for p in preds:
        groups[p['engine'],p['revision']].append(p)
    strata=[]
    known_bills=[]
    by_db=[]
    repeat=[]
    for (engine,scale), pp in groups.items():
        group={'engine':engine,'revision':int(scale)}
        native={str(q['id']):q['outputs'] for q in read(args.records/f'reference-{engine}-{scale}-0.json.gz')}
        bins=defaultdict(list)
        grouporacle=[]
        for p in pp:
            qid=p['id']
            w=gold[int(qid)]['slots'][slots[qid]]
            hit=native[qid][w['literal']]
            paths=questions[engine,scale,qid]
            latency={(v['rep'],v['arm']):float(v['latency']) for v in paths}
            repeat_winners=[min(ARMS,key=lambda t:latency[str(rep),t]) for rep in (0,1)]
            bins['all'].append(p)
            if hit['status']=='ok':
                bins['native_winner_success'].append(p)
                if unique(w)==unique(hit):
                    bins['native_winner_matches_SQLite_rows'].append(p)
            if repeat_winners[0]==repeat_winners[1]:
                bins['both_repeats_same_fastest_arm'].append(p)
            repeat.append(dict(**group,id=qid,db=p['db'],first=repeat_winners[0],second=repeat_winners[1]))
            predicted_cost={}
            for arm in ARMS:
                logs=[v for v in paths if v['arm']==arm]
                predicted_cost[arm]=mean(float(v['read_count'])*float(p['cx_hat'])+float(v['score_count'])*float(p['cv_hat']) for v in logs)
            chosen=min(ARMS,key=predicted_cost.get)
            regret=float(p['real_'+chosen])-float(p['real_'+p['actual']])
            grouporacle.append(dict(**group,id=qid,db=p['db'],chosen=chosen,actual=p['actual'],hit=int(chosen==p['actual']),regret_ms=regret))
        known_bills.extend(grouporacle)
        for name,ps in bins.items():
            strata.append(dict(**group,subset=name,**summarize_prediction(ps)))
        for db in sorted(set(p['db'] for p in pp)):
            ps=[p for p in pp if p['db']==db]
            by_db.append(dict(**group,db=db,**summarize_prediction(ps)))
    for name,data in [('portable-sensitivity',strata),('oracle-bills',known_bills),('predictions-db',by_db),('repeat-winners',repeat)]:
        store(args.tables/(name+'.csv'),data)

if __name__=='__main__':
    main()
