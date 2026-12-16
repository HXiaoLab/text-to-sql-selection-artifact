"""One physical stage per interpreter. The controller serializes the sessions."""
import asyncio,os,signal,sys,time
from pathlib import Path
from common import read,manifest,check,bind,job_id,HOME
from server import outfile,sha_file,validate_machine,owned_server,reclaim_interrupted_servers
import matrix,live

def stop(sig,frame):
    raise KeyboardInterrupt

def run(task,out,smoke):
    key=task.split('-')[-1]
    session=job_id()
    launch=out/'sessions'/session
    proto=read(out.parent/'plan.json')
    check(proto['manifest']==manifest() and proto['smoke']==smoke and task in proto['stages'],'plan')
    if task=='grade':
        import entry
        entry.run(out,smoke)
        return
    from models import resolve,PINS
    from transformers import AutoTokenizer
    reclaim_interrupted_servers(out)
    device=validate_machine()
    check(device['vram']>=75_000_000_000,'需要 A100 80GB 整卡')
    device.pop('visible',None)
    model=Path(resolve(key))
    print('正在核验',key,'模型和分词器，可能需要几分钟')
    digests={}
    for name,desc in PINS[key]['files'].items():
        digests[name]=sha_file(model/name)
        check(not desc.get('sha256') or digests[name]==desc['sha256'],'weight checksum '+name)
    tok=AutoTokenizer.from_pretrained(model,local_files_only=True,trust_remote_code=False)
    ids=[tok.encode(c,add_special_tokens=False) for c in ('A','B')]
    check(ids==[[32],[33]] and [tok.decode(i) for i in ids]==['A','B'],'单词元 A/B 编码不一致')
    bind(out/'identity.json',dict(stage=task,model=key,pin=PINS[key]['revision'],
        files=digests,hardware=device,tokens=[32,33],manifest=proto['manifest'],smoke=smoke))
    started=dict(id=session,task=task,manifest=proto['manifest'],start_ns=time.time_ns(),state='started')
    outfile(launch/'stage.json',started)
    try:
        with owned_server(model,True,launch,[32,33]) as client:
            if task.startswith('matrix-'):
                asyncio.run(matrix.run(out,key,client,session,smoke,tok))
            else:
                live.run(out,key[1:],client,session,smoke)
    except BaseException as e:
        outfile(launch/'stage.json',dict(started,state='interrupted',kind=type(e).__name__,end_ns=time.time_ns()))
        raise
    outfile(launch/'stage.json',dict(started,state='complete',end_ns=time.time_ns()))

if __name__=='__main__':
    for s in (signal.SIGTERM,signal.SIGHUP):signal.signal(s,stop)
    try:run(sys.argv[1],Path(sys.argv[2]),sys.argv[3]=='smoke')
    except KeyboardInterrupt:sys.exit(130)
