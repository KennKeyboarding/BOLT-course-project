#!/usr/bin/env python3
"""Real zlib task: prepare profiles and binaries, then separated measurement batches."""
import argparse, csv, hashlib, io, json, math, os, platform, random, re, shutil
import statistics, struct, subprocess, tarfile, time
from pathlib import Path

REV='9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58'
SOURCE_SHA='9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23'
MASK=(1<<64)-1
HERE=Path(__file__).resolve().parent
TESTS=['access-log','source-code','telemetry','mixed-backup']
VARIANTS=['single-a','single-b','merged','guard-a','guard-b','none']

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,v): Path(p).write_text(json.dumps(v,indent=2,ensure_ascii=False)+'\n')
def run(cmd,log=None,cwd=None,env=None):
    cmd=list(map(str,cmd))
    if log:
        with Path(log).open('w') as f:
            subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,check=True,cwd=cwd,env=env)
        return Path(log).read_text()
    return subprocess.check_output(cmd,cwd=cwd,env=env,text=True)
def timed(binary,data,n,expected):
    start=time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    got=run([binary,data,n])
    ns=time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)-start
    assert got==expected,(binary,data,got,expected)
    return ns,got.strip()
def expected_line(meta,n):
    return f"input={meta['size']} compressed={meta['compressed']} rounds={n} hash_sum={(meta['hash']*n)&MASK}\n"
def textsection(p):
    return run(['objdump','-s','-j','.text',p]).split('Contents of section .text:\n',1)[1]

def inputs(out,src):
    data=out/'inputs'; data.mkdir()
    rng=random.Random(2026120401)
    a=b''.join((json.dumps({'service':'metrics','host':i%8,'sensor':i%32,'value':i%100,'ok':True},separators=(',',':'))+'\n').encode() for i in range(16000))
    b=bytearray()
    for i in range(8192):
        payload=(bytes([i%16])*96 if i%3 else rng.randbytes(96))
        b.extend(struct.pack('<QII',i*1000,i%32,i%100)+payload)
    testlog=b''.join((json.dumps({'time':1700000000+i,'method':['GET','POST','DELETE'][i%3], 'path':f'/api/users/{i%1007}/'+('archive/'*(i%4)), 'status':[200,200,404,503][i%4], 'latency_us':(i*i)%120013,'agent':['mobile','web','batch'][i%3]},separators=(',',':'))+'\n').encode() for i in range(6500))
    code=b''.join(p.name.encode()+b'\n'+p.read_bytes()+b'\n' for p in sorted(src.glob('*')) if p.suffix in ('.c','.h'))
    rng=random.Random(2026120402); sensor=bytearray()
    for i in range(8192):
        sensor.extend(struct.pack('<Ifff',i,math.sin(i/25),math.cos(i/41),20+(i%13)/8))
        sensor.extend(rng.randbytes(80) if i%5 else bytes(80))
    mixed=b''.join((code[i:i+8192] if (i//8192)%3 else rng.randbytes(8192)) for i in range(0,min(len(code),1048576),8192))
    values={'train-a':a,'train-b':bytes(b),'access-log':testlog,'source-code':code,'telemetry':bytes(sensor),'mixed-backup':mixed}
    meta={}
    for name,value in values.items():
        (data/name).write_bytes(value)
        meta[name]={'size':len(value),'sha256':sha(data/name)}
    save(out/'inputs.json',meta)
    return meta

def compile_zlib(out,profile=False):
    archive=HERE/'vendor/zlib-1.3.1.tar.gz'; assert sha(archive)==SOURCE_SHA
    build=out/('source-pg' if profile else 'source')
    build.mkdir()
    with tarfile.open(archive) as t:
        for m in t.getmembers():
            assert not m.name.startswith('/') and '..' not in Path(m.name).parts
        t.extractall(build)
    src=build/'zlib-1.3.1'
    env=dict(os.environ,CC='clang',CFLAGS='-O2 -g -fno-pie'+(' -pg' if profile else ''))
    run(['./configure','--static'],out/('configure-pg.log' if profile else 'configure.log'),src,env)
    run(['make','-j6','libz.a'],out/('compile-pg.log' if profile else 'compile.log'),src,env)
    binary=out/('zbench-pg' if profile else 'zbench')
    run(['clang','-O2','-g','-fno-pie','-no-pie','-Wl,--emit-relocs',*(['-pg'] if profile else []),'-I',src,HERE/'driver.c',src/'libz.a','-o',binary])
    return binary,src

def prepare(args):
    out=args.out.resolve(); out.mkdir(parents=True,exist_ok=True)
    assert not any(out.iterdir()),'prepare requires empty output directory'
    save(out/'plan.json',{'plan_sha256':sha(HERE/'PLAN.md'),'script_sha256':sha(HERE/'run.py'),'driver_sha256':sha(HERE/'driver.c'),'source_archive_sha256':SOURCE_SHA,'revision':REV,'tests':TESTS,'variants':VARIANTS,'prepared_at':time.strftime('%Y-%m-%dT%H:%M:%S%z')})
    for name,path in [('upstream',args.upstream),('modified',args.bolt)]:
        version=run([path,'--version']); assert REV in version
        (out/(name+'-version.txt')).write_text(version)
    binary,src=compile_zlib(out)
    (out/'input.dis').write_text(run(['objdump','-d',binary]))
    meta=inputs(out,src)
    for name,m in meta.items():
        line=run([binary,out/'inputs'/name,1])
        x=re.fullmatch(r'input=(\d+) compressed=(\d+) rounds=1 hash_sum=(\d+)\n',line); assert x
        m.update(compressed=int(x[2]),hash=int(x[3]))
    save(out/'inputs.json',meta)
    instrument=out/'instrumented'; dump=out/'training.fdata'
    run([args.bolt,binary,'--instrument',f'--instrumentation-file={dump}',f'--instrumentation-binpath={instrument}','-o',instrument],out/'instrument.log')
    for name in ('train-a','train-b'):
        timed(instrument,out/'inputs'/name,1,expected_line(meta[name],1))
        dump.rename(out/(name+'.fdata'))
    with (out/'merged.fdata').open('w') as merged, (out/'merge.log').open('w') as diag:
        subprocess.run([str(args.merge),str(out/'train-a.fdata'),str(out/'train-b.fdata')],stdout=merged,stderr=diag,check=True)
    # merge-fdata diagnostics go to stderr, not into the profile output.
    common=['--reorder-blocks=ext-tsp','--tsp-threshold=0','--reorder-functions=none','--split-functions=0','--no-threads','--verify-cfg','--print-reordered']
    variants=out/'variants'; variants.mkdir()
    for mode in VARIANTS+['upstream-a','upstream-b','none-b']:
        profile='merged' if mode=='merged' else ('train-b' if mode.endswith('-b') else 'train-a')
        other='train-a' if profile=='train-b' else 'train-b'
        guard=mode.startswith('guard'); modified=guard or mode.startswith('single')
        options=common.copy()
        if mode.startswith('none'): options[0]='--reorder-blocks=none'
        if modified: options.extend([f'--reorder-blocks-profile-agreement={int(guard)}',f'--reorder-blocks-agreement-profile={out/(other+".fdata")}'])
        run([args.bolt if modified else args.upstream,binary,'-o',variants/mode,f'--data={out/(profile+".fdata")}',*options],out/(mode+'.log'))
        (out/(mode+'.dis')).write_text(run(['objdump','-d',variants/mode]))
    for a in 'ab': assert textsection(variants/('single-'+a))==textsection(variants/('upstream-'+a)), 'disabled option differs from vanilla'
    assert textsection(variants/'none')==textsection(variants/'none-b'), 'none depends on primary profile'
    with (out/'checks.csv').open('w',newline='') as f:
        w=csv.writer(f); w.writerow(['variant','input','rounds','verified_output'])
        for name,m in meta.items():
            for mode in VARIANTS+['upstream-a','upstream-b','none-b']:
                _,line=timed(variants/mode,out/'inputs'/name,1,expected_line(m,1)); w.writerow([mode,name,1,line])
    rounds={}; calibration={}
    for name in TESTS:
        timed(binary,out/'inputs'/name,1,expected_line(meta[name],1))
        samples=[timed(binary,out/'inputs'/name,5,expected_line(meta[name],5))[0] for _ in range(3)]
        rounds[name]=max(1,math.ceil(300_000_000*5/statistics.median(samples)))
        calibration[name]={'calibration_repetitions':5,'elapsed_ns':samples,'frozen_repetitions':rounds[name]}
    save(out/'rounds.json',rounds)
    save(out/'calibration.json',calibration)
    hashes={str(p.relative_to(out)):sha(p) for p in [binary,*variants.iterdir(),*(out/'inputs').iterdir(),out/'train-a.fdata',out/'train-b.fdata',out/'merged.fdata']}
    save(out/'hashes.json',hashes)
    # Diagnostic build for statistical time sampling, never used as a timing variant.
    pg,_=compile_zlib(out,True)
    for name in TESTS:
        pgdir=out/('gprof-'+name); pgdir.mkdir()
        n=rounds[name]*12
        line=run([pg,out/'inputs'/name,n],cwd=pgdir); assert line==expected_line(meta[name],n)
        run(['gprof','-b',pg,pgdir/'gmon.out'],out/('gprof-'+name+'.txt'))
    # Isolate each named function to reveal its exact agreement result.
    hot=['deflate_slow','longest_match','inflate','inflate_fast','_tr_flush_block','compress2','uncompress2']
    for name in hot:
        for a,b in [('a','b'),('b','a')]:
            target=out/('focus-'+name+'-'+a)
            run([args.bolt,binary,'-o',target,f'--data={out/("train-"+a+".fdata")}',*common,f'--funcs={name}','--reorder-blocks-profile-agreement',f'--reorder-blocks-agreement-profile={out/("train-"+b+".fdata")}'],out/('focus-'+name+'-'+a+'.log'))
    save(out/'environment.json',{'platform':platform.platform(),'compiler':run(['clang','--version']),'cpu':run(['lscpu']),'revision':REV,'initial_program_sha256':sha(binary),'tools':{name:{'path':str(path),'sha256':sha(path)} for name,path in [('upstream',args.upstream),('modified',args.bolt),('merge-fdata',args.merge)]}})
    print('Prepared profiles, variants, independent correctness checks and diagnostic hotspots',flush=True)

def stats(xs):
    q=statistics.quantiles(xs,n=4,method='inclusive'); return {'median':statistics.median(xs),'p25':q[0],'p75':q[2]}
def summary(out):
    rows=list(csv.DictReader((out/'timings.csv').open()))
    meta=json.loads((out/'inputs.json').read_text()); data={}; ratios={}; batch_data={}; rng=random.Random(20261204)
    measured=[r for r in rows if r['phase']=='measure']
    for name in TESTS:
        values={v:stats([int(r['elapsed_ns'])/1e6 for r in measured if r['input']==name and r['variant']==v]) for v in VARIANTS}
        for v in values: values[v]['mib_per_s']=meta[name]['size']*json.loads((out/'rounds.json').read_text())[name]/(1024**2)/(values[v]['median']/1000)
        data[name]=values
        lookup={(int(r['batch']),int(r['round']),r['variant']):int(r['elapsed_ns']) for r in measured if r['input']==name}
        ratios[name]={}
        batch_data[name]={str(b):{v:stats([int(r['elapsed_ns'])/1e6 for r in measured if r['input']==name and r['variant']==v and int(r['batch'])==b]) for v in VARIANTS} for b in (1,2)}
        for guard in ['guard-a','guard-b']:
            for base in ['single-a','single-b','merged','none']:
                batches=[[100*(lookup[(b,r,guard)]/lookup[(b,r,base)]-1) for r in range(12)] for b in [1,2]]
                boots=sorted(statistics.median([x for batch in batches for x in rng.choices(batch,k=len(batch))]) for _ in range(10000))
                batch_ci=[]
                for values in batches:
                    bb=sorted(statistics.median(rng.choices(values,k=len(values))) for _ in range(10000))
                    batch_ci.append([bb[249],bb[9749]])
                ratios[name][guard+'/'+base]={'paired_percent':stats(sum(batches,[])),'ci95':[boots[249],boots[9749]],'batch_medians':[statistics.median(x) for x in batches],'batch_ci95':batch_ci,'primary_comparison':base=='single-'+guard[-1]}
    baselines=['single-a','single-b','merged','none']
    loss={v:{name:100*(data[name][v]['median']/min(data[name][b]['median'] for b in baselines)-1) for name in TESTS} for v in VARIANTS}
    batch_loss={str(b):{v:{name:100*(batch_data[name][str(b)][v]['median']/min(batch_data[name][str(b)][base]['median'] for base in baselines)-1) for name in TESTS} for v in VARIANTS} for b in (1,2)}
    save(out/'summary.json',{'times_ms':data,'batch_times_ms':batch_data,'comparisons':ratios,'batch_loss_to_best_baseline_percent':batch_loss,'batch_worst_loss_percent':{b:{v:max(losses.values()) for v,losses in vs.items()} for b,vs in batch_loss.items()},'loss_to_best_baseline_percent':loss,'worst_loss_percent':{v:max(loss[v].values()) for v in VARIANTS},'method':'24 measurements per variant/input, 2 separated batches, stratified paired bootstrap 10000','note':'The per-input best baseline is an oracle diagnostic, not a deployable selection rule. Eight primary input/profile comparisons are exploratory; 95% intervals are unadjusted and do not establish an overall performance claim by selecting one favorable result.'})
    return rows

def measure(args):
    out=args.out.resolve(); assert args.batch in [1,2]
    meta=json.loads((out/'inputs.json').read_text()); rounds=json.loads((out/'rounds.json').read_text()); hashes=json.loads((out/'hashes.json').read_text())
    for p,h in hashes.items(): assert sha(out/p)==h,p
    initial_affinity=sorted(os.sched_getaffinity(0)); cpu=min(initial_affinity); os.sched_setaffinity(0,{cpu})
    statepath=out/'measurement-state.json'; state=json.loads(statepath.read_text()) if statepath.exists() else {}
    if args.batch==2:
        assert 'batch1_end_epoch' in state
        assert time.time()-state['batch1_end_epoch']>=60,'Second batch must start >=60 sec after batch one'
    state[f'batch{args.batch}_start_epoch']=time.time();state[f'batch{args.batch}_initial_affinity']=initial_affinity;state[f'batch{args.batch}_effective_affinity']=sorted(os.sched_getaffinity(0));state[f'batch{args.batch}_platform']=platform.platform();state[f'batch{args.batch}_python']=platform.python_version();save(statepath,state)
    csvpath=out/'timings.csv'; assert (not csvpath.exists()) if args.batch==1 else csvpath.exists()
    with csvpath.open('w' if args.batch==1 else 'a',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        if args.batch==1:w.writerow(['phase','batch','round','input','position','variant','repetitions','elapsed_ns','verified_output'])
        def one(phase,r,name,pos,v):
            ns,line=timed(out/'variants'/v,out/'inputs'/name,rounds[name],expected_line(meta[name],rounds[name]))
            w.writerow([phase,args.batch,r,name,pos,v,rounds[name],ns,line]);f.flush()
        for warm in range(2):
            for name in TESTS:
                for pos,v in enumerate(VARIANTS):one('warmup',warm,name,pos,v)
        for r in range(12):
            names=TESTS[r%4:]+TESTS[:r%4]
            for ni,name in enumerate(names):
                shift=(r+TESTS.index(name)+args.batch-1)%len(VARIANTS)
                order=VARIANTS[shift:]+VARIANTS[:shift]
                if r>=6:order=order[::-1]
                for pos,v in enumerate(order):one('measure',r,name,pos,v)
            print('batch',args.batch,'round',r+1,'complete',flush=True)
    for p,h in hashes.items(): assert sha(out/p)==h,p
    state[f'batch{args.batch}_end_epoch']=time.time();state[f'batch{args.batch}_cpu']=cpu;save(statepath,state)
    if args.batch==2: summary(out)

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['prepare','measure','summary']);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--upstream',type=Path,default=Path('/var/tmp/bolt-study/bolt/upstream/bin/llvm-bolt'))
    p.add_argument('--bolt',type=Path,default=Path('/var/tmp/bolt-study/bolt/modified/bin/llvm-bolt'))
    p.add_argument('--merge',type=Path,default=Path('/var/tmp/bolt-study/merge-fdata'))
    p.add_argument('--batch',type=int,default=1)
    a=p.parse_args();{'prepare':prepare,'measure':measure,'summary':lambda x:summary(x.out)}[a.action](a)
if __name__=='__main__':main()
