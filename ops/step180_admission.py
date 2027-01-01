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
need(ph(main(c))=="492f23e4d7e0d9d86cbc38aecbc195544ea97a3e46016b7fd87e2a3ddbaa8e03","fresh CPU main drift")
ins=p(c).get("template",{}).get("initContainers",[])
need(len(ins)==1 and ph(ins[0])=="4b8175a3e8abdf65a60ea39d2b03e79d320ec20344a1545f57f30a73aff91e32","fresh CPU init drift")
ch=history(cpu,12,12);gh=history(gpu,7,1)
seed=[x for x in ch if x.get("name","").rsplit("/",1)[-1]=="mkety-ltx-mount-probe-pzh4v8l"]
need(len(seed)==1 and p(seed[0]).get("status")=="Succeeded" and ph(main(seed[0]))==ph(main(c)),"accepted CPU seed mismatch")
need({x.get("name","").rsplit("/",1)[-1] for x in gh}=={"mkety-ltx-synthetic-a100-v1-"+s for s in ("775mdnz","qi91p66","bbcng8k","28of2l7","26coree","4r91944","ykiyg5q")},"GPU history drift")
print("PASS accepted CPU seed and unchanged seven terminal GPU executions",flush=True)
image="mketyprodacr.azurecr.io/studio-ltx-runtime@sha256:fd5ca5f14260ba67a754ca662e847c3b3dfef35254a2e64f02f254f649c6d557"
cfg=p(g).get("configuration",{});m=cfg.get("manualTriggerConfig",{});r=main(g).get("resources",{})
need(g.get("id","").lower()==gpu.lower() and p(g).get("provisioningState")=="Succeeded" and (p(g).get("environmentId") or p(g).get("managedEnvironmentId") or "").lower()==env.lower(),"GPU job binding")
need(ph(main(g))=="455b01d0180649d0e1ada02f457cdcbdf6fa015b7bc2ae87835e7c4c3a16b9cd" and main(g).get("image")==image,"GPU payload/image drift")
need(cfg.get("triggerType")=="Manual" and cfg.get("replicaRetryLimit")==0 and cfg.get("replicaTimeout")==600 and m.get("parallelism")==1 and m.get("replicaCompletionCount")==1,"GPU execution bounds")
need(r.get("cpu")==24 and r.get("memory")=="220Gi" and r.get("gpu")==1 and not main(g).get("env") and not cfg.get("secrets") and not p(g).get("template",{}).get("initContainers"),"GPU template resources or credential drift")
print("PASS pinned image, exact previous payload, one 24 CPU/220 GiB/1 GPU replica, 600s timeout, zero retries",flush=True)
profile=p(g).get("workloadProfileName");profiles=p(e).get("workloadProfiles",[])
need(p(e).get("provisioningState")=="Succeeded" and p(e).get("vnetConfiguration",{}).get("internal") is True and e.get("location","").lower().replace(" ","")=="westus3","environment health")
need(len([x for x in profiles if x.get("name")==profile and x.get("workloadProfileType")=="Consumption-GPU-NC24-A100"])==1,"A100 profile mismatch")
print("PASS existing isolated A100 environment/profile",flush=True)
t=p(g).get("template",{});v={x["name"]:x for x in t.get("volumes",[])};mounts=main(g).get("volumeMounts",[])
need(len(v)==3 and len(mounts)==3,"GPU mount count")
old="mkety-synthetic-a100-20261231-v4"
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
# Reverify the exact accepted CPU seed's two linked markers.
import urllib.request,urllib.error,sys
from datetime import datetime,timedelta,timezone
seedrow=seed[0];st=datetime.fromisoformat(p(seedrow)["startTime"].replace("Z","+00:00"));en=datetime.fromisoformat(p(seedrow)["endTime"].replace("Z","+00:00"))
need(st>=datetime.fromisoformat("2027-01-01T03:32:35+00:00") and 0<(en-st).total_seconds()<=300,"seed window")
token=az(["account","get-access-token","--resource","https://api.loganalytics.io","--subscription",sub]).get("accessToken")
need(isinstance(token,str) and bool(token),"log token")
execution=seedrow.get("name","").rsplit("/",1)[-1]
need(re.fullmatch(r"mkety-ltx-mount-probe-[a-z0-9]+",execution) is not None,"exact seed name")
query="ContainerAppConsoleLogs | where TimeGenerated between (datetime("+ (st-timedelta(minutes=5)).isoformat()+") .. datetime("+(en+timedelta(minutes=20)).isoformat()+")) | extend Metadata=tostring(pack_all()) | where Metadata matches regex @'(^|[^a-zA-Z0-9-])"+execution+"($|[^a-zA-Z0-9]|-)' | extend Message=tostring(column_ifexists('Log',column_ifexists('Log_s',''))) | summarize Linked=count(), Init=countif(Message == 'PASS FRESH SYNTHETIC NAMESPACE CREATED'), Main=countif(Message == 'PASS SYNTHETIC APPROVAL READONLY AND EMPTY SCOPED WORK mkety-synthetic-a100-20270101-v5')"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
req=urllib.request.Request("https://api.loganalytics.azure.com/v1"+env+"/query",method="POST",headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"},data=json.dumps({"query":query}).encode())
try:
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=40) as response:
        raw=response.read(1000001);need(len(raw)<=1000000,"log response bound");logs=json.loads(raw)
except (OSError,ValueError):raise SystemExit("BLOCKED seed evidence query unavailable") from None
tables=logs.get("tables",[])
need(not logs.get("error") and len(tables)==1 and [x.get("name") for x in tables[0].get("columns",[])]==["Linked","Init","Main"] and tables[0].get("rows")==[[2,1,1]],"exact seed evidence unavailable")
print("PASS exact linked v5 seed creation and empty work evidence",flush=True)
sys.path.insert(0,"ops")
from step176_gpu_preview import preview,IMAGE
from step90_gpu import digest
src=preview(g,"b1bc609bb1edf3115a49b3c8c005b097b13cce4ae8de46f01422bba77cf2ff3e")
need(ph(src["containers"][0])=="c6afc300678c17c6046a5828ee867c2a64aa2c7ac17d1a0aecba498d7c39ba50" and digest(src)=="a693ab52d39f1537519c8ed1fa1789fb9acd6b759bdf939b319313530f4217fc","exact v5 candidate")
# Reconfirm immutable candidate and tag identity using existing scoped registry reader.
import step142_command_audit as ra
login=ra.az(["acr","login","--name","mketyprodacr","--subscription",sub,"--expose-token"])
need(login and login.get("loginServer")==ra.REG and isinstance(login.get("accessToken"),str),"registry pull authentication")
import urllib.parse
form=urllib.parse.urlencode({"grant_type":"refresh_token","service":ra.REG,"scope":"repository:"+ra.REPO+":pull","refresh_token":login["accessToken"]}).encode()
raw=ra.request("https://"+ra.REG+"/oauth2/token",method="POST",data=form)
need(raw is not None,"registry scoped token")
tkn=json.loads(raw).get("access_token");need(isinstance(tkn,str) and bool(tkn),"registry token")
raw=ra.request("https://"+ra.REG+"/v2/"+ra.REPO+"/manifests/p6-requests-2342-fd5ca5f-v5",token=tkn,accept="application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json")
need(raw is not None and ra.sha(raw)==IMAGE.rsplit("@",1)[1],"accepted candidate tag digest")
print("PASS compiled v5 candidate and exact accepted repaired manifest",flush=True)
# Aggregate cost visibility is not an execution-level meter receipt.
# No subscription billing values are printed to the public repository.
body={"type":"ActualCost","timeframe":"Custom","timePeriod":{"from":"2026-12-30T00:00:00Z","to":datetime.now(timezone.utc).isoformat()},"dataset":{"granularity":"Daily","aggregation":{"totalCost":{"name":"PreTaxCost","function":"Sum"}},"filter":{"dimensions":{"name":"ResourceId","operator":"In","values":[gpu]}}}}
cost=az(["rest","--method","post","--url","https://management.azure.com"+rg+"/providers/Microsoft.CostManagement/query?api-version=2025-03-01","--subscription",sub,"--body",json.dumps(body)],True)
print("COST exact-job aggregate query "+("available (not exact execution meter)" if cost is not None else "unavailable to auditor"),flush=True)
for x in pending:print("PENDING "+x,flush=True)
print("HOLD exact prior GPU allocation charges unresolved; no paid admission or dispatch in this workflow",flush=True)
if pending:raise SystemExit("BLOCKED one or more live admission checks unavailable")
print("PASS read-only configuration audit; separate cost/security admission remains required",flush=True)
