"""Isolated synthetic API load test. Never point this at a real/user database.

Set GRE_BENCHMARK_DATABASE_URL to a NEW PostgreSQL database whose name contains
_test_ (recommended gre_perf_test_<random>); credentials are never printed.
The current database role needs CREATEDB if the target database does not exist.
Run from backend: python scripts/benchmark_api.py --duration 600 --concurrency 20
The script initializes only an empty database, seeds labelled synthetic data,
starts its own temporary API, and always stops that exact child process.
"""
import argparse,asyncio,hashlib,json,math,os,platform,secrets,socket,subprocess,sys,time
from collections import Counter,defaultdict
from datetime import UTC,datetime,timedelta
from pathlib import Path
from urllib.parse import urlsplit,unquote,urlunsplit
from uuid import UUID,uuid5
import asyncpg,httpx

ROOT=Path(__file__).resolve().parents[2]
BACKEND=ROOT/'backend'
ROUTES=('/questions?size=20','/documents?size=20','/reports','/review/today','/knowledge-points?size=20')
NOTICE='SYNTHETIC PERFORMANCE FIXTURES ONLY. Programmatic approval is NOT human content review. No real learner data.'

def parse_target(url):
    parsed=urlsplit(url.replace('postgresql+asyncpg:','postgresql:'))
    name=unquote(parsed.path.lstrip('/'))
    if parsed.scheme!='postgresql' or not parsed.hostname or '_test_' not in name or not all(c.isalnum() or c=='_' for c in name) or len(name)>63 or parsed.query or parsed.fragment:
        raise ValueError('Only a dedicated PostgreSQL database name containing _test_ is allowed')
    return parsed,name

def connection_args(parsed,database):
    return dict(host=parsed.hostname,port=parsed.port or 5432,user=unquote(parsed.username or 'postgres'),password=unquote(parsed.password or ''),database=database)

async def initialize(url,seed,storage):
    parsed,name=parse_target(url)
    admin=await asyncpg.connect(**connection_args(parsed,'postgres'))
    try:
        if not await admin.fetchval('SELECT 1 FROM pg_database WHERE datname=$1',name):
            await admin.execute('CREATE DATABASE "'+name+'"')
    finally:await admin.close()
    db=await asyncpg.connect(**connection_args(parsed,name))
    try:
        count=await db.fetchval("SELECT count(*) FROM information_schema.tables WHERE table_schema NOT IN ('pg_catalog','information_schema')")
        if count:raise ValueError('Benchmark refuses any nonempty database; choose a new _test_ database')
        for path in [ROOT/'01_schema.sql']+sorted((BACKEND/'migrations').glob('[0-9][0-9][0-9]_*.sql')):
            await db.execute(path.read_text(encoding='utf-8-sig'))
        await db.execute('SET search_path=gre,public')
        stamp=datetime.now(UTC);day=stamp.astimezone(__import__('zoneinfo').ZoneInfo('Asia/Shanghai')).date()
        def uid(label):return uuid5(UUID('7704b3e7-c516-4ac9-a7ca-588225f4b279'),str(seed)+':'+label)
        from app.core.security import hash_password
        password_hash=hash_password(secrets.token_urlsafe(30))
        users=[uid('user:'+str(i)) for i in range(100)];tokens=[secrets.token_urlsafe(32) for _ in users]
        async def copy(table,columns,rows):
            await db.copy_records_to_table(table,schema_name='gre',columns=columns,records=rows)
        async with db.transaction():
            await copy('user_profile',['id','username','password_hash','display_name','role','status'],[(u,'synthetic_'+str(i),password_hash,'合成压测账户'+str(i),'reviewer' if i==0 else 'learner','active') for i,u in enumerate(users)])
            await copy('auth_session',['id','user_id','token_hash','expires_at'],[(uid('session:'+str(i)),u,hashlib.sha256(tokens[i].encode()).hexdigest(),stamp+timedelta(days=1)) for i,u in enumerate(users)])
            source_rows=[];version_rows=[];chunk_rows=[];point_rows=[]
            for i,user in enumerate(users):
                doc=uid('doc:'+str(i));version=uid('doc-version:'+str(i));key=f'{user}/{doc}/{version}.txt'
                source_rows.append((doc,user,'SYNTHETIC PRIVATE '+str(i),NOTICE,'private','draft'))
                lines=[]
                for j in range(100):
                    content=f'SYNTHETIC fixture {i}/{j}: although introduces contrast; use context clues before choosing a word. 合成知识片段，仅用于隔离性能验收。'
                    lines.append(content);cid=uid(f'chunk:{i}:{j}')
                    chunk_rows.append((cid,version,content,json.dumps({'paragraph':j+1,'start':0,'end':len(content)}),'pending'))
                    if j<5:point_rows.append((uid(f'point:{i}:{j}'),cid,'SYNTHETIC 知识点'+str(j),NOTICE,True))
                body='\n'.join(lines);path=storage/key;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(body,encoding='utf-8')
                version_rows.append((version,doc,1,hashlib.sha256(body.encode()).hexdigest(),key,'txt','ready'))
            public_doc=uid('public-doc');public_version=uid('public-version')
            source_rows.append((public_doc,None,'SYNTHETIC PUBLIC PERFORMANCE ONLY',NOTICE,'public','published'))
            version_rows.append((public_version,public_doc,1,hashlib.sha256(NOTICE.encode()).hexdigest(),'public/synthetic.txt','txt','ready'))
            await copy('source_document',['id','owner_id','title','source_ref','visibility','status'],source_rows[:-1])
            await db.execute('INSERT INTO source_document(id,title,source_ref,license_note,visibility,status) VALUES($1,$2,$3,$3,\'public\',\'published\')',public_doc,'SYNTHETIC PUBLIC PERFORMANCE ONLY',NOTICE)
            await copy('document_version',['id','document_id','version','file_hash','storage_key','format','parse_status'],version_rows)
            await copy('knowledge_chunk',['id','document_version_id','content','locator','index_status'],chunk_rows)
            await copy('knowledge_point',['id','chunk_id','name','description','active'],point_rows)
            await copy('question',['id','title'],[(uid('question:'+str(i)),'SYNTHETIC NOT HUMAN REVIEWED '+str(i)) for i in range(100)])
            await copy('question_version',['id','question_id','version','document_version_id','type','difficulty','stem','options','answer_key','explanation','review_status','reviewer_id','reviewed_at'],[(uid('question-version:'+str(i)),uid('question:'+str(i)),1,public_version,'TC',i%5+1,'SYNTHETIC: The quiet garden was ___.',json.dumps([['calm','noisy','crowded']]),'[0]',NOTICE,'approved',users[0],stamp) for i in range(100)])
            attempts=[];analyses=[];labels=[];plans=[];tasks=[];allocations=[]
            tag=await db.fetchval("SELECT id FROM error_tag WHERE code='E01'")
            for i,user in enumerate(users):
                plan=uid('plan:'+str(i));plans.append((plan,user,day,20))
                for j in range(100):
                    aid=uid(f'attempt:{i}:{j}');qv=uid('question-version:'+str(j));correct=j%3!=0
                    attempts.append((aid,user,qv,'[0]' if correct else '[1]',NOTICE,'low' if j<20 else 'medium',correct,1000,f'synthetic-{seed}-{i}-{j}',stamp-timedelta(days=j%29)))
                    if j<20:
                        analysis=uid(f'analysis:{i}:{j}');analyses.append((analysis,user,aid,1,'confirmed',True,'manual','manual',stamp,NOTICE));labels.append((uid(f'label:{i}:{j}'),user,analysis,tag,True))
                        task=uid(f'task:{i}:{j}');tasks.append((task,user,plan,qv,analysis,NOTICE,day,'pending',0,f'synthetic-{seed}-{i}-{j}',json.dumps([1,3,7,14,30])))
                        allocations.append((user,plan,task))
            await copy('attempt_record',['id','user_id','question_version_id','selected_answers','reasoning','confidence','is_correct','elapsed_ms','submission_key','created_at'],attempts)
            await copy('error_analysis',['id','user_id','attempt_id','version','status','is_current','model_version','prompt_version','confirmed_at','comment'],analyses)
            await copy('analysis_label',['id','user_id','analysis_id','tag_id','is_primary'],labels)
            await copy('review_plan',['id','user_id','plan_date','daily_limit'],plans)
            await copy('review_task',['id','user_id','plan_id','question_version_id','analysis_id','reason','due_date','status','success_streak','dedup_key','intervals_snapshot'],tasks)
            await copy('review_allocation',['user_id','plan_id','task_id'],allocations)
        await db.execute('ANALYZE')
        version=await db.fetchval('SHOW server_version')
        counts={table:await db.fetchval('SELECT count(*) FROM gre.'+table) for table in ['user_profile','knowledge_chunk','attempt_record','knowledge_point','question_version','review_task']}
        return tokens,counts,version
    finally:await db.close()

def percentile(values,fraction):
    if not values:return None
    return round(sorted(values)[max(0,math.ceil(len(values)*fraction)-1)]*1000,3)

def machine():
    from importlib.metadata import version
    return {'os':platform.system(),'os_release':platform.release(),'architecture':platform.machine(),'processor':platform.processor(),'logical_cpus':os.cpu_count(),'python':platform.python_version(),'fastapi':version('fastapi'),'sqlalchemy':version('sqlalchemy'),'httpx':version('httpx')}

async def load(base,tokens,duration,concurrency):
    stats={route:{'latencies':[],'statuses':Counter(),'errors':0} for route in ROUTES}
    started=time.monotonic();deadline=started+duration
    async with httpx.AsyncClient(timeout=30,limits=httpx.Limits(max_connections=concurrency,max_keepalive_connections=concurrency)) as client:
        # Warmup is outside the measured window, using all five endpoint types.
        for route in ROUTES:
            response=await client.get(base+route,headers={'Authorization':'Bearer '+tokens[0]})
            if response.status_code!=200:raise RuntimeError('Warmup failed for '+route+'; HTTP '+str(response.status_code))
        started=time.monotonic();deadline=started+duration
        async def worker(index):
            iteration=0
            while time.monotonic()<deadline:
                route=ROUTES[(index+iteration+iteration//5)%len(ROUTES)];entry=stats[route];tick=time.monotonic()
                token=tokens[(index+iteration*concurrency)%len(tokens)]
                try:
                    response=await client.get(base+route,headers={'Authorization':'Bearer '+token})
                    status=str(response.status_code);failed=response.status_code!=200
                    if not failed:
                        data=response.json()
                        failed=not isinstance(data,dict) or data.get('code')!='OK'
                except (httpx.HTTPError,ValueError):status='transport_error';failed=True
                entry['latencies'].append(time.monotonic()-tick);entry['statuses'][status]+=1;entry['errors']+=int(failed);iteration+=1
        async def progress():
            while time.monotonic()<deadline:
                remaining=deadline-time.monotonic()
                await asyncio.sleep(min(30,max(0,remaining)))
                print(json.dumps({'progress_seconds':round(time.monotonic()-started),'requests':sum(len(v['latencies']) for v in stats.values()),'errors':sum(v['errors'] for v in stats.values())}),flush=True)
                if remaining<=30:return
        await asyncio.gather(*(worker(i) for i in range(concurrency)),progress())
    elapsed=time.monotonic()-started;all_times=[value for row in stats.values() for value in row['latencies']];errors=sum(row['errors'] for row in stats.values())
    routes={route:{'samples':len(row['latencies']),'p50_ms':percentile(row['latencies'],.50),'p95_ms':percentile(row['latencies'],.95),'max_ms':round(max(row['latencies'])*1000,3) if row['latencies'] else None,'errors':row['errors'],'error_rate':row['errors']/len(row['latencies']) if row['latencies'] else 1,'statuses':dict(row['statuses'])} for route,row in stats.items()}
    result={'measured_seconds':round(elapsed,3),'requested_seconds':duration,'concurrency':concurrency,'account_rotation_count':len(tokens),'samples':len(all_times),'errors':errors,'error_rate':errors/len(all_times) if all_times else 1,'throughput_per_second':round(len(all_times)/elapsed,3),'p50_ms':percentile(all_times,.5),'p95_ms':percentile(all_times,.95),'routes':routes}
    result['criteria']={'p95_limit_ms':2000,'error_rate_exclusive_limit':.01,'minimum_seconds':600,'minimum_concurrency':20}
    result['performance_passed']=all(row['p95_ms'] is not None and row['p95_ms']<=2000 and row['error_rate']<.01 for row in routes.values())
    result['full_acceptance_window']=duration>=600 and concurrency>=20
    return result

async def main(args):
    url=os.environ.get('GRE_BENCHMARK_DATABASE_URL','');parsed,name=parse_target(url)
    if not 1<=args.duration<=86400 or not 1<=args.concurrency<=200:raise ValueError('duration/concurrency out of range')
    with socket.socket() as probe:probe.bind(('127.0.0.1',args.port))
    storage=args.storage.resolve()
    if storage.exists() and any(storage.iterdir()):raise ValueError('Benchmark storage must be empty')
    storage.mkdir(parents=True,exist_ok=True)
    tokens,counts,pg=await initialize(url,args.seed,storage)
    env=os.environ.copy();env.update(DATABASE_URL=url,STORAGE_DIR=str(storage),DEEPSEEK_API_KEY='',DELETION_LEDGER_KEY=secrets.token_urlsafe(32),GOVERNANCE_DIR=str(storage/'governance'))
    env['PYTHONPATH']=os.pathsep.join(str(Path(p).resolve()) for p in sys.path if p and Path(p).is_dir())
    process=None;args.output.parent.mkdir(parents=True,exist_ok=True)
    log_path=args.output.with_suffix('.server.log')
    with log_path.open('w',encoding='utf-8') as log:
        try:
            process=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(args.port),'--log-level','warning','--no-access-log'],cwd=BACKEND,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            async with httpx.AsyncClient(timeout=2) as client:
                for _ in range(100):
                    if process.poll() is not None:raise RuntimeError('Temporary API exited; inspect private server log')
                    try:
                        if (await client.get(f'http://127.0.0.1:{args.port}/api/v1/health')).status_code==200:break
                    except httpx.HTTPError:pass
                    await asyncio.sleep(.1)
                else:raise RuntimeError('Temporary API startup timed out')
            result=await load(f'http://127.0.0.1:{args.port}/api/v1',tokens,args.duration,args.concurrency)
            result.update(generated_at=datetime.now(UTC).isoformat(),fixture_notice=NOTICE,seed=args.seed,dataset=counts,machine=machine(),postgres_version=pg,database_name=name,model_calls=0,scope='Single local API process and PostgreSQL; synthetic read workload, no model calls or login load.')
            args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({'completed':True,'samples':result['samples'],'p95_ms':result['p95_ms'],'errors':result['errors'],'performance_passed':result['performance_passed'],'full_acceptance_window':result['full_acceptance_window']}),flush=True)
            return result
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                try:process.wait(timeout=10)
                except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)

def cli():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--duration',type=int,default=600);parser.add_argument('--concurrency',type=int,default=20);parser.add_argument('--seed',type=int,default=42);parser.add_argument('--port',type=int,default=8013)
    parser.add_argument('--storage',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    try:result=asyncio.run(main(parser.parse_args()))
    except Exception as error:
        print('Benchmark failed: '+type(error).__name__+'. Check isolated database permissions, schema and private logs; credentials suppressed.',file=sys.stderr)
        return 2
    return 0 if result['performance_passed'] else 1
if __name__=='__main__':raise SystemExit(cli())
