"""Compile-only recovery candidate for CPU probe stopped at parent path guard.
Preserve previous source, exact isolation, CPU limits and no inference.
Allow existing /models RO mount only after control-plane and runtime checks.
No Azure mutation, no start, no model reads.
"""
import ast,json,os
from pathlib import Path
import step90_gpu as g
import step104_cpu_preview as p
OLD_OVERRIDE="8b4089fca277497c03367aec42017258985c7e7b10f9c82b339de3cb9592d272"
FAILED="mkety-ltx-marking-loader-lqvh3u1"
need=g.require
def build(gpu,loader):
    old=p.make_source(gpu)
    name=g.container(loader)["name"]
    def override(src):
        return {"containers":[{"name":name,"image":g.IMAGE,"resources":{"cpu":2,"memory":"4Gi"},"command":["python","-B","-u","-c"],"args":[src],"env":[]}],"initContainers":[]}
    need(g.digest(override(old))==OLD_OVERRIDE,"original CPU override")
    guard=Path(__file__).with_name("step109_mount_guard.py").read_text(encoding="utf-8")
    compile(guard,"mount-guard","exec")
    parent_tree=ast.parse(old)
    call=parent_tree.body[-1]
    need(isinstance(call,ast.Expr) and isinstance(call.value,ast.Call) and ast.unparse(call.value.func)=="os.execve" and len(call.value.args)==3,"parent exec")
    args=call.value.args[1];need(isinstance(args,ast.List) and len(args.elts)==5 and isinstance(args.elts[-1],ast.Constant) and isinstance(args.elts[-1].value,str),"parent child payload")
    child=args.elts[-1].value
    ct=ast.parse(child)
    hits=[n for n in ast.walk(ct) if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id=="source" and isinstance(n.value,ast.Constant) and isinstance(n.value.value,str)]
    need(len(hits)==1,"child probe payload")
    probe=hits[0].value.value
    probe_anchor='    if any(os.path.ismount(p) or os.path.exists(p) for p in ("/models","/work","/approval","/attempts")):raise RuntimeError("model and attempt paths excluded")'
    old_guard="assert not any(os.path.exists(p) for p in ('/models','/work','/approval','/attempts'))"
    need(probe.count(probe_anchor)==1 and child.count(old_guard)==1 and old.count("\n"+old_guard+"\n")==1,"guard anchors")
    # Use a private namespace; no mutation of original filter or probe globals.
    invoke="_mount_guard={};exec(compile("+repr(guard)+",'fixed-mount-guard','exec'),_mount_guard);_mount_guard['check']()"
    probe2=probe.replace(probe_anchor,"    "+invoke)
    child2=child.replace("    "+old_guard,"    "+invoke)
    # Replace the exact literal of the probe source, not arbitrary AST nodes.
    lit=ast.get_source_segment(child,hits[0].value)
    need(isinstance(lit,str) and child2.count(lit)==1,"unique original probe literal")
    child2=child2.replace(lit,repr(probe2))
    old_lit=ast.get_source_segment(old,args.elts[-1])
    need(isinstance(old_lit,str) and old.count(old_lit)==1,"unique original child literal")
    parent2=old.replace(old_lit,repr(child2)).replace("\n"+old_guard+"\n","\n"+invoke.replace("_mount_guard['check']()","print('PASS CPU MODEL MOUNT '+_mount_guard['check'](),flush=True)")+"\n")
    for src in (probe2,child2,parent2):compile(src,"candidate","exec")
    need(len(parent2.encode())<65536,"candidate argument bound")
    # Reconstruct original filter source in child and compare exact bytes.
    def filter_source(text):
        nodes=[n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name=="restrict_local"]
        need(len(nodes)==1,"filter uniqueness")
        return ast.get_source_segment(text,nodes[0])
    need(filter_source(child2)==filter_source(child)==p.isolate(gpu),"unchanged original filter")
    return override(parent2)
def main():
    a=g.cli(["account","show"]);need(a.get("id")==g.SUB==os.environ["SUB"] and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","subscription")
    c=g.arm_get(g.CPU);gpu=g.arm_get(g.GPU);loader=p.get(p.PROBE)
    need(g.payload(g.container(c))==p.CPU_SHA and g.payload(g.container(gpu))==p.GPU_SHA and g.payload(g.container(loader))==p.PROBE_SHA,"original payloads")
    ch=g.hist(g.CPU,9,9);gh=g.hist(g.GPU,6,1)
    h=p.get(p.PROBE+"/executions",g.EXAPI);rows=h.get("value",[])
    need(not h.get("nextLink") and len(rows)==11 and all(g.prop(x).get("status") in ("Succeeded","Failed","Stopped","Canceled","Cancelled") for x in rows),"terminal histories")
    exact=[x for x in rows if x.get("name","").rsplit("/",1)[-1]==FAILED]
    need(len(exact)==1 and g.prop(exact[0]).get("status")=="Failed" and g.payload(g.container(exact[0]))==g.payload({"command":["python","-B","-u","-c"],"args":[p.make_source(gpu)]}),"exact failed probe")
    cfg=g.prop(loader).get("configuration",{});x=g.container(loader);r=x.get("resources",{});m=cfg.get("manualTriggerConfig",{})
    need(g.prop(loader).get("workloadProfileName")=="Consumption" and g.prop(loader).get("provisioningState")=="Succeeded" and (g.prop(loader).get("environmentId") or g.prop(loader).get("managedEnvironmentId") or "").lower()==g.ENV.lower(),"loader environment")
    need(x.get("image")==g.IMAGE and r.get("cpu")==2 and r.get("memory")=="4Gi" and not r.get("gpu") and cfg.get("triggerType")=="Manual" and cfg.get("replicaTimeout")==600 and cfg.get("replicaRetryLimit")==0 and m.get("parallelism")==1 and m.get("replicaCompletionCount")==1 and not cfg.get("secrets") and not g.template(loader).get("initContainers"),"CPU configuration")
    ids=(loader.get("identity") or {}).get("userAssignedIdentities",{});regs=cfg.get("registries",[]);settings=cfg.get("identitySettings",[])
    need(len(ids)==len(regs)==len(settings)==1 and regs[0].get("identity") in ids and regs[0].get("server")=="mketyprodacr.azurecr.io" and not regs[0].get("passwordSecretRef") and settings[0].get("identity") in ids and settings[0].get("lifecycle")=="None","pull-only identity")
    mounts=x.get("volumeMounts",[]);vol=g.template(loader).get("volumes",[])
    need(len(mounts)==len(vol)==1 and mounts[0].get("mountPath")=="/models" and mounts[0].get("volumeName")==vol[0].get("name") and vol[0].get("storageType")=="AzureFile" and vol[0].get("storageName")=="ltx-models","existing model-only alias")
    af=g.prop(g.arm_get(g.ENV+"/storages/ltx-models")).get("azureFile",{})
    need(af.get("accessMode")=="ReadOnly" and af.get("accountName")=="mketymodelsprod" and af.get("shareName")=="models" and af.get("identity") and not af.get("accountKey"),"existing RO alias")
    q=g.arm_get(g.ENV+"/usages","2025-01-01")
    rr=[x for x in q.get("value",[]) if "a100" in json.dumps(x.get("name",{})).lower() and "consumption" in json.dumps(x.get("name",{})).lower()]
    need(not q.get("nextLink") and len(rr)==1 and rr[0].get("currentValue")==0,"idle A100")
    t=build(gpu,loader)
    print("PASS exact failed CPU probe, eleven loader histories, original RO alias and idle A100",flush=True)
    print("PLAN mount-aware CPU override SHA256 "+g.digest(t)+" bytes "+str(len(t["containers"][0]["args"][0].encode())),flush=True)
    print("HOLD compile-only; model mount if inherited is readable, not isolated from trusted imports; no weight load requested; separate owner approval required for another CPU start",flush=True)
    print("PASS no Azure mutation, permissions, package changes, GPU or CPU dispatch",flush=True)
    return t,g.digest({"loader":g.job_spec(loader),"loaderHistory":g.execution_spec(rows),"cpu":g.job_spec(c),"gpu":g.job_spec(gpu),"cpuHistory":g.execution_spec(ch),"gpuHistory":g.execution_spec(gh),"modelAlias":af,"override":t})
if __name__=="__main__":
    try:main()
    except (KeyError,ValueError,TypeError,SyntaxError):raise SystemExit("BLOCKED unexpected preview shape") from None
