"""Reuse the original locked Linux environments. Only all and prepare can fetch missing packages."""
import sys,os,subprocess,platform,json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent
WORK=Path(os.environ.get('A100_WORK',ROOT/'.runtime')).expanduser().resolve()
local=WORK
HANDOFF=Path(os.environ.get('SUPP_HOME',ROOT.parent)).resolve()
def validate(py,fam):
    if not Path(py).is_file():return False
    expected={'transformers':'4.57.6','huggingface-hub':'0.36.0'}
    if fam=='point':expected.update({'torch':'2.8.0','peft':'0.17.1','accelerate':'1.12.0'})
    else:expected.update({'torch':'2.9.0','vllm':'0.11.1'})
    program="import sys, importlib.metadata as m; assert sys.version_info[:2] in [(3,11),(3,12)];assert all(m.version(k).split('+')[0]==v for k,v in "+repr(expected)+".items())"
    return subprocess.run([str(py),'-c',program],stderr=subprocess.DEVNULL).returncode==0
def lookup(fam,prepare):
    alt=os.environ.get('A100_'+fam.upper()+'_PYTHON')
    candidates=[]
    if alt:
        py=Path(alt).expanduser().absolute()
        if not validate(py,fam):raise ValueError(f'{fam} 环境指定有误，需与旧包完全相同。')
        return py
    old=Path(os.getenv('A100_OLD_RUNNER',HANDOFF/'a100-runner')).expanduser().resolve()
    for place in [WORK,old/'.runtime',HANDOFF/'.runtime',HANDOFF/'a100-rerun'/'.runtime', HANDOFF/'.a100-14b-runtime',ROOT/'.runtime']:
        candidates.extend(sorted(place.glob('env-'+fam+'-3*/bin/python')))
    candidates.append(Path(sys.executable))
    for py in candidates:
        if validate(py,fam):return py
    if not prepare:raise RuntimeError('找不到 '+fam+' 环境。将此目录与原 a100-runner 并排放置，或设置 A100_'+fam.upper()+'_PYTHON。空白机器才需要 bash run.sh prepare。')
    lock=ROOT/'locks'/f'{fam}-{sys.version_info.minor}.txt'
    if platform.system()!='Linux' or not lock.exists():raise RuntimeError('首次安装需要 Linux + Python 3.11 或 3.12。')
    local.mkdir(parents=True,exist_ok=True)
    vdir=local/f"env-{fam}-3{sys.version_info.minor}-{hashlib.sha256(lock.read_bytes()).hexdigest()[:10]}"
    py=vdir/'bin/python'
    if not py.is_file():subprocess.check_call([sys.executable,'-m','venv',str(vdir)])
    subprocess.check_call([str(py),'-m','pip','install','--disable-pip-version-check','--no-cache-dir','--retries','3','-r',str(lock)])
    if not validate(py,fam):raise RuntimeError('虚拟环境版本不符')
    return py

def call(py,argv):
    import signal
    p=subprocess.Popen([str(py),'-u',*map(str,argv)],cwd=ROOT)
    def terminate(sig,frame):
        if p.poll() is None:p.send_signal(sig)
        raise KeyboardInterrupt()
    old={s:signal.signal(s,terminate) for s in (signal.SIGHUP,signal.SIGTERM)}
    try:
        result=p.wait()
        if result in (130,-2,-15,-1):raise KeyboardInterrupt()
        return result
    except KeyboardInterrupt:
        if p.poll() is None:
            try:p.wait(timeout=75)
            except subprocess.TimeoutExpired:p.terminate()
        raise
    finally:
        for sig,handler in old.items():signal.signal(sig,handler)
