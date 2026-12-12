"""Compare a fresh source acquisition with the archived numeric interface."""
import argparse
import gzip
import json
from pathlib import Path

from project_observations import ids, vote


ROOT = Path(__file__).resolve().parent.parent


def records(path):
    with (gzip.open if path.suffix=='.gz' else open)(path,'rt') as f:
        return [json.loads(line) for line in f]


def compare(name, actual, expected):
    mismatches=[]
    for i,(a,b) in enumerate(zip(actual,expected,strict=True)):
        diffs=[key for key in b if a.get(key)!=b[key]]
        if diffs:
            mismatches.append([i+1,diffs])
    print(json.dumps({'source':name,'compared':len(expected),'different':len(mismatches),'first_differences':mismatches[:20]},indent=2))
    if mismatches:
        raise SystemExit(1)


def lever(folder,expected):
    got=[]
    for q in records(folder/'lever-tape.jsonl.gz'):
        s=q['slots']
        got.append(dict(old_single=q['old_single'],text=ids(i['sha'] for i in s),ord=ids(i.get('ord') for i in s),
                        bag=ids(i.get('bag') for i in s),status=[i['status'] for i in s],
                        volatile=[i['volatile'] for i in s],unordered_limit=[i['unordered_limit'] for i in s]))
    required=[dict(old_single=q['old_single'],text=[s['sha'] for s in q['slots']],
                   **{name:[s[name] for s in q['slots']] for name in ['ord','bag','status','volatile','unordered_limit']})
              for q in expected]
    compare('lever-sql',got,required)
    if (folder/'native.jsonl').is_file():
        scored=records(folder/'native.jsonl')
        exact=sum(s['logs']==[v['logyes'] for v in q['slots']] for s,q in zip(scored,expected,strict=True))
        winner=sum(s['single']==q['old_single'] for s,q in zip(scored,expected,strict=True))
        worst=max(abs(x-v['logyes']) for s,q in zip(scored,expected,strict=True) for x,v in zip(s['logs'],q['slots'],strict=True))
        print(json.dumps(dict(fresh_logprob_max_abs_difference=worst,exact_score_vectors=exact,
                              same_individual_winner=winner,total=len(expected))))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['vote','lever'])
    parser.add_argument('folder',type=Path)
    a=parser.parse_args()
    tape=a.mode
    expected=records(ROOT/'tapes'/(tape+'.jsonl.gz'))
    if a.mode=='vote':compare('omni-vote',vote(a.folder),expected)
    elif a.mode=='lever':lever(a.folder,expected)
