"""P6 diagnostic only: one existing A100 job, no retry, no resource creation.

The original failure-tail enhancement was not recovered. Keep the exact
previously reviewed runtime, changing only the two mount paths and attempt
namespace. A plan is read-only. An apply requires the existing protected
GitHub environment, a matching live plan fingerprint and first run attempt.
No exact prior billing receipt is fabricated.
"""
import ast
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import urllib.error

SUB="693b87c2-606b-4cd5-8ebb-3b8f36a1a9ad"
RG="/subscriptions/"+SUB+"/resourceGroups/mkety-shared-prod-rg"
CPU=RG+"/providers/Microsoft.App/jobs/mkety-ltx-mount-probe"
GPU=RG+"/providers/Microsoft.App/jobs/mkety-ltx-synthetic-a100-v1"
ENV="/subscriptions/"+SUB+"/resourceGroups/mkety-ai-gpu-rg/providers/Microsoft.App/managedEnvironments/mkety-ltx-isolated-env"
API="2026-03-02-preview"
EXAPI="2026-01-01"
OLD="mkety-synthetic-a100-20261230-v1"
NEW="mkety-synthetic-a100-20261231-v2"
OLD_GPU="e0fdcada6cdc8834235e02233a5a38b92399f2f47614fa29ec3d0324f4f4587f"
NEW_GPU="68591776740968195f3adeff226720be8b251fb3ab319a06876b16549363355f"
NEW_CPU="bd0269d87eb65e7de59840b32c720d5c843b612ee2aa2f2630dde320c44a8815"
NEW_INIT="09598231e29ac2041f4bd2951b641b69acc6ddd6a761300e8b7094d2ff984825"
IMAGE="mketyprodacr.azurecr.io/studio-ltx-runtime@sha256:fd5ca5f14260ba67a754ca662e847c3b3dfef35254a2e64f02f254f649c6d557"
ALIASES=("ltx-models","ltx-synthetic-approval","ltx-attempts")

def require(ok,msg):
    if not ok:raise SystemExit("BLOCKED "+msg)
def digest(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def prop(d):return d.get("properties",{})
def template(d):return prop(d).get("template",{})
def container(d):
    c=template(d).get("containers",[])
    require(len(c)==1,"container count")
    return c[0]
def payload(c):return digest({"command":c.get("command") or [],"args":c.get("args") or []})
def job_spec(d,include_template=True):
    p=prop(d)
    v={"id":d.get("id"),"identity":d.get("identity"),"location":d.get("location"),
       "environment":p.get("environmentId") or p.get("managedEnvironmentId"),
       "profile":p.get("workloadProfileName"),"configuration":p.get("configuration")}
    if include_template:v["template"]=p.get("template")
    return v
def execution_spec(rows):
    return sorted([{"name":x.get("name","").rsplit("/",1)[-1],"id":x.get("id"),
                    "status":prop(x).get("status"),"start":prop(x).get("startTime"),
                    "end":prop(x).get("endTime"),"template":template(x)} for x in rows],key=lambda x:x["name"])
def env_spec(e,aliases):
    p=prop(e)
    return {"id":e.get("id"),"identity":e.get("identity"),"location":e.get("location"),
            "profile":p.get("workloadProfiles"),"vnet":p.get("vnetConfiguration"),
            "storage":{k:prop(v).get("azureFile") for k,v in aliases.items()}}
def snapshot(c,g,e,ch,gh,aliases):
    return digest({"cpu":job_spec(c),"gpu":job_spec(g),"env":env_spec(e,aliases),
                   "cpuHistory":execution_spec(ch),"gpuHistory":execution_spec(gh)})
def build_candidate(g):
    c=container(g);p=prop(g);cfg=p.get("configuration",{});m=cfg.get("manualTriggerConfig",{})
    require(g.get("id","").lower()==GPU.lower() and p.get("provisioningState")=="Succeeded" and (p.get("environmentId") or p.get("managedEnvironmentId") or "").lower()==ENV.lower(),"GPU binding")
    require(payload(c)==OLD_GPU and c.get("image")==IMAGE and c.get("command")==["python","-u","-c"] and len(c.get("args",[]))==1,"old GPU payload")
    r=c.get("resources",{})
    require(r.get("cpu")==24 and r.get("memory")=="220Gi" and r.get("gpu")==1 and not c.get("env") and not cfg.get("secrets") and not template(g).get("initContainers"),"GPU resources")
    require(cfg.get("triggerType")=="Manual" and cfg.get("replicaRetryLimit")==0 and cfg.get("replicaTimeout")==600 and m.get("parallelism")==1 and m.get("replicaCompletionCount")==1,"GPU execution bounds")
    source=c["args"][0]
    tree=ast.parse(source)
    literals=[x.value for x in ast.walk(tree) if isinstance(x,ast.Constant) and isinstance(x.value,str) and "def restrict_local():" in x.value]
    require(len(literals)==1 and literals[0].count(OLD)==1 and source.count(OLD)==1,"recovered scope")
    updated=source.replace(OLD,NEW)
    compile(updated,"gpu-bootstrap","exec")
    compile(literals[0].replace(OLD,NEW),"gpu-child","exec")
    t=copy.deepcopy(template(g));cc=t["containers"][0];cc["args"]=[updated]
    volumes={x["name"]:x for x in t.get("volumes",[])};mounts=cc.get("volumeMounts",[])
    require(len(volumes)==3 and len(mounts)==3 and {x.get("mountPath") for x in mounts}=={"/models","/approval","/work"},"GPU mount set")
    for x in mounts:
        v=volumes.get(x.get("volumeName"),{})
        expected={"/models":"ltx-models","/approval":"ltx-synthetic-approval","/work":"ltx-attempts"}[x["mountPath"]]
        require(v.get("storageType")=="AzureFile" and v.get("storageName")==expected and not v.get("secrets"),"GPU storage alias")
        if x["mountPath"] in {"/approval","/work"}:
            s=x.get("subPath","")
            require(s.strip("/") == OLD+x["mountPath"],"old mount scope")
            x["subPath"]=s.replace(OLD,NEW)
    require(payload(cc)==NEW_GPU,"fresh GPU canonical payload hash")
    restored=copy.deepcopy(t)
    restored["containers"][0]["args"]=[source]
    for x in restored["containers"][0]["volumeMounts"]:
        if x["mountPath"] in {"/approval","/work"}:x["subPath"]=x["subPath"].replace(NEW,OLD)
    require(restored==template(g),"unexpected change outside namespace")
    return t

def cli(args):
    p=subprocess.run(["az",*args,"--only-show-errors","-o","json"],capture_output=True,text=True,timeout=45)
    require(p.returncode==0,"Azure CLI read failed")
    try:return json.loads(p.stdout)
    except ValueError:raise SystemExit("BLOCKED invalid Azure response") from None
def arm_get(path,api=API):
    allowed={CPU,GPU,ENV,CPU+"/executions",GPU+"/executions",ENV+"/usages"}|{ENV+"/storages/"+n for n in ALIASES}
    require(path in allowed,"writer read scope")
    return cli(["rest","--method","get","--url","https://management.azure.com"+path+"?api-version="+api,"--subscription",SUB])
def hist(path,count,success):
    doc=arm_get(path+"/executions",EXAPI);r=doc.get("value",[])
    states=[prop(x).get("status") for x in r]
    require(not doc.get("nextLink") and len(r)==count and states.count("Succeeded")==success and all(s in {"Succeeded","Failed","Stopped","Canceled","Cancelled"} for s in states),"execution history drift")
    return r
def live():
    c=arm_get(CPU);g=arm_get(GPU);e=arm_get(ENV)
    ch=hist(CPU,6,6);gh=hist(GPU,4,1)
    aliases={name:arm_get(ENV+"/storages/"+name) for name in ALIASES}
    require(payload(container(c))==NEW_CPU and prop(c).get("provisioningState")=="Succeeded","fresh CPU template")
    ins=template(c).get("initContainers",[])
    require(len(ins)==1 and payload(ins[0])==NEW_INIT,"CPU initializer")
    match=[x for x in ch if x.get("name","").endswith("-nv3yuaw")]
    require(len(match)==1 and payload(container(match[0]))==NEW_CPU,"accepted CPU execution")
    require({x.get("name","").rsplit("/",1)[-1] for x in gh}=={"mkety-ltx-synthetic-a100-v1-"+s for s in ("28of2l7","bbcng8k","qi91p66","775mdnz")},"prior GPU identities")
    require(prop(e).get("provisioningState")=="Succeeded" and prop(e).get("vnetConfiguration",{}).get("internal") is True,"environment")
    quota=arm_get(ENV+"/usages","2025-01-01")
    rows=[x for x in quota.get("value",[]) if "a100" in json.dumps(x.get("name",{})).lower() and "consumption" in json.dumps(x.get("name",{})).lower()]
    require(not quota.get("nextLink") and len(rows)==1 and rows[0].get("currentValue")==0 and isinstance(rows[0].get("limit"),(int,float)) and rows[0]["limit"]>=1,"A100 usage not idle")
    return c,g,e,ch,gh,aliases
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def mutation(path,method,body=None):
    require((method,path) in {("PATCH",GPU),("POST",GPU+"/start")},"forbidden mutation")
    data=json.dumps(body).encode() if body is not None else b""
    version=API if method=="PATCH" else EXAPI
    req=urllib.request.Request("https://management.azure.com"+path+"?api-version="+version,method=method,data=data,headers={"Authorization":"Bearer "+TOKEN,"Content-Type":"application/json","Accept":"application/json"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=75) as response:
            require(response.status in (200,201,202,204),"unexpected mutation response; do not retry")
            # Do not publish response bodies, which can include the job template.
            response.read(4*1024*1024+1)
    except urllib.error.HTTPError as ex:raise SystemExit("BLOCKED ARM "+method+" HTTP "+str(ex.code)+"; do not retry mutation") from None
    except OSError:raise SystemExit("BLOCKED ARM "+method+" uncertain response; inspect only, do not retry") from None
def apply():
    global TOKEN
    require(os.environ.get("GITHUB_EVENT_NAME")=="workflow_dispatch" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1","manual first attempt required")
    require(os.environ.get("P6_DIAGNOSTIC_APPROVAL")=="ONE-A100-HISTORICAL-BILLING-INCOMPLETE","protected diagnostic workflow required")
    f=os.environ.get("P6_PLAN_FINGERPRINT","")
    require(re.fullmatch(r"[a-f0-9]{64}",f) is not None,"missing validated plan")
    a=cli(["account","show"])
    require(a.get("id")==SUB and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","writer subscription/tenant")
    TOKEN=cli(["account","get-access-token","--resource","https://management.azure.com/","--subscription",SUB]).get("accessToken","")
    require(bool(TOKEN),"writer token")
    c,g,e,ch,gh,aliases=live()
    require(snapshot(c,g,e,ch,gh,aliases)==f,"approved plan drift")
    t=build_candidate(g)
    print("PASS approved plan fingerprint and idle GPU recheck",flush=True)
    mutation(GPU,"PATCH",{"properties":{"template":t}})
    for _ in range(30):
        d=arm_get(GPU);state=prop(d).get("provisioningState")
        require(state not in {"Failed","Canceled"},"GPU configuration update failed; no start")
        if state=="Succeeded" and payload(container(d))==NEW_GPU:break
        time.sleep(3)
    else:raise SystemExit("BLOCKED GPU configuration readback unavailable; no start, do not replay")
    c2,d,e2,ch2,gh2,aliases2=live()
    require(job_spec(c2)==job_spec(c) and execution_spec(ch2)==execution_spec(ch) and execution_spec(gh2)==execution_spec(gh),"CPU or historical execution drift")
    require(job_spec(d,False)==job_spec(g,False) and template(d)==t and payload(container(d))==NEW_GPU,"GPU configuration readback mismatch")
    require(env_spec(e2,aliases2)==env_spec(e,aliases),"environment or storage alias drift")
    print("PASS exact fresh GPU template, unchanged identities and histories, zero A100 usage; submitting one start",flush=True)
    mutation(GPU+"/start","POST")
    print("PASS one A100 diagnostic start returned; no automatic retry; results only",flush=True)

def plan():
    import hashlib,json,os,re,subprocess
    sub=os.environ["SUB"]
    def need(ok,msg):
        if not ok:raise SystemExit("BLOCKED "+msg)
    def az(args,optional=False):
        p=subprocess.run(["az",*args,"--only-show-errors","-o","json"],capture_output=True,text=True,timeout=40)
        if p.returncode:
            if optional:return None
            raise SystemExit("BLOCKED Azure read failed")
        try:return json.loads(p.stdout)
        except ValueError:
            if optional:return None
            raise SystemExit("BLOCKED Azure read response")
    a=az(["account","show"])
    need(sub=="693b87c2-606b-4cd5-8ebb-3b8f36a1a9ad" and a.get("id")==sub and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","subscription")
    base="/subscriptions/"+sub
    rg=base+"/resourceGroups/mkety-shared-prod-rg"
    env=base+"/resourceGroups/mkety-ai-gpu-rg/providers/Microsoft.App/managedEnvironments/mkety-ltx-isolated-env"
    cpu=rg+"/providers/Microsoft.App/jobs/mkety-ltx-mount-probe"
    gpu=rg+"/providers/Microsoft.App/jobs/mkety-ltx-synthetic-a100-v1"
    acr=rg+"/providers/Microsoft.ContainerRegistry/registries/mketyprodacr"
    def get(path,api="2026-03-02-preview",optional=False):
        need(path.startswith(base+"/"),"unexpected ARM scope")
        return az(["rest","--method","get","--url","https://management.azure.com"+path+"?api-version="+api,"--subscription",sub],optional)
    def p(d):return d.get("properties",{})
    def ph(c):return hashlib.sha256(json.dumps({"command":c.get("command") or [],"args":c.get("args") or []},sort_keys=True,separators=(",",":")).encode()).hexdigest()
    def main(d):
        c=p(d).get("template",{}).get("containers",[])
        need(len(c)==1,"container count")
        return c[0]
    def history(path,n,success):
        h=get(path+"/executions","2026-01-01");rows=h.get("value",[])
        statuses=[p(x).get("status") for x in rows]
        need(not h.get("nextLink") and len(rows)==n and statuses.count("Succeeded")==success and all(x in {"Succeeded","Failed","Stopped","Canceled","Cancelled"} for x in statuses),"execution history")
        return rows
    c=get(cpu);g=get(gpu);e=get(env)
    need(ph(main(c))=="bd0269d87eb65e7de59840b32c720d5c843b612ee2aa2f2630dde320c44a8815","fresh CPU main drift")
    ins=p(c).get("template",{}).get("initContainers",[])
    need(len(ins)==1 and ph(ins[0])=="09598231e29ac2041f4bd2951b641b69acc6ddd6a761300e8b7094d2ff984825","fresh CPU init drift")
    ch=history(cpu,6,6);gh=history(gpu,4,1)
    seed=[x for x in ch if x.get("name","").endswith("-nv3yuaw")]
    need(len(seed)==1 and p(seed[0]).get("status")=="Succeeded" and ph(main(seed[0]))==ph(main(c)),"accepted CPU seed mismatch")
    need({x.get("name","").rsplit("/",1)[-1] for x in gh}>={"mkety-ltx-synthetic-a100-v1-"+s for s in ("775mdnz","qi91p66","bbcng8k")},"GPU history drift")
    print("PASS accepted CPU seed and unchanged four terminal GPU executions",flush=True)
    image="mketyprodacr.azurecr.io/studio-ltx-runtime@sha256:fd5ca5f14260ba67a754ca662e847c3b3dfef35254a2e64f02f254f649c6d557"
    cfg=p(g).get("configuration",{});m=cfg.get("manualTriggerConfig",{});r=main(g).get("resources",{})
    need(g.get("id","").lower()==gpu.lower() and p(g).get("provisioningState")=="Succeeded" and (p(g).get("environmentId") or p(g).get("managedEnvironmentId") or "").lower()==env.lower(),"GPU job binding")
    need(ph(main(g))=="e0fdcada6cdc8834235e02233a5a38b92399f2f47614fa29ec3d0324f4f4587f" and main(g).get("image")==image,"GPU payload/image drift")
    need(cfg.get("triggerType")=="Manual" and cfg.get("replicaRetryLimit")==0 and cfg.get("replicaTimeout")==600 and m.get("parallelism")==1 and m.get("replicaCompletionCount")==1,"GPU execution bounds")
    need(r.get("cpu")==24 and r.get("memory")=="220Gi" and r.get("gpu")==1 and not main(g).get("env") and not cfg.get("secrets") and not p(g).get("template",{}).get("initContainers"),"GPU template resources or credential drift")
    print("PASS pinned image, exact previous payload, one 24 CPU/220 GiB/1 GPU replica, 600s timeout, zero retries",flush=True)
    profile=p(g).get("workloadProfileName");profiles=p(e).get("workloadProfiles",[])
    need(p(e).get("provisioningState")=="Succeeded" and p(e).get("vnetConfiguration",{}).get("internal") is True and e.get("location","").lower().replace(" ","")=="westus3","environment health")
    need(len([x for x in profiles if x.get("name")==profile and x.get("workloadProfileType")=="Consumption-GPU-NC24-A100"])==1,"A100 profile mismatch")
    print("PASS existing isolated A100 environment/profile",flush=True)
    t=p(g).get("template",{});v={x["name"]:x for x in t.get("volumes",[])};mounts=main(g).get("volumeMounts",[])
    need(len(v)==3 and len(mounts)==3,"GPU mount count")
    old="mkety-synthetic-a100-20261230-v1"
    actual={(x.get("mountPath"),v[x["volumeName"]].get("storageName"),x.get("subPath","").strip("/")) for x in mounts}
    need(("/approval","ltx-synthetic-approval",old+"/approval") in actual and ("/work","ltx-attempts",old+"/work") in actual and any(x[0]=="/models" and x[1]=="ltx-models" for x in actual) and all(x.get("storageType")=="AzureFile" and not x.get("secrets") for x in v.values()),"GPU mount alias drift")
    ei=(e.get("identity") or {}).get("userAssignedIdentities",{});ident={}
    for alias,account,share,mode in (("ltx-models","mketymodelsprod","models","ReadOnly"),("ltx-synthetic-approval","mketyattemptsprod","attempts","ReadOnly"),("ltx-attempts","mketyattemptsprod","attempts","ReadWrite")):
        f=p(get(env+"/storages/"+alias)).get("azureFile",{})
        need(f.get("accountName")==account and f.get("shareName")==share and f.get("accessMode")==mode and f.get("identity") in ei and not f.get("accountKey") and not f.get("accountKeyVaultProperties"),"storage alias drift")
        ident[alias]=f["identity"]
    need(ident["ltx-attempts"]==ident["ltx-synthetic-approval"] and ident["ltx-models"]!=ident["ltx-attempts"] and len(ei)==2,"environment mount identity drift")
    def exact_role(scope,principal,role):
        d=get(scope+"/providers/Microsoft.Authorization/roleAssignments","2022-04-01",True)
        if not d or d.get("nextLink"):return False
        return any(p(x).get("scope","").lower()==scope.lower() and p(x).get("principalId")==principal and p(x).get("roleDefinitionId","").lower().endswith("/"+role) for x in d.get("value",[]))
    pending=[]
    for alias,account in (("ltx-models","mketymodelsprod"),("ltx-attempts","mketyattemptsprod")):
        scope=rg+"/providers/Microsoft.Storage/storageAccounts/"+account
        s=get(scope,"2025-06-01",True)
        if s is None:pending.append(account+" posture unavailable");continue
        sp=p(s)
        need(sp.get("publicNetworkAccess")=="Disabled" and sp.get("allowSharedKeyAccess") is False,"storage network or key posture")
        pe=sp.get("privateEndpointConnections",[])
        need(any(p(x).get("privateLinkServiceConnectionState",{}).get("status")=="Approved" for x in pe),"storage private endpoint approval")
        if sp.get("azureFilesIdentityBasedAuthentication",{}).get("smbOAuthSettings",{}).get("isSmbOAuthEnabled") is not True:pending.append(account+" SMB OAuth field not confirmed")
        else:print("PASS "+account+" SMB OAuth enabled and private/keyless posture",flush=True)
        principal=ei[ident[alias]].get("principalId")
        if not principal or not exact_role(scope,principal,"a235d3ee-5935-4cfb-8cc5-a3303ad5995e"):pending.append(account+" exact mount role not confirmed")
    ar=get(acr,"2025-11-01",True)
    if ar is None:ar=get(acr,"2023-07-01",True)
    if ar is None:pending.append("registry posture unavailable")
    else:need(ar.get("sku",{}).get("name")=="Basic" and p(ar).get("adminUserEnabled") is False,"registry posture")
    gi=(g.get("identity") or {}).get("userAssignedIdentities",{})
    regs=cfg.get("registries",[]);settings=cfg.get("identitySettings",[])
    need(len(gi)==1 and len(regs)==1 and regs[0].get("server")=="mketyprodacr.azurecr.io" and regs[0].get("identity") in gi and not regs[0].get("passwordSecretRef") and not regs[0].get("username"),"registry identity drift")
    need(len(settings)==1 and settings[0].get("identity") in gi and settings[0].get("lifecycle")=="None","GPU runtime identity lifecycle drift")
    principal=next(iter(gi.values())).get("principalId")
    if not principal or not exact_role(acr,principal,"7f951dda-4ed3-4680-a7ca-43fe172d538d"):pending.append("exact registry AcrPull role not confirmed")
    print("PASS old scoped GPU mounts, separated environment identities and runtime lifecycle None",flush=True)
    def check_quota(doc,label):
        if not doc or doc.get("nextLink"):
            pending.append(label+" quota unavailable");return
        rows=[x for x in doc.get("value",[]) if "a100" in json.dumps(x.get("name",{})).lower() and "consumption" in json.dumps(x.get("name",{})).lower()]
        if len(rows)!=1:
            pending.append(label+" exact consumption A100 quota not identified");return
        x=rows[0]
        need(x.get("currentValue")==0 and isinstance(x.get("limit"),(float,int)) and x["limit"]>=1,label+" A100 not idle or capacity unavailable")
        print("PASS "+label+" A100 usage 0 / "+str(x["limit"]),flush=True)
    check_quota(get(env+"/usages","2025-01-01",True),"environment")
    regional=get(base+"/providers/Microsoft.App/locations/westus3/usages","2026-01-01",True)
    # Consumption A100 quota is environment-scoped, not dedicated regional quota.
    if regional is not None and not regional.get("nextLink"):
        print("INFO regional quota returned; dedicated quota not used for serverless admission",flush=True)
    else:print("INFO regional usage unavailable; not the serverless quota authority",flush=True)
    for kind in ("jobs","containerApps"):
        rows=get(rg+"/providers/Microsoft.App/"+kind,"2026-01-01",True)
        if rows is None or rows.get("nextLink"):
            pending.append(kind+" scoped inventory unavailable");continue
        bound=[x for x in rows.get("value",[]) if (p(x).get("environmentId") or p(x).get("managedEnvironmentId") or "").lower()==env.lower()]
        if kind=="jobs":
            need({cpu.lower(),gpu.lower()}<={x.get("id","").lower() for x in bound},"expected jobs absent from environment inventory")
            for x in bound:
                if x.get("id","").lower() in {cpu.lower(),gpu.lower()}:continue
                h=get(x["id"]+"/executions","2026-01-01",True)
                if not h or h.get("nextLink"):pending.append("other isolated job execution inventory unavailable");continue
                need(all(p(y).get("status") in {"Succeeded","Failed","Stopped","Canceled","Cancelled"} for y in h.get("value",[])),"another isolated job nonterminal")
        else:
            need(not any(p(x).get("workloadProfileName")==profile for x in bound),"unexpected isolated A100 app")
        print("PASS scoped isolated "+kind+" inventory count "+str(len(bound)),flush=True)
    planned=build_candidate(g)
    need(not pending,"one or more live admission checks unavailable: "+", ".join(pending))
    aliases={name:get(env+"/storages/"+name) for name in ("ltx-models","ltx-synthetic-approval","ltx-attempts")}
    fingerprint=snapshot(c,g,e,ch,gh,aliases)
    print("PASS exact fresh GPU candidate and configuration fingerprint",flush=True)
    print("HOLD prior exact billing incomplete; protected owner approval required for one bounded diagnostic",flush=True)
    with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as f:f.write("fingerprint="+fingerprint+"\n")


if __name__=="__main__":
    try:
        mode=os.environ.get("P6_MODE")
        require(mode in {"plan","apply"},"invalid mode")
        if mode=="plan":plan()
        else:apply()
    except (KeyError,TypeError,ValueError,subprocess.TimeoutExpired):
        raise SystemExit("BLOCKED unexpected response shape; no automatic retry") from None
