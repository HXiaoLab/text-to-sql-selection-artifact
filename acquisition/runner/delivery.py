"""Private, allow-listed return, independent of server logs and input files."""
from pathlib import Path
import json,zipfile,time,threading,contextlib
from common import check,read,sha_file
from server import outfile

STAGES={
    'matrix-q7':('Qwen 7B · 两组候选全量判别',2034,'题'),
    'matrix-phi':('Phi-4 · 跨家族判别',2034,'题'),
    'matrix-q14':('Qwen 14B · 两组候选全量判别',2034,'题'),
    'matrix-q32':('Qwen 32B · 两组候选全量判别',2034,'题'),
    'repeat':('14B · 原条件重启两次',160,'块'),
    'live-q7':('7B · 九种策略双向计时',81,'块'),
    'live-q32':('32B · 九种策略双向计时',81,'块'),
    'live-q14':('14B · 三档负载九策略',486,'块'),
    'grade':('GradeSQL · 入口检查与连续检查',16,'块'),
}
def plan(version,smoke):
    return dict(id='extra-20261212-v1',manifest=version,smoke=smoke,
                stages={k:(n if not smoke else 4 if k.startswith('matrix') or k=='grade' else
                           18 if k=='live-q14' else 9) for k,(_,n,_) in STAGES.items() if not (smoke and k=='repeat')})

def done(out,task):
    path=out/task
    if task.startswith('matrix'):
        return sum(1 for name in ('dpc','ops') for f in (path/name).glob('q*.json'))
    if task=='repeat':return sum(1 for f in path.glob('session-*/14/cells/*/complete.json'))
    if task=='grade':return sum(1 for f in (path/'blocks').glob('*.json'))
    return sum(1 for f in (path/'cells').glob('*.done.json'))

def dashboard(out,config,current='',report=None,echo=False,save=True):
    items=[]
    title='A100 · SQL 选择补充实验'
    if config['smoke']:title+=' · 仅小样本'
    states=report['stages'] if report else {}
    for k,total in config['stages'].items():
        count=done(out,k)
        label,_,unit=STAGES[k]
        state=states.get(k,{}).get('status')
        if state=='passed':count=total
        text={'passed':'已复核','failed':'需检查','missing':'待续跑'}.get(state)
        text=text or ('运行中' if k==current else ('待核验' if count==total else '已存盘' if count else '待运行'))
        if echo:print(f'  {k:13} {count:4}/{total:<4} {unit}  {text} · {label}')
        items.append(f'<div><span>{text}</span><b>{label}</b><p><progress max="{total}" value="{count}"></progress> {count} / {total} {unit}</p></div>')
    if not save:return
    info=('全部复核通过' if report and report['complete'] else '保留本目录，执行原命令可以继续')
    page=('<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="refresh" content="45"><title>'+title+'</title><style>body{font:16px/1.45 system-ui;background:#f4f6fa;color:#17263e;max-width:47rem;margin:2rem auto;padding:0 1rem}'
        'h1{font-size:1.55rem}div{background:white;padding:14px 20px;margin:9px 0;border:1px solid #dce4ed;border-radius:9px}'
        'progress{accent-color:#087765;width:64%;margin-right:1rem}p{margin:6px 0;font-variant-numeric:tabular-nums}span{color:#066f67;float:right}</style>'
        '<h1>'+title+'</h1><p>'+info+' · 更新于 '+time.strftime('%H:%M:%S UTC',time.gmtime())+'</p>'+
        ''.join(items)+'<p>不同模块的题目和区块耗时不同。请以终端预计剩余时间为准。</p></html>')
    temporary=out/'progress.html.tmp'
    temporary.write_text(page,encoding='utf8')
    temporary.replace(out/'progress.html')

@contextlib.contextmanager
def monitor(out,config,task):
    finished=threading.Event()
    def update():
        while not finished.wait(45):
            try:dashboard(out,config,task)
            except OSError:pass
    dashboard(out,config,task)
    t=threading.Thread(target=update,daemon=True)
    t.start()
    try:yield
    finally:
        finished.set()
        t.join()

def safe_files(out,config):
    for name in ('plan.json','progress.html','return-status.json'):
        yield out/name
    for key in config['stages']:
        p=out/key
        if key=='repeat':
            # The original repeat script has its own tested allow-list.
            if (p/'return.zip').is_file():yield p/'return.zip'
            continue
        patterns=['identity.json','sessions/*/gpu-samples.csv','sessions/*/stage.json']
        if key.startswith('matrix'):
            patterns+=['ops/q[0-9][0-9][0-9][0-9][0-9].json','dpc/q[0-9][0-9][0-9][0-9][0-9].json',
                       'ops-summary.csv','ops-questions.csv','dpc-summary.csv','dpc-questions.csv']
        elif key=='grade':
            patterns+=['blocks/*.json','attempts/*.json','questions.csv','cells.csv','paired.csv']
        else:
            patterns+=['plan.json','cells/*.json.gz','cells/*.done.json','warmup/*.json','attempts/*.json',
                       'cells.csv','questions.csv','rounds.csv','pooled.csv','paired.csv','audit.json','server-counters.csv']
        for pattern in patterns:
            yield from sorted(p.glob(pattern))

def archive(out,config,report):
    outfile(out/'return-status.json',report)
    dashboard(out,config,report=report)
    dest=out/('return.zip' if report['complete'] and not config['smoke'] else
              'smoke-only.zip' if config['smoke'] else 'partial.zip')
    tmp=out/'building.zip.tmp'
    hashes={}
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
        for path in safe_files(out,config):
            check(path.is_file() and not path.is_symlink() and path.resolve()==out.resolve()/path.relative_to(out),'unexpected linked file')
            name=path.relative_to(out).as_posix()
            hashes[name]=sha_file(path)
            z.write(path,name)
        z.writestr('return-sha256.json',json.dumps(hashes,sort_keys=True))
    with zipfile.ZipFile(tmp) as z:
        check(z.testzip() is None,'return CRC mismatch')
        check(len(z.namelist())==len(hashes)+1,'return duplicate entry')
    tmp.replace(dest)
    dest.with_suffix('.zip.sha256').write_text(sha_file(dest)+'  '+dest.name+'\n')
    return dest

def validate_return(out):
    target=out/'return-sha256.json'
    if not target.exists():return
    for rel,expected in read(target).items():
        p=out/rel
        check(p.resolve().is_relative_to(out.resolve()) and sha_file(p)==expected,'return hash mismatch '+rel)

def safe_unpack(source,target):
    # Extract only a return archive into a new local directory.
    target=target.resolve()
    target.mkdir(parents=True,exist_ok=False)
    with zipfile.ZipFile(source) as z:
        keys=z.namelist()
        check(len(keys)==len(set(keys)) and sum(a.file_size for a in z.infolist())<8*1024**3,'return size')
        for name in keys:
            check(not Path(name).is_absolute() and '\\' not in name and '..' not in Path(name).parts,'bad path')
        z.extractall(target)
    check((target/'return-sha256.json').is_file(),'missing return hashes')
    validate_return(target)
