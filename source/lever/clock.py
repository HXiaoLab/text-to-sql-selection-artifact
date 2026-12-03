"""Run new synchronized, unpadded stable T5 singleton services under a shared queue reservation."""
import argparse
from collections import Counter
from hashlib import file_digest
from importlib.metadata import version
import json
from pathlib import Path
import platform
from time import perf_counter_ns
import torch
from transformers import AutoTokenizer,T5ForConditionalGeneration
from execute import digest,packed
HERE=Path(__file__).resolve().parent
def lines(path):return [json.loads(s) for s in path.read_text().splitlines()]
import sys
sys.path.insert(0,str(HERE.parents[1]))
from policies.individual import f32,shared

def elapsed(t):return (perf_counter_ns()-t)*1e-6
def run(work,output):
    root=work/'lever-model';state=root/'pytorch_model.bin'
    with state.open('rb') as f:assert file_digest(f,'sha256').hexdigest()=='702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf'
    torch.set_num_threads(3)
    assert torch.backends.mps.is_available()
    device='mps'
    rows={r['id']:r for r in lines(work/'lever-clock-input.jsonl')}
    manifest=json.loads((HERE/'lever-clock-manifest.json').read_text())
    for sel in manifest:
        row=rows[sel['id']]
        assert digest(packed({k:v for k,v in row.items() if k not in ('archive_winner','prep_ms')}))==sel['inputs']
    t0=perf_counter_ns()
    tok=AutoTokenizer.from_pretrained(str(root),use_fast=True)
    model=T5ForConditionalGeneration.from_pretrained(str(root)).eval().to(device)
    torch.mps.synchronize();startup=elapsed(t0)
    no,yes=[tok.encode(v,add_special_tokens=False)[0] for v in ['no','yes']];assert (no,yes)==(150,4273)
    def one(tokens):
        v=torch.tensor([tokens],dtype=torch.long,device=device);mask=torch.ones_like(v)
        pred=model(input_ids=v,attention_mask=mask,decoder_input_ids=torch.zeros((1,1),dtype=torch.long,device=device),use_cache=False)
        posterior=pred.logits[:,0,[no,yes]].float().log_softmax(-1)[0,1]
        torch.mps.synchronize()
        return float(posterior.item())
    output.mkdir(exist_ok=True)
    with torch.inference_mode():
        warm=tok('Should this SQL answer be accepted?',return_tensors='pt').to(device)
        z=one(warm.input_ids[0].cpu().tolist())
        native=model.generate(**warm,max_new_tokens=2,num_beams=1,do_sample=False,return_dict_in_generate=True,output_scores=True)
        check=float(native.scores[0][:,[no,yes]].float().log_softmax(-1)[0,1].item())
        assert abs(z-check)<.001
        env={'pytorch':torch.__version__,'transformers':version('transformers'),'device':device,'python':platform.python_version(),
             'checkpoint_sha256':'702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf','startup_ms':startup,'warmup_generate_log_delta':abs(z-check)}
        (output/'lever-clock-env.json').write_text(json.dumps(env,indent=2)+'\n')
        with (output/'lever-clock.jsonl').open('w') as out:
            for pos,sel in enumerate(manifest):
                q=rows[sel['id']];ids=q['tokens'];raw=q['sql'];results=q['output']
                original=[f32(p) for p in q['prior']];keys=[tuple(v) for v in ids];logp={}
                torch.mps.synchronize();start=perf_counter_ns()
                for k in keys:
                    if k not in logp:logp[k]=one(k)
                scores=torch.tensor([logp[k] for k in keys],dtype=torch.float)+torch.tensor(original,dtype=torch.float)
                native_index=int(torch.argmax(scores).item())
                target_text=raw[native_index];torch.mps.synchronize();ms=elapsed(start)
                ref={'type':'exhaustive','db':q['db'],'id':q['id'],'selected':native_index,'old':q['archive_winner'],'slots':len(ids),'distinct':len(logp),'ms':ms,
                     'tokenize_prepare_ms':q['prep_ms'],'logp_by_slot':[logp[k] for k in keys],'target_sha':digest(target_text)}
                print(packed(ref),file=out,flush=True)
                seq=['G','R','R','G'] if pos%2==0 else ['R','G','G','R']
                for rep,goal in enumerate(seq):
                    torch.mps.synchronize();started=perf_counter_ns()
                    priors=[f32(p) for p in q['prior']];current_keys=[tuple(v) for v in ids]
                    values=[];elapsed_by_input=[]
                    def purchase(i):
                        z=perf_counter_ns()
                        p=one(ids[i]);values.append(p)
                        elapsed_by_input.append(elapsed(z))
                        return p
                    slot,trace=shared(raw,results,priors,current_keys,purchase,goal)
                    delivered=raw[slot];torch.mps.synchronize();duration=elapsed(started)
                    assert all(p==logp[keys[j]] for p,j in zip(values,trace))
                    ok=(delivered==target_text) if goal=='R' else (results[slot]==results[native_index] or delivered==target_text)
                    assert ok
                    obs={'type':'timed','db':q['db'],'id':q['id'],'order':rep,'goal':goal,'selected':slot,'sha':digest(delivered),'target':native_index,
                         'ms':duration,'scored_slots':trace,'logp':values,'forward_ms':elapsed_by_input,'V':len(trace),'X':0,'same_sql':delivered==target_text}
                    print(packed(obs),file=out,flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('work',type=Path);p.add_argument('output',type=Path);a=p.parse_args();run(a.work,a.output)
