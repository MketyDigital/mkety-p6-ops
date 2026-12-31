"""Read-only repair admission and exact source manifest check. No build."""
import json,os,urllib.parse,hashlib,re
import step90_gpu as g
import step104_cpu_preview as p
import step142_command_audit as a
TAG="p6-requests-2342-fd5ca5f-v1"
need=g.require
def state():
    acct=g.cli(["account","show"])
    need(acct.get("id")==g.SUB==os.environ["SUB"] and acct.get("tenantId")==os.environ["TENANT"] and acct.get("state")=="Enabled","approved subscription")
    cpu=g.arm_get(g.CPU);gpu=g.arm_get(g.GPU);loader=p.get(p.PROBE)
    need(g.container(gpu).get("image")==g.IMAGE and g.payload(g.container(gpu))=="455b01d0180649d0e1ada02f457cdcbdf6fa015b7bc2ae87835e7c4c3a16b9cd" and g.payload(g.container(cpu))=="5593999334555789721d4bbd8c5dd533ab19ecf5d336f49ea6c9ff219e0da228" and g.payload(g.container(loader))==p.PROBE_SHA,"original job state")
    ch=g.hist(g.CPU,11,11);gh=g.hist(g.GPU,7,1)
    h=p.get(p.PROBE+"/executions",g.EXAPI);lh=h.get("value",[])
    need(not h.get("nextLink") and len(lh)==13 and all(g.prop(x).get("status") in ("Succeeded","Failed","Stopped","Canceled","Cancelled") for x in lh),"loader history")
    need(sum(x.get("name","").endswith("-wk0bo9s") and g.prop(x).get("status")=="Succeeded" for x in lh)==1,"exact completed marking probe")
    q=g.arm_get(g.ENV+"/usages","2025-01-01");rr=[x for x in q.get("value",[]) if "a100" in json.dumps(x.get("name",{})).lower() and "consumption" in json.dumps(x.get("name",{})).lower()]
    need(not q.get("nextLink") and len(rr)==1 and rr[0].get("currentValue")==0,"idle A100")
    reg=a.get(g.RG+"/providers/Microsoft.ContainerRegistry/registries/mketyprodacr","2025-11-01") or a.get(g.RG+"/providers/Microsoft.ContainerRegistry/registries/mketyprodacr","2023-07-01")
    need(reg and reg.get("sku",{}).get("name")=="Basic" and g.prop(reg).get("loginServer")==a.REG and g.prop(reg).get("adminUserEnabled") is False and g.prop(reg).get("provisioningState")=="Succeeded","existing Basic registry")
    login=a.az(["acr","login","--name","mketyprodacr","--subscription",g.SUB,"--expose-token"])
    need(login and login.get("loginServer")==a.REG and isinstance(login.get("accessToken"),str),"existing registry auth")
    form=urllib.parse.urlencode({"grant_type":"refresh_token","service":a.REG,"scope":"repository:"+a.REPO+":pull","refresh_token":login["accessToken"]}).encode()
    raw=a.request("https://"+a.REG+"/oauth2/token",method="POST",data=form);need(raw is not None,"registry pull token")
    token=json.loads(raw).get("access_token");need(isinstance(token,str) and bool(token),"registry token")
    accept="application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json"
    raw=a.request("https://"+a.REG+"/v2/"+a.REPO+"/manifests/"+a.DIGEST,token=token,accept=accept)
    need(raw is not None and a.sha(raw)==a.DIGEST,"exact rollback manifest")
    manifest=json.loads(raw);layers=manifest.get("layers",[]);config=manifest.get("config",{})
    need(len(layers)==23 and all(a.valid_digest(x.get("digest")) for x in layers) and a.valid_digest(config.get("digest")) and type(config.get("size")) is int and 0<config["size"]<=262144,"manifest schema")
    raw=a.request("https://"+a.REG+"/v2/"+a.REPO+"/blobs/"+config["digest"],token=token,limit=config["size"],blob=True)
    need(raw is not None and a.sha(raw)==config["digest"],"base config digest")
    cfg=json.loads(raw);need(cfg.get("architecture")=="amd64" and cfg.get("os")=="linux" and cfg.get("config",{}).get("User")=="10001:10001","base OS/UID")
    tags=a.az(["acr","repository","show-tags","--name","mketyprodacr","--repository",a.REPO,"--subscription",g.SUB])
    need(isinstance(tags,list) and len(tags)<=1000 and all(isinstance(x,str) for x in tags) and TAG not in tags,"candidate tag absent")
    runs=a.az(["acr","task","list-runs","--registry","mketyprodacr","--subscription",g.SUB,"--top","100"])
    need(isinstance(runs,list) and 0<len(runs)<100,"ACR run history available")
    statuses={"Succeeded","Failed","Canceled","Cancelled","Error","Timeout"}
    need(all(x.get("status") in statuses and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",x.get("runId","")) for x in runs),"no active ACR build")
    need(any(x.get("runId")=="dsa" and x.get("status")=="Succeeded" for x in runs),"accepted prior ACR run")
    usage=a.az(["acr","show-usage","--name","mketyprodacr","--subscription",g.SUB])
    need(isinstance(usage,dict) and isinstance(usage.get("value"),list),"registry usage available")
    storage=[x for x in usage["value"] if x.get("name")=="Size"]
    need(len(storage)==1 and type(storage[0].get("currentValue")) is int and type(storage[0].get("limit")) is int,"registry storage usage shape")
    used,limit=storage[0]["currentValue"],storage[0]["limit"]
    need(0<=used<limit and limit-used>=64*1024*1024,"included registry capacity")
    print("PASS original seven GPU, eleven mount CPU and thirteen loader histories, idle A100",flush=True)
    print("PASS exact rollback image manifest/config; Basic registry admin disabled and candidate tag absent",flush=True)
    print("REGISTRY terminal build count "+str(len(runs))+" included storage used "+str(used)+" limit "+str(limit),flush=True)
    print("PLAN one CPU-only ACR quick build; candidate tag "+TAG+"; requested timeout 900s; no deployment",flush=True)
    print("HOLD no build submitted; actual ACR spend and BuildKit support not established",flush=True)
    return g.digest({"jobs":[g.job_spec(x) for x in (cpu,gpu,loader)],"histories":[g.execution_spec(x) for x in (ch,gh,lh)],"registry":reg.get("id"),"base":a.DIGEST,"config":config["digest"],"tags":sorted(tags),"runs":sorted((x["runId"],x["status"]) for x in runs),"tag":TAG})
if __name__=="__main__":
    try:state()
    except (ValueError,TypeError,KeyError):raise SystemExit("BLOCKED unexpected registry preflight shape") from None
