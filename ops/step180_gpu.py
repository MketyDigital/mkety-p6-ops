"""One protected, bounded synthetic diagnostic on the existing A100 job.
No creation, deletion, role change, retry, customer request, or production release.
"""
import copy,os,re,subprocess,sys,time
import step90_gpu as g
import step89_cpu as b
from step176_gpu_preview import preview as inspect_preview,IMAGE as REPAIRED
from step175_seed import OLD,NEW
PREVIOUS="455b01d0180649d0e1ada02f457cdcbdf6fa015b7bc2ae87835e7c4c3a16b9cd"
CPU_MAIN="492f23e4d7e0d9d86cbc38aecbc195544ea97a3e46016b7fd87e2a3ddbaa8e03"
CPU_INIT="4b8175a3e8abdf65a60ea39d2b03e79d320ec20344a1545f57f30a73aff91e32"
CANDIDATE="c6afc300678c17c6046a5828ee867c2a64aa2c7ac17d1a0aecba498d7c39ba50"
REQUEST="b1bc609bb1edf3115a49b3c8c005b097b13cce4ae8de46f01422bba77cf2ff3e"
need=g.require
def name(x):return x.get("name","").rsplit("/",1)[-1]
def live(expected):
    c=g.arm_get(g.CPU);d=g.arm_get(g.GPU);e=g.arm_get(g.ENV)
    b.cpu_guard(c);cfg=b.guard(d,g.GPU)
    cc=g.container(c);dc=g.container(d)
    need(g.payload(cc)==CPU_MAIN and len(g.template(c).get("initContainers",[]))==1 and g.payload(g.template(c)["initContainers"][0])==CPU_INIT,"CPU seed payload")
    need(cc.get("resources",{}).get("cpu")==0.5 and cc.get("resources",{}).get("memory")=="1Gi" and not cc.get("resources",{}).get("gpu") and not cc.get("env"),"CPU resource drift")
    cm=b.mounts(c)
    need(set(cm)=={"/approval","/work"},"CPU scope")
    b.alias(cm,"/approval","ltx-synthetic-approval",NEW+"/approval")
    b.alias(cm,"/work","ltx-attempts",NEW+"/work")
    ch=g.hist(g.CPU,12,12);gh=g.hist(g.GPU,7,1)
    seed=[x for x in ch if name(x)=="mkety-ltx-mount-probe-pzh4v8l"]
    need(len(seed)==1 and g.payload(g.container(seed[0]))==CPU_MAIN,"exact twelfth CPU execution")
    need({name(x) for x in gh}=={"mkety-ltx-synthetic-a100-v1-"+z for z in ("775mdnz","qi91p66","bbcng8k","28of2l7","26coree","4r91944","ykiyg5q")},"prior GPU history")
    need(g.payload(dc)==expected and dc.get("image")==(g.IMAGE if expected==PREVIOUS else REPAIRED) and dc.get("command")==["python","-u","-c"],"GPU payload/image")
    r=dc.get("resources",{});need(r.get("cpu")==24 and r.get("memory")=="220Gi" and r.get("gpu")==1 and not dc.get("env") and not cfg.get("secrets") and not g.template(d).get("initContainers") and cfg.get("replicaTimeout")==600,"GPU bounds")
    ids=(d.get("identity") or {}).get("userAssignedIdentities",{});regs=cfg.get("registries",[]);settings=cfg.get("identitySettings",[])
    need(len(ids)==1 and len(regs)==1 and regs[0].get("server")=="mketyprodacr.azurecr.io" and regs[0].get("identity") in ids and not regs[0].get("passwordSecretRef") and not regs[0].get("username") and len(settings)==1 and settings[0].get("identity") in ids and settings[0].get("lifecycle")=="None","GPU identity")
    ep=g.prop(e)
    need(ep.get("provisioningState")=="Succeeded" and ep.get("vnetConfiguration",{}).get("internal") is True and e.get("location","").lower().replace(" ","")=="westus3","environment")
    profile=g.prop(d).get("workloadProfileName")
    need(sum(x.get("name")==profile and x.get("workloadProfileType")=="Consumption-GPU-NC24-A100" for x in ep.get("workloadProfiles",[]))==1,"A100 profile")
    aliases={k:g.arm_get(g.ENV+"/storages/"+k) for k in g.ALIASES}
    ei=(e.get("identity") or {}).get("userAssignedIdentities",{});mi={}
    for k,a,sh,mode in (("ltx-models","mketymodelsprod","models","ReadOnly"),("ltx-synthetic-approval","mketyattemptsprod","attempts","ReadOnly"),("ltx-attempts","mketyattemptsprod","attempts","ReadWrite")):
        f=g.prop(aliases[k]).get("azureFile",{})
        need(f.get("accountName")==a and f.get("shareName")==sh and f.get("accessMode")==mode and f.get("identity") in ei and not f.get("accountKey") and not f.get("accountKeyVaultProperties"),"storage alias")
        mi[k]=f["identity"]
    need(len(ei)==2 and mi["ltx-synthetic-approval"]==mi["ltx-attempts"] and mi["ltx-models"]!=mi["ltx-attempts"],"mount identity separation")
    gm=b.mounts(d);scope=OLD if expected==PREVIOUS else NEW
    need(set(gm)=={"/approval","/work","/models"} and len(g.template(d).get("volumes",[]))==3,"GPU mounts")
    b.alias(gm,"/approval","ltx-synthetic-approval",scope+"/approval")
    b.alias(gm,"/work","ltx-attempts",scope+"/work")
    mv=gm["/models"][1]
    need(mv.get("storageType")=="AzureFile" and mv.get("storageName")=="ltx-models" and not mv.get("secrets"),"model mount")
    q=g.arm_get(g.ENV+"/usages","2025-01-01")
    import json
    rr=[x for x in q.get("value",[]) if "a100" in json.dumps(x.get("name",{})).lower() and "consumption" in json.dumps(x.get("name",{})).lower()]
    need(not q.get("nextLink") and len(rr)==1 and rr[0].get("currentValue")==0 and isinstance(rr[0].get("limit"),(int,float)) and rr[0]["limit"]>=1,"A100 idle")
    return c,d,e,ch,gh,aliases
def build(d):
    t=inspect_preview(d,REQUEST)
    need(g.payload(t["containers"][0])==CANDIDATE and g.digest(t)=="a693ab52d39f1537519c8ed1fa1789fb9acd6b759bdf939b319313530f4217fc","exact reviewed candidate")
    return t
def fingerprint(s,t):
    return g.digest({"snapshot":g.snapshot(*s),"candidate":t,"request":REQUEST,"historicalBilling":"incomplete"})
def main():
    mode=os.environ.get("P6_MODE");need(mode in ("plan","apply"),"mode")
    a=g.cli(["account","show"])
    need(a.get("id")==g.SUB and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","account")
    if mode=="plan":
        # Complete read-only admission, including exact seed log proof,
        # private storage/RBAC and scoped job inventory; no write identity.
        p=subprocess.run([sys.executable,"-B","ops/step180_admission.py"],timeout=300)
        need(p.returncode==0,"full read-only admission failed")
    s=live(PREVIOUS);c,d,e,ch,gh,aliases=s;t=build(d);f=fingerprint(s,t)
    print("PASS exact instrumented candidate, fresh CPU seed, unchanged seven GPU executions and idle A100",flush=True)
    if mode=="plan":
        print("HOLD exact historical allocated-GPU billing incomplete; separate explicit owner approval required",flush=True)
        with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as out:out.write("fingerprint="+f+"\n")
        return
    need(os.environ.get("GITHUB_EVENT_NAME")=="workflow_dispatch" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1" and os.environ.get("P6_DIAGNOSTIC_APPROVAL")=="ONE-V5-A100-BILLING-INCOMPLETE" and os.environ.get("P6_PLAN_FINGERPRINT")==f,"approved first-attempt plan fingerprint")
    g.TOKEN=g.cli(["account","get-access-token","--resource","https://management.azure.com/","--subscription",g.SUB]).get("accessToken","")
    need(bool(g.TOKEN),"writer token")
    # Exactly one patch. Ambiguous responses must be inspected, never retried.
    g.mutation(g.GPU,"PATCH",{"properties":{"template":t}})
    for _ in range(30):
        d2=g.arm_get(g.GPU);st=g.prop(d2).get("provisioningState")
        need(st not in ("Failed","Canceled"),"GPU update failed; no start")
        if st=="Succeeded" and g.payload(g.container(d2))==CANDIDATE and g.container(d2).get("image")==REPAIRED:break
        time.sleep(3)
    else:raise SystemExit("BLOCKED GPU readback unavailable; no start")
    c2,d2,e2,ch2,gh2,aliases2=live(CANDIDATE)
    need(g.job_spec(c2)==g.job_spec(c) and g.execution_spec(ch2)==g.execution_spec(ch) and g.execution_spec(gh2)==g.execution_spec(gh),"CPU/history drift")
    need(g.job_spec(d2,False)==g.job_spec(d,False) and g.template(d2)==t and g.env_spec(e2,aliases2)==g.env_spec(e,aliases),"exact GPU/environment readback")
    print("PASS exact instrumented GPU readback and idle quota; one start only",flush=True)
    g.mutation(g.GPU+"/start","POST")
    print("PASS one instrumented A100 start returned; never repeat apply",flush=True)
if __name__=="__main__":
    try:main()
    except (KeyError,TypeError,ValueError,subprocess.TimeoutExpired):raise SystemExit("BLOCKED unexpected state; no retry") from None
