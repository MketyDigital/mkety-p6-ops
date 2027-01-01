"""Step128 one protected CPU-only inspection of exact terminal v5 attempt.
No GPU mutation/start; no writable storage, model mount, init, or data deletion.
"""
import base64,copy,hashlib,json,os,sys,time,zlib
from pathlib import Path
import step89_cpu as b
import step92_inspect as prior
import step90_gpu as g
from step180_gpu import CPU_MAIN,CPU_INIT,CANDIDATE,REQUEST,REPAIRED
from step183_inspector_preview import build_source
SCOPE="mkety-synthetic-a100-20270101-v5"
EXPECTED_GPU={"mkety-ltx-synthetic-a100-v1-"+x for x in ("28of2l7","bbcng8k","qi91p66","775mdnz","26coree","4r91944","ykiyg5q")}
need=b.need
def state():
    c=b.arm(b.CPU);d=b.arm(b.GPU);e=b.arm(b.ENV)
    b.cpu_guard(c);cfg=b.guard(d,b.GPU)
    cc=b.one(c);dc=b.one(d)
    ins=b.temp(c).get("initContainers",[])
    need(b.ph(cc)==CPU_MAIN and len(ins)==1 and b.ph(ins[0])==CPU_INIT,"accepted CPU seed template")
    need(b.ph(dc)==CANDIDATE and dc.get("image")==REPAIRED and cfg.get("replicaTimeout")==600,"exact eighth GPU template")
    ch=b.history(b.CPU,12,12)
    need({"mkety-ltx-mount-probe-pzh4v8l","mkety-ltx-mount-probe-mov5fmp"}<=ch,"accepted CPU history")
    rows=b.arm(b.GPU+"/executions",b.EXAPI)
    ghrows=rows.get("value",[])
    names={x.get("name","").rsplit("/",1)[-1] for x in ghrows}
    need(not rows.get("nextLink") and len(ghrows)==len(names)==8 and EXPECTED_GPU<names,"exact eighth GPU history")
    previous=[x for x in ghrows if x.get("name","").rsplit("/",1)[-1] in EXPECTED_GPU]
    need(sum(b.prop(x).get("status")=="Succeeded" for x in previous)==1 and sum(b.prop(x).get("status")=="Failed" for x in previous)==6,"prior GPU terminal statuses")
    execution=next(iter(names-EXPECTED_GPU))
    import re
    need(re.fullmatch(r"mkety-ltx-synthetic-a100-v1-[a-z0-9]+",execution) is not None,"new execution name")
    fresh=b.arm(b.GPU+"/executions/"+execution,b.EXAPI)
    status=b.prop(fresh).get("status")
    need(status in ("Failed","Succeeded","Stopped","Canceled","Cancelled") and b.ph(b.one(fresh))==CANDIDATE and b.one(fresh).get("image")==REPAIRED,"exact terminal v5 execution")
    need(any(x.get("name","").rsplit("/",1)[-1]==execution and b.prop(x).get("status")==status and b.ph(b.one(x))==CANDIDATE for x in ghrows),"terminal history binding")
    gh=names
    success=1+int(status=="Succeeded")
    print("EXECUTION "+execution+" "+status+"; inspection only",flush=True)
    cm=b.mounts(c);gm=b.mounts(d)
    need(set(cm)=={"/approval","/work"} and set(gm)=={"/approval","/work","/models"},"mount sets")
    b.alias(cm,"/approval","ltx-synthetic-approval",SCOPE+"/approval")
    b.alias(cm,"/work","ltx-attempts",SCOPE+"/work")
    b.alias(gm,"/approval","ltx-synthetic-approval",SCOPE+"/approval")
    b.alias(gm,"/work","ltx-attempts",SCOPE+"/work")
    ro=b.storage("ltx-synthetic-approval","ReadOnly")
    need(b.prop(e).get("provisioningState")=="Succeeded" and b.prop(e).get("vnetConfiguration",{}).get("internal") is True,"environment")
    usage=b.cli(["rest","--method","get","--url","https://management.azure.com"+b.ENV+"/usages?api-version=2025-01-01","--subscription",b.SUB])
    rows=[x for x in usage.get("value",[]) if "a100" in json.dumps(x.get("name",{})).lower() and "consumption" in json.dumps(x.get("name",{})).lower()]
    need(not usage.get("nextLink") and len(rows)==1 and rows[0].get("currentValue")==0,"A100 not idle")
    need(cc.get("command")==["python3","-u","-c"] and cc.get("resources",{}).get("cpu")==0.5 and cc.get("resources",{}).get("memory")=="1Gi" and not cc.get("resources",{}).get("gpu") and not cc.get("env"),"CPU profile")
    prev=b.arm(b.CPU+"/executions/mkety-ltx-mount-probe-4tmrgya",b.EXAPI)
    need(b.prop(prev).get("status")=="Succeeded" and b.ph(b.one(prev))=="e73fed34d9fc35ee936887ff008553fa99c692adc6df706187a0f9052933a91c" and b.one(prev).get("image")==cc.get("image"),"prior RO inspector image")
    t=copy.deepcopy(b.temp(c));t["initContainers"]=[]
    x=t["containers"][0];x["args"]=[build_source()]
    need(len(x["args"])==1 and len(x["args"][0].encode())<65536,"bounded exact generated inspector payload")
    for m in x["volumeMounts"]:
        need(m["subPath"].strip("/")==SCOPE+m["mountPath"],"fresh mount scope")
        m["volumeName"]="approval"
    t["volumes"]=[v for v in t["volumes"] if v["name"]=="approval"]
    need(len(t["volumes"])==1 and t["volumes"][0].get("storageName")=="ltx-synthetic-approval","RO volume")
    f=b.digest({"cpu":g.job_spec(c),"gpu":g.job_spec(d),"cpuHistory":sorted(ch),"gpuHistory":g.execution_spec(ghrows),"ro":ro,"candidate":t,"request":REQUEST})
    return c,d,ch,gh,t,f,success,g.execution_spec(ghrows)
def verify(d,t):
    b.cpu_guard(d)
    cc=b.one(d)
    need(b.ph(cc)==b.ph(t["containers"][0]) and cc.get("image")==t["containers"][0]["image"] and cc.get("resources",{}).get("cpu")==0.5 and cc.get("resources",{}).get("memory")=="1Gi" and not cc.get("resources",{}).get("gpu") and not cc.get("env") and not b.temp(d).get("initContainers"),"inspection readback")
    cm=b.mounts(d);need(set(cm)=={"/approval","/work"} and len(b.temp(d).get("volumes",[]))==1,"RO volume count")
    for path in cm:b.alias(cm,path,"ltx-synthetic-approval",SCOPE+path)
    need(all(m[0].get("volumeName")=="approval" for m in cm.values()),"same read-only alias")
def main():
    mode=os.environ.get("P6_MODE");need(mode in ("plan","apply"),"mode")
    a=b.cli(["account","show"]);need(a.get("id")==b.SUB and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","account")
    b.TOKEN=b.cli(["account","get-access-token","--subscription",b.SUB,"--resource","https://management.azure.com/"]).get("accessToken","")
    need(bool(b.TOKEN),"token")
    c,d,ch,gh,t,f,success,gs=state()
    print("PASS exact terminal eighth GPU and twelve CPU histories; idle A100",flush=True)
    print("PLAN independent CPU inspection SHA256 "+b.ph(t["containers"][0]),flush=True)
    print("PASS both v5 mounts read-only, no initializer or GPU; no dispatch in plan",flush=True)
    if mode=="plan":
        with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as out:out.write("fingerprint="+f+"\n")
        return
    need(os.environ.get("GITHUB_EVENT_NAME")=="workflow_dispatch" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1" and os.environ.get("P6_PLAN_FINGERPRINT")==f,"approved first-attempt fingerprint")
    prior.patch_inspection(t)
    for _ in range(30):
        current=b.arm(b.CPU);st=b.prop(current).get("provisioningState")
        need(st not in ("Failed","Canceled"),"CPU update failed")
        if st=="Succeeded" and b.ph(b.one(current))==b.ph(t["containers"][0]):break
        time.sleep(3)
    else:raise SystemExit("BLOCKED CPU readback unavailable; no retry")
    verify(current,t)
    need(b.prop(current).get("configuration")==b.prop(c).get("configuration") and b.arm(b.GPU)==d and b.history(b.CPU,12,12)==ch and b.history(b.GPU,8,success)==gh and g.execution_spec(b.arm(b.GPU+"/executions",b.EXAPI).get("value",[]))==gs,"configuration/history drift")
    print("PASS exact read-only CPU template; one CPU start",flush=True)
    b.arm(b.CPU+"/start",b.EXAPI,method="POST")
    print("PASS inspection CPU start returned; never repeat; no GPU start",flush=True)
if __name__=="__main__":
    try:main()
    except (KeyError,TypeError,ValueError):raise SystemExit("BLOCKED unexpected state; no automatic retry") from None
