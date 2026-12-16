"""Single-node A100 supplement. Use run.sh to select the pinned environments."""
import argparse,csv,fcntl,os,platform,shutil,subprocess,sys,tempfile,traceback
from pathlib import Path
from common import HOME,bind,read,manifest,check,sha_file,stamp
from delivery import STAGES,plan,archive,dashboard,monitor,done,safe_unpack,validate_return
import boot

def estimate():
    import live
    print('计划 · 四个判别器，两组候选，213,648 次有向判别。未含预热、重试和独立计时。')
    for model in ['7','32','14']:
        tasks=live.tasks(model)
        print(f'Qwen {model}B · {len(tasks)} 块，第一题至最后一题的到达间隔累计 {sum(131/t["qps"] for t in tasks)/60:.1f} 分钟')
    print('另有 14B 连续复测 160 块、GradeSQL 16 块。按旧机器速度预计合计约 17–21 小时，推荐留 24 小时以上，下载另计。')

def check_local():
    import expanded,matrix,live,test_replay,entry
    expanded.validate()
    matrix.selfcheck()
    test_replay.selfcheck()
    print('在线自检',live.selfcheck())
    entry.selfcheck()
    subprocess.run([sys.executable,'-B',str(HOME/'repeat/runner.py'),'check'],check=True)
    estimate()
    print('CPU 自检通过。尚未启动 CUDA、模型或正式计时。')

def env_for(task):
    return ('point',['grade','adapter']) if task=='grade' else ('vllm',['q14' if task=='repeat' else task.split('-')[-1]])

def prepare(which,online,ready):
    family,keys=env_for(which)
    py=boot.lookup(family,online)
    for key in keys:
        if key in ready:continue
        if online:
            print('检查缓存，仅缺少已锁定资产时下载 ·',key)
            # Prefer offline cache, also on the first "all". Do not rely on mirror repo HEAD.
            cmd=[str(py),'-B',str(HOME/'models.py'),key]
            result=subprocess.run(cmd,env={**os.environ,'HF_HUB_OFFLINE':'1'},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            if result.returncode:
                if boot.call(py,['models.py',key]):raise RuntimeError('下载或校验失败 '+key)
        ready.add(key)
    return py

def launch(out,task,config,py):
    script=[str(HOME/'node.py'),task,str(out/task),'smoke' if config['smoke'] else 'run']
    if task=='repeat':
        script=[str(HOME/'repeat/runner.py'),'run']
        os.environ['RERUN14_OUT']=str(out/'repeat')
    with monitor(out,config,task):
        old={k:os.environ.get(k) for k in ('HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE')}
        os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
        try:rc=boot.call(py,script)
        finally:
            for k,v in old.items():
                if v is None:os.environ.pop(k,None)
                else:os.environ[k]=v
        check(rc==0,'阶段异常退出 '+task)
    if task=='repeat':print('以上是 14B 子模块。请继续等待总回传包。')
    check(done(out,task)==config['stages'][task],task+' 计数不完整')

def repeat_check(out):
    # Re-audit even on the recipient computer, without the original machine logs.
    with tempfile.TemporaryDirectory(prefix='audit14-') as tmp:
        target=Path(tmp)/'repeat'
        safe_unpack(out/'return.zip',target)
        env={**os.environ,'RERUN14_OUT':str(target)}
        subprocess.run([sys.executable,'-B',str(HOME/'repeat/runner.py'),'verify'],check=True,env=env)
        a=read(target/'audit.json')
        check(a['complete'] and not a['fixture'] and a['checked']==160 and a['requests']==21120,'repeat incomplete')
        return a

def physical(stage,task,config):
    meta=read(stage/'identity.json')
    key=task.split('-')[-1]
    pin=read(HOME/'models.json')[key]
    check(meta['smoke']==config['smoke'] and meta['stage']==task and meta['model']==key and
          meta['manifest']==config['manifest'] and meta['pin']==pin['revision'] and
          meta['tokens']==[32,33] and set(meta['files'])==set(pin['files']),'identity mismatch')
    for name,desc in pin['files'].items():
        if desc.get('sha256'):check(desc['sha256']==meta['files'][name],'weight mismatch')
    device=meta['hardware']
    check('A100' in device['name'] and 'MIG' not in device['name'] and device['vram']>=75_000_000_000
          and device['software']['vllm']=='0.11.1','unverified machine')
    starts={}
    for path in stage.glob('sessions/*/stage.json'):
        z=read(path)
        check(z['id']==path.parent.name and z['task']==task and z['state'] in ('interrupted','started','complete')
              and z['manifest']==config['manifest'],'session mismatch')
        starts[z['id']]=z
    check(bool(starts),'missing session')
    return key,set(starts)

def verify_stage(out,task,config,analyze):
    p=out/task
    if task=='repeat':
        return repeat_check(p)
    if task=='grade':
        import entry
        return entry.verify(p,config['smoke'])
    key,sessions=physical(p,task,config)
    if task.startswith('matrix'):
        import matrix
        return matrix.verify(p,key,config['smoke'],analyze,sessions)
    import live
    result=live.verify(p,key[1:],config['smoke'])
    with (p/'cells.csv').open() as f:
        check(all(row['session'] in sessions for row in csv.DictReader(f)),'service session mismatch')
    return result

def evaluate(out,config,failed,analyze=False):
    stages={}
    for task,n in config['stages'].items():
        # In returned archives the 14B replication is deliberately nested.
        count=done(out,task)
        returned=task=='repeat' and (out/'return-sha256.json').exists() and (out/task/'return.zip').exists()
        if task in failed:
            states=dict(status='failed',items=count)
        elif count!=n and not returned:
            states=dict(status='missing',items=count)
        else:
            print('复核原始记录 ·',task,flush=True)
            try:
                states=dict(status='passed',items=n,summary=verify_stage(out,task,config,analyze))
            except Exception as e:
                traceback.print_exc()
                states=dict(status='failed',kind=type(e).__name__,items=count)
        stages[task]=states
    return dict(smoke=config['smoke'],manifest=config['manifest'],complete=all(s['status']=='passed' for s in stages.values()),stages=stages)

def work(out,config,selected,online):
    failed=set()
    ready=set()
    for i,task in enumerate(selected,1):
        print(f'\n[{i}/{len(selected)}] {task} · {STAGES[task][0]}',flush=True)
        p=out/task
        try:
            if done(out,task)==config['stages'][task]:
                if task=='repeat':
                    subprocess.run([sys.executable,'repeat/runner.py','pack'],check=True,cwd=HOME,
                                   env={**os.environ,'RERUN14_OUT':str(p)})
                print('数量已齐，跳过 GPU，结束时从原始账本复核')
                continue
            py=prepare(task,online,ready)
            launch(out,task,config,py)
        except Exception:
            traceback.print_exc()
            print('该阶段未完成，保留断点并继续独立模块 ·',task,flush=True)
            failed.add(task)
    return failed

def main():
    parser=argparse.ArgumentParser(description='A100 补充包 · 同一命令可续跑')
    parser.add_argument('mode',choices=['all','run','prepare','check','plan','smoke','status','pack','verify','analyze'],
                        nargs='?',default='all')
    parser.add_argument('--only',choices=STAGES,action='append',help='单独运行，可多次指定')
    args=parser.parse_args()
    check(sys.version_info[:2] in [(3,11),(3,12)] and not sys.flags.optimize,'需要 3.11/3.12，关闭 -O')
    version=manifest()
    mode=args.mode
    if args.only and mode not in ('all','run','smoke','prepare'):parser.error('--only 仅用于准备和运行')
    if mode=='check':return check_local()
    if mode=='plan':return estimate()
    gpu=mode in ('run','smoke','all')
    if gpu or mode=='prepare':
        check(platform.system()=='Linux','实测及依赖安装需要 Linux。可先 bash run.sh check。')
        temp=Path(os.environ.get('RERUN_TMPDIR',boot.WORK/'tmp')).expanduser().resolve()
        temp.mkdir(parents=True,exist_ok=True)
        os.environ['TMPDIR']=str(temp)
        print('磁盘可用空间（不含用户配额）· 临时目录',round(shutil.disk_usage(temp).free/1e9,1),'GB')
    selected=list(dict.fromkeys(args.only or STAGES))
    if mode=='smoke' and args.only and 'repeat' in selected:
        parser.error('smoke 不运行重复计时，可使用 --only live-q14')
    if mode=='prepare':
        cache=set()
        for k in selected:prepare(k,True,cache)
        print('锁定环境及模型就绪。正式测量可离线执行 bash run.sh run。')
        return
    out=Path(os.getenv('SUPP_OUT',HOME/'results')).expanduser().resolve()
    if mode=='smoke':out=out.with_name(out.name+'-smoke')
    if mode=='status':
        if not (out/'plan.json').exists():print('尚未启动');return
        config=read(out/'plan.json')
        report=read(out/'return-status.json') if (out/'return-status.json').exists() else None
        if report and not (out/'return-sha256.json').exists() and any(done(out,k)!=v['items'] for k,v in report['stages'].items()):
            report=None
        dashboard(out,config,report=report,echo=True,save=False)
        return
    if gpu:
        visible=os.getenv('CUDA_VISIBLE_DEVICES','0').split(',')[0].strip()
        check(visible not in ('','-1'),'请先申请一张可见的 A100')
        os.environ['CUDA_VISIBLE_DEVICES']=visible
        out.mkdir(parents=True,exist_ok=True)
        check(shutil.disk_usage(out).free>2_000_000_000,'输出盘至少留 2 GB，建议 8 GB')
    else:check((out/'plan.json').is_file(),'找不到输出目录，请检查 SUPP_OUT')
    config=plan(version,mode=='smoke' or (not gpu and read(out/'plan.json')['smoke']))
    with (out/'.controller.lock').open('a') as fp:
        fcntl.flock(fp,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not (out/'plan.json').exists():
            check(not any(p.name not in ('.controller.lock','.DS_Store') for p in out.iterdir()),'目录已有其他文件')
        bind(out/'plan.json',config)
        if (out/'return-sha256.json').exists():
            check(mode in ('analyze','verify'),'回传目录只支持 verify 或 analyze')
            validate_return(out)
        if mode=='smoke':selected=[k for k in selected if k!='repeat']
        failures=set()
        if gpu:
            print('每次只用一张分配到的整卡。输出',out)
            try:failures=work(out,config,selected,mode=='all')
            except KeyboardInterrupt:
                dashboard(out,config)
                raise
        if mode=='pack' and (out/'repeat/plan.json').is_file():
            rc=subprocess.run([sys.executable,'repeat/runner.py','pack'],cwd=HOME,
                              env={**os.environ,'RERUN14_OUT':str(out/'repeat')}).returncode
            if rc not in (0,3):failures.add('repeat')
        if (out/'return-sha256.json').exists():
            # The archive's CSV files are immutable evidence. Recomputed estimates
            # can differ slightly across Python versions. Rebuild a separate copy.
            with tempfile.TemporaryDirectory(prefix='reader-') as tmp:
                workdir=Path(tmp).resolve()
                for rel in read(out/'return-sha256.json'):
                    dest=workdir/rel
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(out/rel,dest)
                shutil.copyfile(out/'return-sha256.json',workdir/'return-sha256.json')
                report=evaluate(workdir,config,failures,analyze=mode=='analyze')
                if mode=='analyze':
                    dest=out/'analysis'
                    for key,state in report['stages'].items():
                        if state['status']!='passed':continue
                        for file in (workdir/key).glob('*.csv'):
                            (dest/key).mkdir(parents=True,exist_ok=True)
                            shutil.copyfile(file,dest/key/file.name)
                    print('独立分析目录',dest)
        else:
            report=evaluate(out,config,failures,analyze=mode=='analyze')
        if mode not in ('verify','analyze'):
            dest=archive(out,config,report)
            print('已核验并打包',dest)
        dashboard(out,config,report=report,echo=True,save=False)
        if not report['complete']:
            if args.only and gpu and all(report['stages'][k]['status']=='passed' for k in selected):
                print('所选阶段已完成，整体仍有缺项。用不带 --only 的原命令补齐。')
                return
            raise SystemExit('仍有缺项或校验错误。排查后重跑相同命令，勿将部分包当成完整回传。')
        if config['smoke']:print('小样本检查通过，不作正式结果。')
        elif mode in ('verify','analyze'):print('全部阶段复核通过。')
        else:print('全部 9 阶段复核通过，只需回传 '+str(dest))

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:raise SystemExit('已暂停，请用同一目录续跑。')
