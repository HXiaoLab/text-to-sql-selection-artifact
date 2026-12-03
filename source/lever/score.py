"""Blind checkpoint replay of LEVER's execution-summing and unaggregated rules."""
import argparse
from collections import defaultdict
import math
import time
import pandas as pd
import torch
from transformers import AutoTokenizer, T5ForConditionalGeneration
from common import HERE, RT, released, subset, verify, lines, write


def main(device):
    model_dir = RT/'lever-model'
    verify(model_dir/'pytorch_model.bin','702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf')
    torch.set_num_threads(3)
    tok = AutoTokenizer.from_pretrained(model_dir, use_fast=True)
    model = T5ForConditionalGeneration.from_pretrained(model_dir).eval().to(device)
    assert [tok.encode(x,add_special_tokens=False) for x in ['no','yes']]==[[150],[4273]]
    selected = subset()
    all_indices = set(range(1032))
    scores = []
    started = time.perf_counter()
    forwards = inputs = 0
    generate_error = 0.
    with torch.inference_mode():
        for i,r in released():
            if i not in all_indices:
                continue
            db, q = r['metadata']['db_id'],r['metadata']['question']
            programs=r['generated_programs']
            prompts=[]; groups=defaultdict(list)
            for j,p in enumerate(programs):
                raw=p['exec_result']
                if isinstance(raw,str):
                    result=raw
                    key=('error',j)
                else:
                    result=pd.DataFrame.from_dict(raw,orient='tight').to_string(index=False)[:5000]
                    key=('ok',tuple(cell for row in raw['data'] for cell in row))
                groups[key].append(j)
                prompt=f"-- question: {q}\n-- SQL:\n{p['lower_code']}\n-- exec result:\n/*\n{result}\n*/"
                prompts.append(prompt.replace('\n','|'))
            tokens=tok(prompts,truncation=True,max_length=512)['input_ids']
            inputs+=sum(map(len,tokens))
            order=sorted(range(len(prompts)),key=lambda j:len(tokens[j]))
            logits=[None]*len(prompts)
            for start in range(0,len(order),12):
                batch=order[start:start+12]
                x=tok.pad({'input_ids':[tokens[j] for j in batch]},padding=True,return_tensors='pt').to(device)
                y=model(**x,decoder_input_ids=torch.zeros((len(batch),1),dtype=torch.long,device=device),use_cache=False)
                v=y.logits[:,0,[150,4273]].float().log_softmax(-1)[:,1]
                if forwards==0:
                    gen=model.generate(**x,max_new_tokens=2,num_beams=1,do_sample=False,return_dict_in_generate=True,output_scores=True)
                    test=gen.scores[0][:,[150,4273]].float().log_softmax(-1)[:,1]
                    generate_error=(v-test).abs().max().item()
                    assert generate_error<.001,generate_error
                forwards+=1
                for idx,val in zip(batch,v.cpu().tolist()):
                    logits[idx]=val
            comb=[logp+p['gen_prob'] for logp,p in zip(logits,programs)]
            best=max(groups.values(),key=lambda g:sum(math.exp(comb[j]) for j in g))
            scores.append(dict(id=i,db=db,subset=i in selected,native=best[0],single=max(range(len(comb)),key=comb.__getitem__),logs=logits))
            if len(scores)%10==0:
                print('native',len(scores),round(time.perf_counter()-started),flush=True)
    assert len(scores)==len(all_indices)
    lines(HERE/'native.jsonl',scores)
    write(HERE/'native-cost.json',dict(device=device,forwards=forwards,positions=sum(len(r['logs']) for r in scores),tokens=inputs,seconds=round(time.perf_counter()-started,3),generate_logp_check=generate_error))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--device',default='mps')
    main(p.parse_args().device)
