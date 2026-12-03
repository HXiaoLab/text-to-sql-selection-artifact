"""Reconstruct both native references, audit deliveries, and reaggregate paired call counts."""
from collections import Counter,defaultdict
from pathlib import Path
import json,csv,gzip,hashlib,random,statistics,math
from itertools import combinations
from functools import lru_cache
import argparse

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--addon', type=Path, required=True, help='Directory with tape, publisher hash lists and expected bills')
parser.add_argument('--output', type=Path, required=True, help='Directory where judge results are written')
parser.add_argument('--roster', type=Path, required=True, help='Full immutable BIRD 7B eight-slot roster.jsonl')

args=parser.parse_args()
base=args.addon
dest=args.output
dest.mkdir(parents=True,exist_ok=True)
qrows=[json.loads(l) for l in gzip.open(base/'tape.jsonl.gz','rt')]
official=json.loads(gzip.decompress((base/'publisher-check.json.gz').read_bytes()))
bills=list(csv.DictReader(gzip.open(base/'expected/bills.csv.gz','rt')))
roster=[json.loads(l) for l in args.roster.read_text().splitlines()]
assert len(qrows)==len(roster)==1534
rng=random.Random(42)
fallback=hashlib.sha256(b'Error SQL').hexdigest()
aux={};ref={};bad=defaultdict(list);all_errors=defaultdict(list)
counts=defaultdict(dict)
for q,row in enumerate(qrows):
    assert q==row['id']==roster[q]['q'] and row['db']==roster[q]['family']
    slots=row['slots']
    assert [row['raw_hashes'][i] for i in slots]==roster[q]['slots_sha256'] and len(slots)==8
    for method in ('spider','bird'):
        labels=[v[method]['native'] for v in row['u']]
        slot_labels=[labels[i] for i in slots]
        keys=list(dict.fromkeys(v for v in slot_labels if v>=0))
        if keys:
            winner=min(keys,key=lambda v:(-slot_labels.count(v),slot_labels.index(v)))
            idx=slots[slot_labels.index(winner)]
        else:
            all_errors[method].append(q)
            idx=slots[rng.randrange(len(slots))] if method=='bird' else -1
        hashes=row['raw_hashes' if method=='bird' else 'form_hashes']
        h=hashes[idx] if idx>=0 else fallback
        assert h==official[method][q]
        matched=h==row['publisher_raw' if method=='bird' else 'publisher_form']
        if not matched:bad[method].append(q)
        ref[method,q]=idx,matched,not keys
        fields=[x[method] for x in row['u']]
        lex=[u['lexical'] for u in fields]
        first={lex[j]: j for j in reversed(slots)}
        klist=[first[k] for k in dict.fromkeys(lex[j] for j in slots)]
        weights=Counter(lex[j] for j in slots)
        frequency=sorted(klist,key=lambda j:(-weights[lex[j]],slots.index(j)))
        aux[method,q]=klist,frequency
def ci(vals):
    parts=statistics.quantiles(vals,n=1000,method='inclusive')
    return [round(parts[24],6),round(parts[974],6)]
conditions=defaultdict(list)
assert len(bills)==1534*12
for bill in bills:
    q=int(bill['q']);row=qrows[q];method=bill['interface']; source,freq=aux[method,q]
    rk,ok,allfail=ref[method,q]; gs,rs,gi,ri=[int(bill[k]) for k in ('G','R','G_pick','R_pick')]
    assert int(bill['exhaustive'])==rk and int(bill['publisher_match'])==ok and int(bill['all_error'])==allfail
    assert row['db']==bill['db'] and 0<=gs<=rs<=len(source)==int(bill['keys'])
    order=source if bill['order']=='source' else freq
    already={'cold':[],'first':[source[0]],'full':source}[bill['cache']]
    assert len(already)==int(bill['build'])
    assert list(map(int,bill['trace'].split()))==[i for i in order if i not in already][:rs]
    hashes=row['raw_hashes' if method=='bird' else 'form_hashes']
    expected=hashes[rk] if rk>=0 else fallback
    for i,tag in [(ri,'R'),(gi,'G')]:
        h=hashes[i] if i>=0 else fallback
        if allfail:
            assert i==rk and gs==rs==len(source)-len(already)
        if h!=expected:
            assert tag=='G' and not (row['clock'] or row['unordered_limit'])
            x,t=[row['u'][j][method] for j in (i,rk)]
            assert x['fstatus']==t['fstatus']=='ok' and x['full']==t['full']>=0
    conditions[(method,bill['order'],bill['cache'])].append((q,row['db'],gs,rs))
    assert (q,bill['order'],bill['cache']) not in counts[method]
    counts[method][q,bill['order'],bill['cache']]=gs,rs
summary=json.loads((base/'expected/summary.json').read_text())
result={}
rnd=random.Random(20261202)
bs=[[rnd.randrange(11) for _ in range(11)] for _ in range(20000)]
for k,panel in conditions.items():
    assert len(panel)==1534
    name='/'.join(k); published=summary['conditions'][name]
    sizes=Counter(d for _,d,_,_ in panel);dbs=sorted(sizes)
    deltas=Counter(); affected=Counter()
    for _,db,g,r in panel:
        deltas[db]+=r-g; affected[db]+=int(g<r)
    total=sum(deltas.values()); n=len(panel)
    samples=[100*sum(deltas[dbs[x]] for x in draw)/sum(sizes[dbs[x]] for x in draw) for draw in bs]
    leave={db:round(100*(total-deltas[db])/(n-sizes[db]),6) for db in dbs}
    cg,cr=sum(t[2] for t in panel),sum(t[3] for t in panel)
    assert [cg,cr,total,sum(affected.values()),sum(t>0 for t in deltas.values()),ci(samples),[min(leave.values()),max(leave.values())]]==[published[j] for j in ('G','R','delta','affected','affected_dbs','ci95','leave_one_db_out')]
    most=max(dbs,key=lambda d:deltas[d]);nmost=max(dbs,key=lambda d:sizes[d])
    result[name]=dict(G=cg,R=cr,extra=total,affected=sum(affected.values()),affected_dbs=[d for d in dbs if affected[d]],rate=100*total/n,ci=ci(samples),largest_effect=(most,deltas[most],leave[most]),largest_db=(nmost,sizes[nmost],leave[nmost]),loo=leave,examples=sorted([p for p in panel if p[3]>p[2]],key=lambda p:(p[2]-p[3],p[0]))[:4],hist=dict(Counter(r-g for q,d,g,r in panel)))
out=dict(sha={f:hashlib.sha256((base/f).read_bytes()).hexdigest() for f in ('tape.jsonl.gz','expected/bills.csv.gz','publisher-check.json.gz')},references=dict(all_error=all_errors,mismatching_ids=bad),conditions=result)
(dest/'review.json').write_text(json.dumps(out,indent=2)+'\n')
for k in ('spider/frequency/cold','bird/frequency/cold','spider/source/cold','spider/frequency/first'):
 print(k,result[k])
print('publisher',dict(bad),'all_error',dict(all_errors))
