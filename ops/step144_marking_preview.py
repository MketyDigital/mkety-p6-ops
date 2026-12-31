"""Compile-only marker and metadata audit using exact successful mount-aware CPU payload.
No start, PATCH, dependency install, model file reads or new permissions.
"""
import ast,hashlib,json,os
from pathlib import Path
import step90_gpu as g
import step104_cpu_preview as p
need=g.require
PRIOR="1ad5510d6695c958ebe61a22b02de0cb44242e88dde76eacb88c64758b69eaaa"
GPU="455b01d0180649d0e1ada02f457cdcbdf6fa015b7bc2ae87835e7c4c3a16b9cd"
CPU="5593999334555789721d4bbd8c5dd533ab19ecf5d336f49ea6c9ff219e0da228"
def name(x):return x.get("name","").rsplit("/",1)[-1]
def override(loader,source):
    return {"containers":[{"name":g.container(loader)["name"],"image":g.IMAGE,"resources":{"cpu":2,"memory":"4Gi"},"command":["python","-B","-u","-c"],"args":[source],"env":[]}],"initContainers":[]}
def filter_bytes(child):
    ns=[n for n in ast.parse(child).body if isinstance(n,ast.FunctionDef) and n.name=="restrict_local"]
    need(len(ns)==1,"unique isolation filter")
    raw=ast.get_source_segment(child,ns[0])
    need(isinstance(raw,str) and hashlib.sha256(raw.encode()).hexdigest()==p.FILTER_SOURCE_SHA,"exact isolation filter")
    return raw
def build(loader,prior,gpu):
    old=g.container(prior)["args"][0]
    need(g.digest(override(loader,old))==PRIOR,"exact previously accepted CPU override")
    tree=ast.parse(old);call=tree.body[-1]
    need(isinstance(call,ast.Expr) and isinstance(call.value,ast.Call) and ast.unparse(call.value.func)=="os.execve" and len(call.value.args)==3,"parent launch")
    args=call.value.args[1];need(isinstance(args,ast.List) and isinstance(args.elts[-1],ast.Constant) and isinstance(args.elts[-1].value,str),"child literal")
    child=args.elts[-1].value
    gchildren=[n.value for n in ast.walk(ast.parse(g.container(gpu)["args"][0])) if isinstance(n,ast.Constant) and isinstance(n.value,str) and "def restrict_local():" in n.value]
    need(len(gchildren)==1 and filter_bytes(child)==filter_bytes(gchildren[0]),"CPU/GPU filter identity")
    start="\n    source=";end="\nexcept SystemExit:raise"
    need(child.count(start)==child.count(end)==1 and child.index(start)<child.index(end),"old batch boundaries")
    prefix=child[:child.index(start)]
    need("PASS CPU IMPORT PROBE ISOLATION" in prefix and "restrict_local()" in prefix and "fixed-mount-guard" in prefix,"accepted guard prefix")
    raw=Path(__file__).with_name("step144_marking_probe.py").read_text(encoding="utf-8")
    compile(raw,"metadata-audit","exec")
    env=ast.literal_eval(call.value.args[2])
    need(env.get("PYTHONPATH")=="/opt/ltx-core:/opt/ltx-pipelines","exact pinned module paths")
    subsource="import os,sys\nassert os.environ.get('PYTHONPATH')=='/opt/ltx-core:/opt/ltx-pipelines'\nsys.path[:0]=['/opt/ltx-core','/opt/ltx-pipelines']\nns={'__name__':'__probe__'}\nexec(compile("+repr(raw)+",'marker-import','exec'),ns)\nns['child'](int(sys.argv[1]))\n"
    compile(subsource,"marker-child","exec")
    child2=prefix+"\n    exec(compile("+repr(raw)+",'marking-audit','exec'),{'__name__':'__main__','MARKING_CHILD_SOURCE':"+repr(subsource)+"})\n    print('PASS CPU MARKING DEPENDENCY AUDIT',flush=True)"+child[child.index(end):]
    literal=ast.get_source_segment(old,args.elts[-1])
    need(isinstance(literal,str) and old.count(literal)==1,"unique child literal")
    parent=old.replace(literal,repr(child2))
    compile(child2,"metadata-child","exec");compile(parent,"metadata-parent","exec")
    need(len(parent.encode())<65536 and filter_bytes(child2)==filter_bytes(child),"preserved isolation")
    # Reversibility of parent and exact prefix/suffix preserved.
    nt=ast.parse(parent);nc=nt.body[-1].value.args[1].elts[-1]
    newliteral=ast.get_source_segment(parent,nc)
    need(parent.count(newliteral)==1 and parent.replace(newliteral,literal)==old,"unchanged parent guards and environment")
    return override(loader,parent)
def main():
    a=g.cli(["account","show"]);need(a.get("id")==g.SUB==os.environ["SUB"] and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","subscription")
    cpu=g.arm_get(g.CPU);gpu=g.arm_get(g.GPU);loader=p.get(p.PROBE)
    need(g.payload(g.container(cpu))==CPU and g.payload(g.container(gpu))==GPU and g.payload(g.container(loader))==p.PROBE_SHA,"unchanged current jobs")
    ch=g.hist(g.CPU,11,11);gh=g.hist(g.GPU,7,1)
    need(any(name(x)=="mkety-ltx-mount-probe-w0uporx" for x in ch) and any(name(x)=="mkety-ltx-synthetic-a100-v1-ykiyg5q" and g.prop(x).get("status")=="Failed" for x in gh),"exact current histories")
    h=p.get(p.PROBE+"/executions",g.EXAPI);rows=h.get("value",[])
    need(not h.get("nextLink") and len(rows)==12 and all(g.prop(x).get("status") in ("Succeeded","Failed","Stopped","Canceled","Cancelled") for x in rows),"loader terminal histories")
    hits=[x for x in rows if name(x)=="mkety-ltx-marking-loader-8zf4x9n"]
    need(len(hits)==1 and g.prop(hits[0]).get("status")=="Succeeded","exact previously successful CPU diagnostic")
    x=g.container(loader);cfg=g.prop(loader).get("configuration",{});r=x.get("resources",{});m=cfg.get("manualTriggerConfig",{})
    need(g.prop(loader).get("workloadProfileName")=="Consumption" and g.prop(loader).get("provisioningState")=="Succeeded" and (g.prop(loader).get("environmentId") or g.prop(loader).get("managedEnvironmentId") or "").lower()==g.ENV.lower(),"loader environment")
    need(x.get("image")==g.IMAGE and r.get("cpu")==2 and r.get("memory")=="4Gi" and not r.get("gpu") and cfg.get("triggerType")=="Manual" and cfg.get("replicaTimeout")==600 and cfg.get("replicaRetryLimit")==0 and m.get("parallelism")==1 and m.get("replicaCompletionCount")==1 and not cfg.get("secrets") and not g.template(loader).get("initContainers"),"CPU configuration")
    ids=(loader.get("identity") or {}).get("userAssignedIdentities",{});regs=cfg.get("registries",[]);settings=cfg.get("identitySettings",[])
    need(len(ids)==len(regs)==len(settings)==1 and regs[0].get("identity") in ids and regs[0].get("server")=="mketyprodacr.azurecr.io" and not regs[0].get("passwordSecretRef") and settings[0].get("identity") in ids and settings[0].get("lifecycle")=="None","pull-only identity")
    mounts=x.get("volumeMounts",[]);vol=g.template(loader).get("volumes",[])
    need(len(mounts)==len(vol)==1 and mounts[0].get("mountPath")=="/models" and mounts[0].get("volumeName")==vol[0].get("name") and vol[0].get("storageType")=="AzureFile" and vol[0].get("storageName")=="ltx-models","existing model-only alias")
    af=g.prop(g.arm_get(g.ENV+"/storages/ltx-models")).get("azureFile",{})
    need(af.get("accessMode")=="ReadOnly" and af.get("accountName")=="mketymodelsprod" and af.get("shareName")=="models" and af.get("identity") and not af.get("accountKey"),"existing RO alias")
    q=g.arm_get(g.ENV+"/usages","2025-01-01");rr=[x for x in q.get("value",[]) if "a100" in json.dumps(x.get("name",{})).lower() and "consumption" in json.dumps(x.get("name",{})).lower()]
    need(not q.get("nextLink") and len(rr)==1 and rr[0].get("currentValue")==0,"idle A100")
    t=build(loader,hits[0],gpu)
    print("PASS exact prior successful CPU payload, original isolation and mount guards preserved; current histories verified",flush=True)
    print("PLAN targeted marking CPU override SHA256 "+g.digest(t)+" bytes "+str(len(t["containers"][0]["args"][0].encode())),flush=True)
    print("HOLD compile-only candidate, actual marking imports and installed metadata unobserved; existing RO mount may be readable, no model reads requested",flush=True)
    return t,g.digest({"loader":g.job_spec(loader),"loaderHistory":g.execution_spec(rows),"cpu":g.job_spec(cpu),"gpu":g.job_spec(gpu),"cpuHistory":g.execution_spec(ch),"gpuHistory":g.execution_spec(gh),"modelAlias":af,"override":t})
if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,TypeError,SyntaxError):raise SystemExit("BLOCKED unexpected marking preview shape") from None
