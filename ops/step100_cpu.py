"""Step100 one protected CPU-only inspection of exact failed v3 attempt.
No GPU mutation/start; no writable storage, model mount, init, or data deletion.
"""
import base64,copy,hashlib,json,os,sys,time,zlib
from pathlib import Path
import step89_cpu as b
import step92_inspect as prior
import step90_gpu as g
from step98_gpu import CPU_MAIN,CPU_INIT,CANDIDATE,REQUEST
SCOPE="mkety-synthetic-a100-20261231-v3"
FAILED="mkety-ltx-synthetic-a100-v1-4r91944"
EXPECTED_GPU={FAILED}|{"mkety-ltx-synthetic-a100-v1-"+x for x in ("28of2l7","bbcng8k","qi91p66","775mdnz","26coree")}
need=b.need
def build_source():
    modules=[]
    for name in ("step94_diagnostic","step100_inspect"):
        data=Path(__file__).with_name(name+".py").read_bytes()
        need(0<len(data)<65536,"module source bound")
        compile(data,name,"exec")
        modules.append((name,hashlib.sha256(data).hexdigest(),base64.b64encode(zlib.compress(data,9)).decode("ascii")))
    # Only checked-in diagnostic modules, loaded in memory after UID drop.
    # No network access, external source fetch or filesystem writes.
    source="""import os,sys,types,base64,zlib,hashlib,json,stat
from pathlib import Path
try:
    if os.geteuid()==0:
        os.setgroups([]);os.setgid(10001);os.setuid(10001)
    assert os.geteuid()==10001
    rows=Path('/proc/self/mountinfo').read_text().splitlines()
    for p in ('/approval','/work'):
        assert sum(len(x.split())>4 and x.split()[4]==p for x in rows)==1
        assert os.statvfs(p).f_flag & os.ST_RDONLY
        assert Path(p).is_dir() and not Path(p).is_symlink()
    modules="""+repr(modules)+"""
    for name,digest,data in modules:
        assert name not in sys.modules
        raw=zlib.decompress(base64.b64decode(data,validate=True))
        assert 0<len(raw)<65536 and hashlib.sha256(raw).hexdigest()==digest
        m=types.ModuleType(name);m.__file__='<synthetic-inspection-'+name+'>'
        sys.modules[name]=m;exec(compile(raw,m.__file__,'exec'),vars(m))
    # Print fixed inventory presence separately, so malformed evidence does
    # not hide the fact that a known artifact exists. No arbitrary filenames.
    i=sys.modules['step100_inspect']
    fd=i.open_dir('/work')
    try:
        names=os.listdir(fd);assert len(names)<=100
        inventory={'count':len(names),'unknown':len(set(names)-i.KNOWN),'known':sorted(set(names)&i.KNOWN)}
        print('SYNTHETIC INSPECTION INVENTORY '+json.dumps(inventory,separators=(',',':'),sort_keys=True),flush=True)
    finally:os.close(fd)
    i.main()
except BaseException as exc:
    # Only a fixed error class, not an exception message or traceback.
    classes={'DiagnosticFailure','OSError','FileNotFoundError','PermissionError','AssertionError','ValueError','TypeError','KeyError','ImportError','ModuleNotFoundError','JSONDecodeError'}
    label=type(exc).__name__
    print('BLOCKED INDEPENDENT INSPECTION '+(label if label in classes else 'other'),flush=True)
    raise SystemExit(1) from None
"""
    compile(source,"step100-cpu-inspection","exec")
    need(len(source.encode())<65536,"CPU argument bound")
    return source
def state():
    c=b.arm(b.CPU);d=b.arm(b.GPU);e=b.arm(b.ENV)
    b.cpu_guard(c);cfg=b.guard(d,b.GPU)
    cc=b.one(c);dc=b.one(d)
    ins=b.temp(c).get("initContainers",[])
    need(b.ph(cc)==CPU_MAIN and len(ins)==1 and b.ph(ins[0])==CPU_INIT,"accepted CPU seed template")
    need(b.ph(dc)==CANDIDATE and dc.get("image")==b.IMAGE and cfg.get("replicaTimeout")==600,"exact sixth GPU template")
    ch=b.history(b.CPU,8,8);gh=b.history(b.GPU,6,1)
    need(gh==EXPECTED_GPU and {"mkety-ltx-mount-probe-yihawk7","mkety-ltx-mount-probe-4tmrgya"}<=ch,"history identities")
    fresh=b.arm(b.GPU+"/executions/"+FAILED,b.EXAPI)
    need(b.prop(fresh).get("status")=="Failed" and b.ph(b.one(fresh))==CANDIDATE and b.one(fresh).get("image")==b.IMAGE,"exact failed execution")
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
    for m in x["volumeMounts"]:
        need(m["subPath"].strip("/")==SCOPE+m["mountPath"],"fresh mount scope")
        m["volumeName"]="approval"
    t["volumes"]=[v for v in t["volumes"] if v["name"]=="approval"]
    need(len(t["volumes"])==1 and t["volumes"][0].get("storageName")=="ltx-synthetic-approval","RO volume")
    f=b.digest({"cpu":g.job_spec(c),"gpu":g.job_spec(d),"cpuHistory":sorted(ch),"gpuHistory":sorted(gh),"ro":ro,"candidate":t,"request":REQUEST})
    return c,d,ch,gh,t,f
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
    c,d,ch,gh,t,f=state()
    print("PASS exact failed sixth GPU and eight CPU histories; idle A100",flush=True)
    print("PLAN independent CPU inspection SHA256 "+b.ph(t["containers"][0]),flush=True)
    print("PASS both v3 mounts read-only, no initializer or GPU; no dispatch in plan",flush=True)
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
    need(b.prop(current).get("configuration")==b.prop(c).get("configuration") and b.arm(b.GPU)==d and b.history(b.CPU,8,8)==ch and b.history(b.GPU,6,1)==gh,"configuration/history drift")
    print("PASS exact read-only CPU template; one CPU start",flush=True)
    b.arm(b.CPU+"/start",b.EXAPI,method="POST")
    print("PASS inspection CPU start returned; never repeat; no GPU start",flush=True)
if __name__=="__main__":
    try:main()
    except (KeyError,TypeError,ValueError):raise SystemExit("BLOCKED unexpected state; no automatic retry") from None
