#!/usr/bin/env python3
"""Supplement to the old A100 study, never writes to the original runner."""
import os,sys,asyncio,json,time,signal,uuid,fcntl,random,contextlib,shutil,subprocess,tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from design import BASE,SIZES,MODES,REF,N,bind,hashes,tasks,static_check,expand
from panel import load_panel,smoke_panel
from server import outfile,validate_machine,owned_server,reclaim_interrupted_servers,model_identity
from measure import attempt,measurement,completed,live_cell,champions
from report import archive,audit,status

class Sim:
    """CPU fixture driven by the old matrix. Never writes to the measured tree."""
    cache=True
    def __init__(self,ps,m):
        self.calls=0;self.rows={};self.break_at=None
        qs,mat,_=expand(ps,m,'dual')
        for q in qs:
            for p in q.pairs:
                label='A' if mat[p['id']]['winner']==p['a'] else 'B'
                assert self.rows.setdefault(p['prompt'],label)==label
    async def metrics(self,p):p.write_text('offline fixture')
    async def ask(self,prompts,salt):
        self.calls+=len(prompts)
        if self.break_at==self.calls:raise OSError('intentional fixture failure')
        ts=time.perf_counter_ns()
        await asyncio.sleep(0)
        return dict(client_observed_ns=time.perf_counter_ns(),issue_ns=ts,labels=[self.rows[p] for p in prompts],
                    usage=dict(prompt_tokens=len(prompts)*10,completion_tokens=len(prompts)))

async def execute(out,m,panel,client,session,reps,small=False,sim=False):
    loop=asyncio.get_running_loop()
    loop.set_default_executor(ThreadPoolExecutor(max_workers=64))
    cells=out/m/'cells'
    cells.mkdir(exist_ok=True,parents=True)
    sets={mode:expand(panel,m,mode) for mode in MODES}
    pairs=[p for q in panel for p in q.pairs]
    with attempt(session/'warmup') as a:
        for f in (min,max):await measurement(client,[f(pairs,key=lambda p:len(p['prompt'].encode()))],False,a)
        a.commit(dict(purpose='warmup',calls=2))
    cal={}
    for mode in MODES:
        print('Calibrating load ·',m+'B',mode,'· 8 active requests',flush=True)
        cal[mode]=await live_cell(client,*sets[mode],cells,mode+'-calibration','full',2,0,None,8)
    rates={'single':REF[m]['offered'],'dual':.9*cal['dual']['question_rate_drained']}
    if sim:rates={k:1e8 for k in MODES}
    bind(out/m/'rates.json',rates)
    print('Measurement rounds use the original rate for one prompt order and a separately calibrated rate for both. Compare times within each protocol.',rates,flush=True)
    todo=list(tasks(m,reps))
    for i,t in enumerate(todo):
        if completed(cells/t['name']) is not None:continue
        print(f"\n{m}B [{'█'*(20*i//len(todo))}{'·'*(20-20*i//len(todo))}] {i+1}/{len(todo)} · round {t['round']}/{reps} · {t['name']}",flush=True)
        mode=t['mode']
        s=await live_cell(client,*sets[mode],cells,t['name'],t['arm'],2,t['round']+1,rates[mode],8)
        print(f"Complete · mean {s['latency_ms_mean']:.2f} ms · P95 {s['latency_ms_p95']:.2f} ms · {s['model_judgments']} calls · reference disagreements {s['contract_mismatches']}",flush=True)
        if not sim:status(out,('7',) if small else SIZES,reps)

def cpu():
    import io,zipfile
    static_check()
    qs=smoke_panel(load_panel())
    with tempfile.TemporaryDirectory() as td,contextlib.redirect_stdout(io.StringIO()):
        out=Path(td);client=Sim(qs,'7')
        client.break_at=5
        try:asyncio.run(execute(out,'7',qs,client,out/'fail',2,True,True))
        except RuntimeError as e:assert 'intentional fixture' in str(e)
        else:raise AssertionError('expected interruption')
        client.break_at=None
        asyncio.run(execute(out,'7',qs,client,out/'resume',2,True,True))
        before=client.calls
        asyncio.run(execute(out,'7',qs,client,out/'reuse',2,True,True))
        assert client.calls==before+2 # fresh session warm-up only
        assert audit(out,('7',),2,True)['complete']
        archive(out)
        with zipfile.ZipFile(out/'return.zip') as z:
            assert all(b'delivered_sql' not in z.read(k) for k in z.namelist())
            z.extractall(out/'test-return')
        assert audit(out/'test-return',('7',),2,True)['complete']
        one=next((out/'7'/'cells'/'dual-r01-full').glob('attempt-*/result.json'))
        one.write_text('{}')
        try:completed(one.parent.parent)
        except ValueError:pass
        else:raise AssertionError('tampered block accepted')
    print('CPU checks passed for prompt orders, simulated interruption and recovery, paired statistics, archive redaction, extraction and integrity.')

def gpu_run(out,m,qs,reps,small):
    target=out/m
    if all(completed(target/'cells'/x['name']) is not None for x in tasks(m,reps)):
        print('Skipping verified model',m+'B');return
    from models import resolve,PINS
    from transformers import AutoTokenizer
    dev=validate_machine()
    if dev['vram']<75_000_000_000:raise RuntimeError('A full A100 80 GB GPU is required.')
    dev.pop('visible',None)
    print('Checking cached weights for',m+'B',flush=True)
    model=Path(resolve('q'+m))
    tok=AutoTokenizer.from_pretrained(model,trust_remote_code=False,local_files_only=True)
    tokens=[tok.encode(x,add_special_tokens=False) for x in ('A','B')]
    assert [tok.decode(x) for x in tokens]==['A','B'] and all(len(x)==1 for x in tokens)
    ids=[x[0] for x in tokens]
    assert len(set(ids))==2
    longest=max(len(tok.encode(p[k],add_special_tokens=False)) for q in qs for p in q.pairs for k in ['prompt','reverse'])
    assert longest+1<=8192
    # Hash the exact weight shards and the tokenizer even for cached snapshots.
    pins=PINS['q'+m]
    from server import sha_file
    hashes_used={key:sha_file(model/key) for key in pins['files']}
    for key,info in pins['files'].items():
        if info.get('sha256'):assert hashes_used[key]==info['sha256']
    ident=dict(model=m,revision=pins['revision'],hardware=dev,weight_files=hashes_used,tokens=ids,max_input_tokens=longest,
               protocol=hashes(),prefix_cache=True,precision='bfloat16',tensor_parallel=1)
    bind(target/'identity.json',ident)
    session=out/'sessions'/(m+'-'+uuid.uuid4().hex)
    with owned_server(model,True,session,ids) as client:
        asyncio.run(execute(out,m,qs,client,session,reps,small))

def main():
    cmd=sys.argv[1] if len(sys.argv)>1 else 'run'
    if sys.flags.optimize:raise RuntimeError('Unset PYTHONOPTIMIZE.')
    version=hashes()
    if cmd=='check':cpu();return
    if cmd=='prepare':
        from models import resolve
        for m in SIZES:print('Preparing weights for',m+'B',flush=True);resolve('q'+m)
        print('Weights verified. On the allocated A100 node, run python3 collect.py run');return
    if cmd not in ['smoke','run','pack','verify','status']:raise SystemExit('Available commands include check, prepare, smoke, run, pack, verify and status.')
    small=cmd=='smoke'
    out=Path(os.environ.get('RERUN_OUT',str(BASE/'results'))).resolve()
    if small:out=out.with_name(out.name+'-smoke')
    reps=1 if small else N
    models=('7',) if small else SIZES
    qs=load_panel()
    if small:qs=smoke_panel(qs)
    if cmd=='status':
        if not (out/'plan.json').exists():print('Measurement has not started.');return
        print(f'Completed {sum(1 for x in out.glob("*/cells/*-r*/complete.json"))}/240 blocks. See {out/"progress.html"}');return
    if cmd in ('pack','verify') and not (out/'plan.json').exists():raise RuntimeError('Run plan missing. Check RERUN_OUT.')
    out.mkdir(exist_ok=True,parents=True)
    with (out/'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        plan=dict(protocol='dec11-v1',sha256=version,small=small,reps=reps,n=len(qs),model_sizes=list(models),width=2,active=8,
                  prompt_seed=20261204,appointments=[x for m in models for x in tasks(m,reps)])
        bind(out/'plan.json',plan)
        if cmd in ('pack','verify'):
            a=audit(out,models,reps,small)
            if cmd=='pack':archive(out)
            if not a['complete']:print('Partial results only. The experiment is incomplete.');sys.exit(3)
            return
        def interrupt(signum,frame):raise KeyboardInterrupt()
        for sig in [signal.SIGTERM,signal.SIGHUP]:signal.signal(sig,interrupt)
        reclaim_interrupted_servers(out)
        if shutil.disk_usage(out).free<2_000_000_000:raise RuntimeError('Less than 2 GB available for results. Check the output directory and quota.')
        status(out,models,reps);static_check()
        failed=[]
        for m in models:
            try:
                gpu_run(out,m,qs,reps,small)
            except Exception as err:
                import traceback
                traceback.print_exc()
                print(f'{m}B incomplete. Progress saved. Continuing with other models. Check caches, quota and local logs.',flush=True)
                failed.append(m)
        a=audit(out,models,reps,small);archive(out)
        if failed or not a['complete']:sys.exit(3)
        print('GPU smoke test passed. Full measurement has not started.' if small else 'All 240 Copeland blocks verified.')

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('\nPaused. Completed blocks are saved. Repeat the command to resume.');sys.exit(130)
