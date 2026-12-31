"""Compile-only CPU start override candidate; no live starts or grants."""
import ast,builtins,hashlib,json,os,subprocess,symtable
from pathlib import Path
import step90_gpu as g
from step104_import_probe import TARGETS,DISTS
PROBE=g.RG+"/providers/Microsoft.App/jobs/mkety-ltx-marking-loader"
GPU_SHA="5a3ff17656fe971e608579e5eee26d951caa5b9b3434ace7f1994a3407aa5146"
CPU_SHA="e5bee9f9a14c64987b64fcd4cdb0d6a176c6ebb8eee05365934c8729eb0b23d9"
PROBE_SHA="63cd2d6a72e6b0f3214add0a581f6bd3f49925fdd10df1687c1da582d58e85f3"
FILTER_SOURCE_SHA="85b20e1bf61abaac0e8118cf1ed1e8ee4c8aa7bb19b2f6a9aae142ad90d63518"
need=g.require
def get(path,api=g.API):
    need(path in (PROBE,PROBE+"/executions"),"CPU probe read scope")
    return g.cli(["rest","--method","get","--url","https://management.azure.com"+path+"?api-version="+api,"--subscription",g.SUB])
def isolate(gpu):
    c=g.container(gpu)
    need(g.payload(c)==GPU_SHA and c.get("image")==g.IMAGE,"GPU source binding")
    outer=ast.parse(c["args"][0])
    hits=[x.value for x in ast.walk(outer) if isinstance(x,ast.Constant) and isinstance(x.value,str) and "def restrict_local():" in x.value]
    need(len(hits)==1,"isolation child")
    f=[x for x in ast.parse(hits[0]).body if isinstance(x,ast.FunctionDef) and x.name=="restrict_local"]
    # The entire deployed command/args is already pinned by GPU_SHA.
    # Python releases differ in ast.dump and ast.unparse formatting; preserve
    # the exact original filter source bytes rather than reserializing the AST.
    need(len(f)==1,"unique filter definition")
    source=ast.get_source_segment(hits[0],f[0])
    need(isinstance(source,str) and source.startswith("def restrict_local():") and 0<len(source.encode())<16384,"filter source boundary")
    need(hashlib.sha256(source.encode()).hexdigest()==FILTER_SOURCE_SHA,"exact filter source identity")
    parsed=ast.parse(source)
    need(len(parsed.body)==1 and ast.dump(parsed.body[0],include_attributes=False)==ast.dump(f[0],include_attributes=False),"filter extraction equality")
    # Conservative lexical check in addition to the exact pinned source digest.
    # Avoid interpreter-specific symbol-table scope classification.
    nodes=list(ast.walk(parsed))
    local={x.id for x in nodes if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Store)}
    local.update(x.arg for x in nodes if isinstance(x,ast.arg))
    local.update(x.name for x in nodes if isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.ExceptHandler)) and x.name)
    need(not any(isinstance(x,(ast.Global,ast.Nonlocal,ast.Import,ast.ImportFrom)) for x in nodes),"filter unsupported binding")
    names={x.id for x in nodes if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Load)}-local
    need(names<=set(dir(builtins))|{"ctypes","errno","os","socket"},"filter dependency boundary")
    print("FILTER exact original source SHA256 "+hashlib.sha256(source.encode()).hexdigest(),flush=True)
    return source
def make_source(gpu):
    src=Path(__file__).with_name("step104_import_probe.py").read_text(encoding="utf-8")
    compile(src,"fixed-probe","exec")
    need(0<len(src.encode())<65536,"probe source size")
    child="import ctypes,errno,os,socket,sys,json,subprocess,time,signal,re\n"+isolate(gpu)+"\n"+"""try:
    assert os.geteuid()==10001
    assert os.environ.get('CUDA_VISIBLE_DEVICES')==''
    assert not any(os.path.exists(p) for p in ('/models','/work','/approval','/attempts'))
    restrict_local()
    for family in (socket.AF_INET,socket.AF_INET6):
        for kind in (socket.SOCK_STREAM,socket.SOCK_DGRAM):
            try:
                s=socket.socket(family,kind);s.close()
            except OSError as e:
                assert e.errno in (errno.EPERM,errno.EACCES)
            else:raise RuntimeError('socket restriction')
    a,b=socket.socketpair();a.close();b.close()
    print('PASS CPU IMPORT PROBE ISOLATION',flush=True)
    source="""+repr(src)+"""
    total="""+str(len(TARGETS))+"""
    ordered=[-1,21,17,18,14,15,16,19,20]+[i for i in range(total) if i not in (21,17,18,14,15,16,19,20)]
    deadline=time.monotonic()+420
    failures=0
    import selectors
    for i in ordered:
        left=deadline-time.monotonic()
        if left<1:raise RuntimeError('batch deadline')
        p=subprocess.Popen([sys.executable,'-B','-u','-c',source,str(i)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True)
        raw=bytearray();bad=False
        try:
            end=time.monotonic()+min(30,left)
            fd=p.stdout.fileno();os.set_blocking(fd,False)
            with selectors.DefaultSelector() as sel:
                sel.register(fd,selectors.EVENT_READ)
                while sel.get_map():
                    remaining=end-time.monotonic()
                    if remaining<=0:bad=True;break
                    for key,_ in sel.select(min(0.2,remaining)):
                        try:chunk=os.read(key.fd,4096)
                        except BlockingIOError:continue
                        if not chunk:sel.unregister(key.fd);continue
                        raw.extend(chunk)
                        if len(raw)>8192:bad=True;break
                    if bad:break
            if not bad:
                try:bad=p.wait(timeout=max(.01,end-time.monotonic()))!=0
                except subprocess.TimeoutExpired:bad=True
        finally:
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            p.wait(timeout=3);p.stdout.close()
        if bad or not raw.startswith(b'IMPORT_PROBE ') or raw.count(b'\\n')!=1:
            print('PROBE PROCESS FAILED '+str(i),flush=True);failures+=1;continue
        # Validate in the parent before emitting any child metadata.
        value=json.loads(raw[len(b'IMPORT_PROBE '):])
        if i==-1:
            versions=value.get('versions')
            keys=set("""+repr(DISTS)+""")
            assert set(value)=={'versions'} and isinstance(versions,dict) and set(versions)==keys
            assert all(isinstance(v,str) and (v in ('not-found','unavailable') or re.fullmatch(r'[0-9][0-9A-Za-z.+!_-]{0,79}',v)) for v in versions.values())
        else:
            assert set(value)=={'target','status','error','symbolIndex','elapsedMs'} and value['target']==i and value['status'] in ('passed','failed') and type(value['elapsedMs']) is int and 0<=value['elapsedMs']<=30000
            if value['status']=='passed':assert value['error'] is None and value['symbolIndex'] is None
            else:
                failures+=1;err=value['error']
                assert isinstance(err,dict) and set(err)=={'kind','dependency'} and err['kind'] in """+repr(tuple(sorted(__import__("step104_import_probe").KINDS|{"other"})))+""" and err['dependency'] in """+repr(tuple(sorted(__import__("step104_import_probe").ROOTS|{"unknown"})))+"""
                assert value['symbolIndex'] is None or type(value['symbolIndex']) is int and 0<=value['symbolIndex']<"""+repr(tuple(len(v) for _,v in TARGETS))+"""[i]
        print('IMPORT_PROBE '+json.dumps(value,sort_keys=True,separators=(',',':')),flush=True)
    print('PASS CPU IMPORT PROBE COLLECTION failures='+str(failures),flush=True)
    raise SystemExit(1 if failures else 0)
except SystemExit:raise
except BaseException:
    print('BLOCKED CPU IMPORT PROBE; NO RAW DATA',flush=True)
    raise SystemExit(1) from None
"""
    compile(child,"isolated-probe-preview","exec")
    # Explicit clean CPU environment; intentionally not identical to A100.
    # No incoming identity/credential variables or inherited model paths.
    env={"PATH":"/usr/local/bin:/usr/bin:/bin","PYTHONPATH":"/opt/ltx-core:/opt/ltx-pipelines","HOME":"/tmp","CUDA_VISIBLE_DEVICES":"","HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","PYTHONDONTWRITEBYTECODE":"1","TOKENIZERS_PARALLELISM":"false","OMP_NUM_THREADS":"2","MKL_NUM_THREADS":"2"}
    parent="import os,sys,resource\nassert os.geteuid()==10001\nassert not any(os.path.exists(p) for p in ('/models','/work','/approval','/attempts'))\nlimit=resource.getrlimit(resource.RLIMIT_NOFILE)[0]\nassert 3<=limit<=1048576\nos.closerange(3,int(limit))\nos.execve(sys.executable,[sys.executable,'-B','-u','-c',"+repr(child)+"],"+repr(env)+")\n"
    compile(parent,"cpu-probe-parent-preview","exec")
    need(len(parent.encode())<65536,"command argument bound")
    return parent
def main():
    a=g.cli(["account","show"]);need(a.get("id")==g.SUB and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","subscription")
    c=g.arm_get(g.CPU);gpu=g.arm_get(g.GPU);e=g.arm_get(g.ENV);p=get(PROBE)
    need(g.payload(g.container(c))==CPU_SHA and g.payload(g.container(gpu))==GPU_SHA,"accepted diagnostics")
    ch=g.hist(g.CPU,9,9);gh=g.hist(g.GPU,6,1)
    need(any(x.get("name","").endswith("-mov4fmp") for x in ch) and any(x.get("name","").endswith("-4r91944") and g.prop(x).get("status")=="Failed" for x in gh),"exact execution history")
    h=get(PROBE+"/executions",g.EXAPI);rows=h.get("value",[])
    need(not h.get("nextLink") and len(rows)==10 and all(g.prop(x).get("status") in ("Succeeded","Failed","Stopped","Canceled","Cancelled") for x in rows),"loader history")
    x=g.container(p);pr=g.prop(p);cfg=pr.get("configuration",{});m=cfg.get("manualTriggerConfig",{});r=x.get("resources",{})
    need(p.get("id","").lower()==PROBE.lower() and pr.get("provisioningState")=="Succeeded" and (pr.get("environmentId") or pr.get("managedEnvironmentId") or "").lower()==g.ENV.lower() and pr.get("workloadProfileName")=="Consumption","existing CPU job")
    need(g.payload(x)==PROBE_SHA and x.get("image")==g.IMAGE and r.get("cpu")==2 and r.get("memory")=="4Gi" and not r.get("gpu") and cfg.get("triggerType")=="Manual" and cfg.get("replicaRetryLimit")==0 and cfg.get("replicaTimeout")==600 and m.get("parallelism")==1 and m.get("replicaCompletionCount")==1 and not cfg.get("secrets") and not g.template(p).get("initContainers"),"existing CPU limits")
    ids=(p.get("identity") or {}).get("userAssignedIdentities",{});regs=cfg.get("registries",[]);settings=cfg.get("identitySettings",[])
    need(len(ids)==len(regs)==len(settings)==1 and regs[0].get("server")=="mketyprodacr.azurecr.io" and regs[0].get("identity") in ids and not regs[0].get("passwordSecretRef") and settings[0].get("identity") in ids and settings[0].get("lifecycle")=="None","pull-only identity")
    src=make_source(gpu)
    # JobExecutionTemplate schema, no persistent template PATCH.
    override={"containers":[{"name":x["name"],"image":g.IMAGE,"resources":{"cpu":2,"memory":"4Gi"},"command":["python","-B","-u","-c"],"args":[src],"env":[]}],"initContainers":[]}
    print("PASS existing exact CPU runtime and histories; compile-only filter matches prior diagnostic",flush=True)
    print("PLAN one-time CPU execution override sha256 "+g.digest(override)+" source bytes "+str(len(src.encode())),flush=True)
    print("HOLD start-only owner authorization required; mount omission provider behavior and actual import compatibility untested; runtime rejects any mounted model/work path",flush=True)
    print("PASS no Azure writes, role grants, compute starts or GPU",flush=True)
    return override, g.digest({"loader":g.job_spec(p),"loaderHistory":g.execution_spec(rows),"cpu":g.job_spec(c),"gpu":g.job_spec(gpu),"cpuHistory":g.execution_spec(ch),"gpuHistory":g.execution_spec(gh)})
if __name__=="__main__":
    try:main()
    except (KeyError,ValueError,TypeError,SyntaxError):raise SystemExit("BLOCKED unexpected preview shape") from None
