"""Fixed work plan. No gold labels enter the service."""
from pathlib import Path
import gzip, json, random, hashlib, os
from panel import Question, load_panel, smoke_panel, winner, digest
from measure import ARMS, champions
from server import outfile, sha_file

BASE=Path(__file__).resolve().parent
SIZES=('14',)
MODES=('single','dual')
N=8
REF=json.loads(gzip.decompress((BASE/'references.json.gz').read_bytes()))
def bind(file,value):
    value=json.loads(json.dumps(value,sort_keys=True))
    if file.exists():
        if json.loads(file.read_bytes())!=value:
            raise ValueError(f'拒绝混合不兼容的配置或权重，请使用独立输出目录 {file}')
    else:outfile(file,value)

def hashes():
    manifest=BASE/'SHA256SUMS.json'
    files=json.loads(manifest.read_bytes())
    for name,h in files.items():
        if sha_file(BASE/name)!=h:raise ValueError('程序或输入校验失败 '+name)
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

def expand(panel,model,mode):
    qs=[];ref={};gold={}
    for q in panel:
        pairs=[]
        for i,p in enumerate(q.pairs):
            for rev in range(1+(mode=='dual')):
                x=p
                if rev:
                    x=dict(p,id=p['id']+'~R',prompt=p['reverse'],prompt_sha256=p['reverse_sha256'],a=p['b'],b=p['a'])
                w=REF[model]['reverse' if rev else 'canonical'][str(q.qid)][i]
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

