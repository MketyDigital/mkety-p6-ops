"""Temporary P6 CPU seed controller. No GPU dispatch; no arbitrary input."""
import copy, hashlib, json, os, re, subprocess, sys, time, urllib.request, urllib.error
SUB="693b87c2-606b-4cd5-8ebb-3b8f36a1a9ad"
ROOT="/subscriptions/"+SUB+"/resourceGroups/mkety-shared-prod-rg/providers/Microsoft.App/jobs/"
CPU=ROOT+"mkety-ltx-mount-probe"
GPU=ROOT+"mkety-ltx-synthetic-a100-v1"
ENV="/subscriptions/"+SUB+"/resourceGroups/mkety-ai-gpu-rg/providers/Microsoft.App/managedEnvironments/mkety-ltx-isolated-env"
OLD="mkety-synthetic-a100-20261230-v1"
NEW="mkety-synthetic-a100-20261231-v2"
API="2026-03-02-preview"
EXAPI="2026-01-01"
OLD_CPU="bc579bc63a1cb2a4d5406b951a8de22ac7ca6703cf8ad527d98b375eabb182d5"
OLD_GPU="e0fdcada6cdc8834235e02233a5a38b92399f2f47614fa29ec3d0324f4f4587f"
OLD_SEED="8e26a8e7fde918c2715481e32be648004b8a295e0f95679462dcbca2e08a528f"
NEW_MAIN="bd0269d87eb65e7de59840b32c720d5c843b612ee2aa2f2630dde320c44a8815"
NEW_INIT="09598231e29ac2041f4bd2951b641b69acc6ddd6a761300e8b7094d2ff984825"
IMAGE="mketyprodacr.azurecr.io/studio-ltx-runtime@sha256:fd5ca5f14260ba67a754ca662e847c3b3dfef35254a2e64f02f254f649c6d557"
def need(ok,msg):
    if not ok: raise SystemExit("BLOCKED "+msg)
def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def ph(c):return digest({"command":c.get("command") or [],"args":c.get("args") or []})
def prop(d):return d.get("properties",{})
def temp(d):return prop(d).get("template",{})
def one(d):
    cs=temp(d).get("containers",[]);need(len(cs)==1,"container count");return cs[0]
def cli(args):
    p=subprocess.run(["az",*args,"--only-show-errors","-o","json"],capture_output=True,text=True,timeout=45)
    need(p.returncode==0,"Azure CLI request failed")
    return json.loads(p.stdout)
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**k):return None
def arm(path,api=API,method="GET",body=None):
    need(path==ENV or path.startswith(ENV+"/storages/") or path in (CPU,GPU) or path.startswith(CPU+"/executions") or path.startswith(GPU+"/executions") or path==CPU+"/start","ARM scope")
    need(method=="GET" or (method=="PATCH" and path==CPU) or (method=="POST" and path==CPU+"/start"),"forbidden operation")
    data=json.dumps(body).encode() if body is not None else (b"" if method=="POST" else None)
    req=urllib.request.Request("https://management.azure.com"+path+"?api-version="+api,method=method,data=data,headers={"Authorization":"Bearer "+TOKEN,"Content-Type":"application/json","Accept":"application/json"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=75) as r:
            raw=r.read(4*1024*1024+1);need(len(raw)<=4*1024*1024,"response too large");return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:raise SystemExit("BLOCKED ARM "+method+" HTTP "+str(e.code)+"; do not retry mutation")
    except (OSError,ValueError):raise SystemExit("BLOCKED ARM "+method+" unknown response; do not retry mutation")
def history(path,n,success):
    d=arm(path+"/executions",EXAPI);rows=d.get("value",[])
    need(not d.get("nextLink") and len(rows)==n,"execution history count/pagination")
    statuses=[prop(x).get("status") for x in rows]
    need(statuses.count("Succeeded")==success and all(s in {"Succeeded","Failed","Stopped","Canceled","Cancelled"} for s in statuses),"execution status drift")
    return {x["name"].rsplit("/",1)[-1] for x in rows}
def guard(d,path):
    p=prop(d);c=p.get("configuration",{});m=c.get("manualTriggerConfig",{})
    need(d.get("id","").lower()==path.lower() and p.get("provisioningState")=="Succeeded","job ID/state")
    need((p.get("environmentId") or p.get("managedEnvironmentId") or "").lower()==ENV.lower(),"job environment")
    need(c.get("triggerType")=="Manual" and c.get("replicaRetryLimit")==0 and m.get("parallelism")==1 and m.get("replicaCompletionCount")==1,"job trigger/retry")
    return c
def cpu_guard(d):
    c=guard(d,CPU);i=d.get("identity") or {}
    need(i.get("type","None")=="None" and not i.get("userAssignedIdentities") and not c.get("secrets") and not c.get("registries") and not c.get("identitySettings"),"CPU identity/secret drift")
    need(prop(d).get("workloadProfileName")=="Consumption" and 0<c.get("replicaTimeout",0)<=300,"CPU profile/timeout")
def mounts(d):
    rows=one(d).get("volumeMounts",[]);vs={v["name"]:v for v in temp(d).get("volumes",[])}
    need(len({v["mountPath"] for v in rows})==len(rows),"duplicate mounts")
    return {v["mountPath"]:(v,vs[v["volumeName"]]) for v in rows}
def alias(m,path,name,scope):
    need(path in m,"mount missing")
    a,v=m[path];need(v.get("storageType")=="AzureFile" and v.get("storageName")==name and a.get("subPath","").strip("/")==scope and not v.get("secrets"),"mount scope")
    return v
def storage(name,mode):
    a=prop(arm(ENV+"/storages/"+name)).get("azureFile",{})
    need(a.get("accountName")=="mketyattemptsprod" and a.get("shareName")=="attempts" and a.get("accessMode")==mode and a.get("identity") and not a.get("accountKey") and not a.get("accountKeyVaultProperties"),"storage alias/auth")
    return a
def make_template(cpu,gpu,prev):
    cm=mounts(cpu);gm=mounts(gpu)
    need(set(cm)=={"/approval","/work"} and set(gm)=={"/models","/approval","/work"},"mount sets")
    av=alias(cm,"/approval","ltx-synthetic-approval",OLD+"/approval")
    alias(cm,"/work","ltx-synthetic-approval",OLD+"/work")
    alias(gm,"/approval","ltx-synthetic-approval",OLD+"/approval")
    wv=alias(gm,"/work","ltx-attempts",OLD+"/work")
    c=one(cpu);p=one(prev);image=c.get("image","")
    need(re.fullmatch(r"(?:(?:docker\.io/)?(?:library/)?)python(?::[^@]+)?@sha256:[0-9a-f]{64}",image) is not None and p.get("image")==image,"CPU pinned image")
    r=c.get("resources",{});need(r.get("cpu")==0.5 and r.get("memory")=="1Gi" and not r.get("gpu") and not c.get("env") and not temp(cpu).get("initContainers"),"CPU resources/env")
    need(ph(p)==OLD_SEED and p.get("command")==["python3","-u","-c"] and len(p.get("args",[]))==1,"old seed")
    oldkey=hashlib.sha256(OLD.encode()).hexdigest();newkey=hashlib.sha256(NEW.encode()).hexdigest()
    main=p["args"][0].replace(OLD,NEW).replace(oldkey,newkey)
    approval=json.dumps({"schema":"mkety-ltx-synthetic-benchmark-v1","inventorySha256":"cbca52508b05b95fe99fefa0af51e891c45319b7952acdcd12491490ab7a971a","attemptKey":"capability:"+newkey,"allowSyntheticA100":True},separators=(",",":"))
    init="""import os,stat
from pathlib import Path
if os.geteuid()==0:
    os.setgroups([]); os.setgid(10001); os.setuid(10001)
assert os.geteuid()==10001
root=Path('/seed')
assert root.is_dir() and not root.is_symlink()
assert sum(row.split()[4]=='/seed' for row in Path('/proc/self/mountinfo').read_text().splitlines())==1
assert not (os.statvfs(root).f_flag & os.ST_RDONLY)
assert not any(Path(p).exists() for p in ('/approval','/work','/attempts','/models'))
scope=root / '"""+NEW+"""'
# Exclusive creation: an existing directory, symlink or incomplete attempt stops the job.
scope.mkdir(mode=0o700,exist_ok=False)
a=scope/'approval'; w=scope/'work'
a.mkdir(mode=0o700,exist_ok=False); w.mkdir(mode=0o700,exist_ok=False)
assert not a.is_symlink() and not w.is_symlink()
with (a/'benchmark.json').open('x',encoding='utf-8') as f:
    f.write('"""+approval+"""'); f.flush(); os.fsync(f.fileno())
assert (a/'benchmark.json').read_text()=='"""+approval+"""' and not any(w.iterdir())
print('PASS FRESH SYNTHETIC NAMESPACE CREATED',flush=True)
"""
    def vol(name,storage_name,v):
        d={"name":name,"storageType":"AzureFile","storageName":storage_name}
        if v.get("mountOptions"):d["mountOptions"]=v["mountOptions"]
        return d
    def container(name,source,mm):return {"name":name,"image":image,"command":["python3","-u","-c"],"args":[source],"resources":{"cpu":0.5,"memory":"1Gi"},"volumeMounts":mm}
    def mount(n,p,s=None):
        d={"volumeName":n,"mountPath":p}
        if s is not None:d["subPath"]=s
        return d
    t={"containers":[container(c["name"],main,[mount("approval","/approval",NEW+"/approval"),mount("attempt-work","/work",NEW+"/work")])],"initContainers":[container("seed",init,[mount("attempt-work","/seed")])],"volumes":[vol("approval","ltx-synthetic-approval",av),vol("attempt-work","ltx-attempts",wv)]}
    need(ph(t["containers"][0])==NEW_MAIN and ph(t["initContainers"][0])==NEW_INIT,"reconstructed payload checksum")
    compile(main,"seed-main","exec");compile(init,"seed-init","exec")
    return t
def preflight():
    cpu=arm(CPU);gpu=arm(GPU);cpu_guard(cpu);guard(gpu,GPU)
    need(ph(one(cpu))==OLD_CPU and ph(one(gpu))==OLD_GPU and one(gpu).get("image")==IMAGE,"old job payload drift")
    before=history(CPU,5,5);gb=history(GPU,4,1)
    need({"mkety-ltx-mount-probe-c6vxqv5","mkety-ltx-mount-probe-hxpxq9f"}<=before and {"mkety-ltx-synthetic-a100-v1-"+s for s in ("775mdnz","qi91p66","bbcng8k")}<=gb,"history identity")
    prev=arm(CPU+"/executions/mkety-ltx-mount-probe-hxpxq9f",EXAPI)
    need(prop(prev).get("status")=="Succeeded","prior seed status")
    ro=storage("ltx-synthetic-approval","ReadOnly");rw=storage("ltx-attempts","ReadWrite")
    need(ro["identity"]==rw["identity"],"storage alias identity")
    env=prop(arm(ENV))
    need(env.get("provisioningState")=="Succeeded" and env.get("vnetConfiguration",{}).get("internal") is True,"environment posture")
    t=make_template(cpu,gpu,prev)
    return cpu,gpu,before,gb,t
def verify(d,t):
    cpu_guard(d)
    for key in ("containers","initContainers"):
        got=temp(d).get(key,[]);exp=t[key];need(len(got)==len(exp),"readback container count")
        for a,b in zip(got,exp):
            need(a.get("name")==b["name"] and a.get("image")==b["image"] and ph(a)==ph(b) and not a.get("env"),"readback payload")
            r=a.get("resources",{});need(r.get("cpu")==0.5 and r.get("memory")=="1Gi" and not r.get("gpu"),"readback resources")
            def mm(c):return sorted((x["volumeName"],x["mountPath"],x.get("subPath","").strip("/")) for x in c.get("volumeMounts",[]))
            need(mm(a)==mm(b),"readback mounts")
    def vv(t):return sorted((v["name"],v.get("storageType"),v.get("storageName"),v.get("mountOptions") or "") for v in t.get("volumes",[]))
    need(vv(temp(d))==vv(t),"readback volumes")
if __name__=="__main__":
    try:
        mode=os.environ.get("P6_MODE")
        need(mode in {"plan","apply"},"mode")
        a=cli(["account","show"]);need(a.get("id")==SUB and a.get("tenantId")==os.environ["EXPECTED_TENANT"] and a.get("state")=="Enabled","account")
        TOKEN=cli(["account","get-access-token","--subscription",SUB,"--resource","https://management.azure.com/"]).get("accessToken","")
        need(bool(TOKEN),"token")
        cpu,gpu,before,gb,t=preflight()
        print("PASS corrected cross-resource-group environment, storage aliases, exact historical payloads and fresh CPU template",flush=True)
        if mode=="plan":sys.exit(0)
        need(os.environ.get("P6_CONFIRM")=="PREPARE-FRESH-CPU" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1","explicit single attempt authorization")
        arm(CPU,method="PATCH",body={"properties":{"template":t}})
        for _ in range(30):
            d=arm(CPU);state=prop(d).get("provisioningState")
            need(state not in {"Failed","Canceled"},"CPU update failed")
            if state=="Succeeded" and ph(one(d))==NEW_MAIN:break
            time.sleep(3)
        else:raise SystemExit("BLOCKED CPU update not verified; do not rerun")
        verify(d,t);need(prop(d).get("configuration")==prop(cpu).get("configuration"),"configuration drift")
        need(history(CPU,5,5)==before and history(GPU,4,1)==gb and arm(GPU)==gpu,"execution or GPU spec drift")
        print("PASS exact CPU-only readback; submitting one CPU start",flush=True)
        arm(CPU+"/start",EXAPI,method="POST")
        print("PASS CPU start returned; never repeat apply",flush=True)
    except (KeyError,TypeError,ValueError,subprocess.TimeoutExpired):
        raise SystemExit("BLOCKED unexpected response shape; no automatic retry")
