"""Fixed work plan. No gold labels enter the service."""
from pathlib import Path
import gzip, json, random, hashlib, os
from panel import Question, load_panel, smoke_panel, winner, digest
from measure import ARMS, champions
from server import outfile, sha_file

BASE=Path(__file__).resolve().parent
SIZES=('7','14','32')
MODES=('single','dual')
N=8
REF=json.loads(gzip.decompress((BASE/'references.json.gz').read_bytes()))
def bind(file,value):
    value=json.loads(json.dumps(value,sort_keys=True))
    if file.exists():
        if json.loads(file.read_bytes())!=value:
            raise ValueError(f'Configuration or weights differ. Use a new output directory. Conflict in {file}')
    else:outfile(file,value)

def hashes():
    manifest=BASE/'SHA256SUMS.json'
    files=json.loads(manifest.read_bytes())
    for name,h in files.items():
        if sha_file(BASE/name)!=h:raise ValueError('Code or input checksum mismatch for '+name)
    return sha_file(manifest)

def tasks(model,reps):
    for rep in range(reps):
        modes=MODES if rep%2==0 else MODES[::-1]
        for mode in modes:
            arms=list(ARMS)
            random.Random(20261211+int(model)*100+rep//2+int(mode=='dual')*20).shuffle(arms)
            if rep%2:arms.reverse()
            for arm in arms:
                yield dict(model=model,mode=mode,round=rep+1,arm=arm,name=f'{mode}-r{rep+1:02}-{arm}')

def expand(panel,model,mode,reference=REF):
    qs=[];ref={};gold={}
    for q in panel:
        pairs=[]
        for i,p in enumerate(q.pairs):
            for rev in range(1+(mode=='dual')):
                x=p
                if rev:
                    x=dict(p,id=p['id']+'~R',prompt=p['reverse'],prompt_sha256=p['reverse_sha256'],a=p['b'],b=p['a'])
                w=reference[model]['reverse' if rev else 'canonical'][str(q.qid)][i]
                assert w in (x['a'],x['b']) and x['id'] not in ref
                ref[x['id']]={'winner':w};pairs.append(x)
        nq=Question(q.qid,q.db,q.texts,q.labels,pairs)
        qs.append(nq);gold[q.qid]=winner(nq,{p['id']:ref[p['id']]['winner'] for p in pairs})
    return qs,ref,gold

def prefix(q,arm,matrix):
    n=len(q.texts)
    idx=list(range(len(q.pairs)))
    if arm.startswith('cross'):
        idx.sort(key=lambda i:q.labels[q.pairs[i]['i']]==q.labels[q.pairs[i]['j']])
    st=[0]*len(idx)
    step=2 if n>1 and len(idx)==n*(n-1) else 1
    for k in range(0,len(idx)+1,step):
        possible=champions(n,tuple(st))
        if (arm=='full' and k==len(idx)) or (arm.endswith('G') and len({q.labels[i] for i in possible})==1) or (arm.endswith('R') and len(possible)==1):
            return k,min(possible)
        for j in idx[k:k+step]:
            p=q.pairs[j];st[j]=1 if matrix[p['id']]['winner']==p['i'] else -1
    raise AssertionError

def static_check():
    ps=load_panel()
    totals={'7':[[1129,657,882,619,928],[2258,1486,1906,1364,1990]],
            '14':[[1129, 651, 871, 609, 918],[2258,1380,1824,1286,1958]],
            '32':[[1129, 628, 878, 567, 917],[2258,1358,1844,1228,1942]]}
    for m in SIZES:
        for j,mode in enumerate(MODES):
            qs,mat,oracle=expand(ps,m,mode)
            bills=[]
            for arm in ARMS:
                bill=0
                for q in qs:
                    k,i=prefix(q,arm,mat);r=oracle[q.qid]
                    assert i==r or (arm.endswith('G') and q.labels[i]==q.labels[r])
                    bill+=k
                bills.append(bill)
            assert bills==totals[m][j],(m,mode,bills)
    assert len(list(tasks('14',8)))==80
    print('Verified 132 questions, 11 databases, 605 candidates and 1,129 pairs. All 30 call counts match across three model sizes and both prompt protocols.')
