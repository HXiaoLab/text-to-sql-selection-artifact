"""Fresh worker entry. Inputs, generation and scoring execute in the same isolated namespace."""
from hashlib import file_digest
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from urllib.request import urlopen
from intake import save


def stage(label, script, *args):
    t=perf_counter()
    with open(label+'.log','a',encoding='utf8') as log:
        subprocess.run([sys.executable,'-u',script,*args],stdout=log,stderr=subprocess.STDOUT,check=True)
    return perf_counter()-t


if __name__=='__main__':
    p=Path.cwd();t=perf_counter();cost={}
    if not (p/'materialized.json').exists():
        cost['materialization_seconds']=stage('intake','intake.py')
    cost['fk_audit_seconds']=stage('db-check','db_check.py')
    model=p/'model';model.mkdir(exist_ok=True)
    files=('config.json','generation_config.json','preprocessor_config.json','processor_config.json','tokenizer_config.json','tokenizer.json','chat_template.jinja','model.safetensors')
    for f in files:
        if (model/f).exists():continue
        url='https://huggingface.co/AlioLeuchtmann/flash-sqlite/resolve/1d4e636366ad30d0fe5bc68027ccbf6e59b51aba/'+f
        from urllib.error import HTTPError
        try:conn=urlopen(url,timeout=90)
        except HTTPError as e:
            if e.code==404 and f in ('preprocessor_config.json','processor_config.json'):continue
            raise
        from shutil import copyfileobj
        with conn as src,(model/(f+'.part')).open('wb') as dst:copyfileobj(src,dst,4<<20)
        (model/(f+'.part')).replace(model/f)
    t0=perf_counter()
    with (model/'model.safetensors').open('rb') as f:assert file_digest(f,'sha256').hexdigest()=='e3dc91463914589c961195f0d599b64ad5a448505d357ab4cac3b9e29acdf0e2'
    cost['model_verification_seconds']=perf_counter()-t0
    if not (p/'generation-seal.json').exists():cost['generation_stage_seconds']=stage('generation','generate.py','.')
    assert len(json.loads((p/'generation-seal.json').read_bytes()))==48
    cost['capture_stage_seconds']=stage('capture','capture.py','.')
    cost['independent_capture_seconds']=stage('independent-capture','native_check.py')
    cost['wall_seconds']=perf_counter()-t;save('run-cost.json',cost)
