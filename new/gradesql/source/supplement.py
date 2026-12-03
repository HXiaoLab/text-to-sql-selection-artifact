"""Remote reproduction and two independent full-decode checks on first real requests missed by the fixed file-zero rule."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import time
import torch
from transformers import AutoTokenizer
from acquire import write
from verify_worker import score


def supplement(model):
    ledger=json.loads(Path('ledger.json').read_bytes());inputs=json.loads(Path('private-input.json').read_bytes());pools=json.loads(Path('private-pools.json').read_bytes());tok=AutoTokenizer.from_pretrained('weights/base');yes,no=[tok.convert_tokens_to_ids(t) for t in ('ĠYes','ĠNo')];out=[]
    for f in range(8):
        r=next(r for r in ledger if r['family']==f and r['slots']);v=r['verifications'][0]
        if 'repeat_score' in v:continue
        q=r['q'];row=inputs[q];txt=pools[q][0];prompt='Question: '+row['question']+'\n'+row['ddl']+'\n'+row['question']+'\nSQL: '+txt+'\nIs the SQL correct?';tokens=tok(prompt,return_tensors='pt');ids=tokens.input_ids[0].tolist();digest=sha256(struct.pack('<'+'I'*len(ids),*ids)).hexdigest();assert digest==v['hash'];seed=int(digest[:8],16)%2147483647
        p,pos,length,seconds=score(model,tokens.to('cuda'),yes,no,seed,full=True);out.append(dict(q=q,family=f,key=0,score=p,decision_position=pos,decoded_length=length,seconds=seconds));assert p==v['score'] and pos==v['decision_position']
    prompt='Question: How many rows are in table t?\nCREATE TABLE t(x INTEGER);\nHow many rows are in table t?\nSQL: SELECT COUNT(*) FROM t\nIs the SQL correct?'
    probe=tok(prompt,return_tensors='pt').to('cuda')
    short=score(model,probe,yes,no,61202);official=score(model,probe,yes,no,61202,full=True)
    assert short[:2]==official[:2]
    # Execute the pinned publisher routine itself in isolation from its optional pipeline dependencies.
    import ast, gc, contextlib, io
    from acquire import get
    file=get('https://raw.githubusercontent.com/sisinflab/GradeSQL/9b59d6ca2f5944d22f6d375e097779163c99da21/src/test_time_scaling/test_time_scaling.py','pinned_grade_source.py','c290ce1e723c06b98d87f69c2900e8a67e8c26629963e032db490fcab9305137')
    module=ast.parse(file.read_bytes());func=next(f for f in module.body if isinstance(f,ast.FunctionDef) and f.name=='extract_yes_no_logits')
    ns={'torch':torch,'gc':gc};exec(compile(ast.Module(body=[func],type_ignores=[]),str(file),'exec'),ns)
    torch.manual_seed(61202);torch.cuda.manual_seed_all(61202);t=time.monotonic()
    captured=io.StringIO()
    with contextlib.redirect_stdout(captured): publisher=ns[func.name](prompt,model,tok,max_new_tokens=10)
    torch.cuda.synchronize();publisher_seconds=time.monotonic()-t
    assert '[Error]' not in captured.getvalue() and publisher==official[0]

    write('synthetic-check.json',dict(publisher_score=publisher,publisher_seconds=publisher_seconds,shortened_score=short[0],full_score=official[0],shortened_position=short[1],full_position=official[1],shortened_length=short[2],full_length=official[2],shortened_seconds=short[3],full_seconds=official[3]))
    write('supplement.json',out);print('full supplementary checks',len(out),flush=True)
