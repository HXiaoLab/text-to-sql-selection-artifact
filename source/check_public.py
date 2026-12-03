"""Compare a fresh source acquisition with the archived numeric interface."""
import argparse
import gzip
import json
from pathlib import Path

from project_observations import ids, vote, fields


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


def external(folder, expected):
    raw=records(folder/'measurements.jsonl.gz')
    measured={(r['panel'],r['id']):r for r in raw}
    # The question and family numbers in the publication use the full, eligible
    # public release. TableQA-8 is a subset so it introduces no additional IDs.
    base=lambda p:'TableQA' if p.startswith('TableQA') else p
    ids_={k:i+1 for i,k in enumerate(sorted({(base(r['panel']),r['id']) for r in raw}))}
    cls={k:i+1 for i,k in enumerate(sorted({(base(r['panel']),r['family']) for r in raw}))}
    names='panel slots shape weak full width nrows nweak status order_sensitive dynamic'
    got=[fields(r,names)|dict(question=ids_[base(r['panel']),r['id']],cluster=cls[base(r['panel']),r['family']]) for r in measured.values()]
    panels={r['panel'] for r in raw}
    assert panels in ({'Spider2','TableQA'},{'Spider2','TableQA','TableQA-8'})
    truth=[fields(r,names+' question cluster') for r in expected if r['panel'] in panels]
    by_id=lambda r:(r['panel'],r['question'])
    compare('external-sql',sorted(got,key=by_id),sorted(truth,key=by_id))


def flash(folder,expected,panel):
    source=ROOT/'source'/'flash'/'cross_source'/'slot-sha256.json'
    seal=json.loads(source.read_text())[panel]
    raw=records(folder/'groups.jsonl')
    data={str(q['qid']):q for q in raw if q.get('panel','primary')=='primary'}
    truth=[r for r in expected if r['panel']==panel]
    compared=0
    largest=0
    matches=0
    for s,r in zip(seal,truth,strict=True):
        bank=data[str(s['id'])]
        groups=bank['groups']
        native=[None]*len(r['native'])
        for g in groups:
            for slot in g['slots']:native[slot]=g['slot']
        assert native==r['native'], (s['id'],'native groups')
        stored=dict(r['scores'])
        assert set(stored)=={g['slot'] for g in groups}
        for g in groups:
            old=stored[g['slot']]
            if old is None:assert g['p_yes'] is None
            else:
                delta=abs(old-g['p_yes'])
                largest=max(largest,delta)
                matches+=int(delta==0)
                compared+=1
    print(json.dumps(dict(panel=panel,matched_group_structures=len(truth),compared_scores=compared,
                          identical_fresh_probabilities=matches,max_abs_difference=largest)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['vote','lever','external','qwen','omni','luthor'])
    parser.add_argument('folder',type=Path)
    a=parser.parse_args()
    tape=a.mode if a.mode in ['vote','lever','external'] else 'flash'
    expected=records(ROOT/'tapes'/(tape+'.jsonl.gz'))
    if a.mode=='vote':compare('omni-vote',vote(a.folder),expected)
    elif a.mode=='lever':lever(a.folder,expected)
    elif a.mode=='external':external(a.folder,expected)
    else:flash(a.folder,expected,a.mode)
