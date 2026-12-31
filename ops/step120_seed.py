"""Step120: prepare one new synthetic namespace using existing CPU job only.
No GPU mutation or dispatch; protected first-attempt apply and exact readback.
"""
import copy,hashlib,json,os,re,sys,time
import step89_cpu as b
import step90_gpu as g
OLD="mkety-synthetic-a100-20261231-v3"
NEW="mkety-synthetic-a100-20261231-v4"
INSPECT="e5bee9f9a14c64987b64fcd4cdb0d6a176c6ebb8eee05365934c8729eb0b23d9"
FIXTURE="d3f9c90266af55d5b80b8a2498f89181742905b258ca62e4fb69a83ae9eed865"
need=b.need
def initializer(scope):
    key=hashlib.sha256(scope.encode()).hexdigest()
    approval=json.dumps({"schema":"mkety-ltx-synthetic-benchmark-v1","inventorySha256":"cbca52508b05b95fe99fefa0af51e891c45319b7952acdcd12491490ab7a971a","attemptKey":"capability:"+key,"allowSyntheticA100":True},separators=(",",":"))
    return """import os,stat
from pathlib import Path
if os.geteuid()==0:
    os.setgroups([]); os.setgid(10001); os.setuid(10001)
assert os.geteuid()==10001
root=Path('/seed')
assert root.is_dir() and not root.is_symlink()
assert sum(row.split()[4]=='/seed' for row in Path('/proc/self/mountinfo').read_text().splitlines())==1
assert not (os.statvfs(root).f_flag & os.ST_RDONLY)
assert not any(Path(p).exists() for p in ('/approval','/work','/attempts','/models'))
scope=root / '"""+scope+"""'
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
def change_scope(source):
    oldkey=hashlib.sha256(OLD.encode()).hexdigest()
    newkey=hashlib.sha256(NEW.encode()).hexdigest()
    need(OLD in source and oldkey in source,"seed scope binding")
    updated=source.replace(OLD,NEW).replace(oldkey,newkey)
    need(updated.replace(NEW,OLD).replace(newkey,oldkey)==source,"seed scope reversibility")
    return updated
def payload(source):
    return b.ph({"command":["python3","-u","-c"],"args":[source]})
def state():
    cpu=b.arm(b.CPU);gpu=b.arm(b.GPU);env=b.arm(b.ENV)
    b.cpu_guard(cpu);cfg=b.guard(gpu,b.GPU)
    cc=b.one(cpu);gc=b.one(gpu)
    need(b.ph(cc)==INSPECT and not b.temp(cpu).get("initContainers") and b.ph(gc)=="5a3ff17656fe971e608579e5eee26d951caa5b9b3434ace7f1994a3407aa5146" and gc.get("image")==b.IMAGE,"accepted current payloads")
    need(cfg.get("replicaTimeout")==600 and gc.get("resources",{}).get("cpu")==24 and gc.get("resources",{}).get("memory")=="220Gi" and gc.get("resources",{}).get("gpu")==1,"GPU bound")
    ch=b.history(b.CPU,9,9);gh=b.history(b.GPU,6,1)
    need({"mkety-ltx-mount-probe-mov4fmp","mkety-ltx-mount-probe-yihawk7","mkety-ltx-mount-probe-4tmrgya"}<=ch and gh=={"mkety-ltx-synthetic-a100-v1-"+x for x in ("28of2l7","bbcng8k","qi91p66","775mdnz","26coree","4r91944")},"history identities")
    from step119_preview import preview
    src=preview(gpu)
    need(g.payload({"command":["python","-u","-c"],"args":[src]})=="455b01d0180649d0e1ada02f457cdcbdf6fa015b7bc2ae87835e7c4c3a16b9cd","exact v4 GPU compile-only candidate")
    old=b.arm(b.CPU+"/executions/mkety-ltx-mount-probe-yihawk7",b.EXAPI)
    prev=b.one(old)
    need(b.prop(old).get("status")=="Succeeded" and b.ph(prev)=="149a80a7c2fc80d2d83dd7117f37816dac41464d8f05968645d89e7b1424bbc5" and prev.get("image")==cc.get("image") and prev.get("command")==["python3","-u","-c"] and len(prev.get("args",[]))==1,"historical CPU seed")
    need(payload(initializer(OLD))=="cd7bc318cf6deaf03b1ce448851a7ddb86373fbaa570890572dc40529c2e1338","reconstructed historical initializer digest")
    main=change_scope(prev["args"][0]);init=initializer(NEW)
    need(change_scope(initializer(OLD))==init,"initializer scope-only change")
    compile(main,"seed-main","exec");compile(init,"seed-init","exec")
    cm=b.mounts(cpu);gm=b.mounts(gpu)
    need(set(cm)=={"/approval","/work"} and set(gm)=={"/models","/approval","/work"},"existing mount sets")
    av=b.alias(cm,"/approval","ltx-synthetic-approval",OLD+"/approval")
    b.alias(cm,"/work","ltx-synthetic-approval",OLD+"/work")
    b.alias(gm,"/approval","ltx-synthetic-approval",OLD+"/approval")
    wv=b.alias(gm,"/work","ltx-attempts",OLD+"/work")
    ro=b.storage("ltx-synthetic-approval","ReadOnly");rw=b.storage("ltx-attempts","ReadWrite")
    need(ro["identity"]==rw["identity"],"attempt identity")
    models=b.prop(b.arm(b.ENV+"/storages/ltx-models")).get("azureFile",{})
    need(models.get("accountName")=="mketymodelsprod" and models.get("shareName")=="models" and models.get("accessMode")=="ReadOnly" and models.get("identity") and models["identity"]!=ro["identity"] and not models.get("accountKey"),"model alias")
    ep=b.prop(env)
    need(ep.get("provisioningState")=="Succeeded" and ep.get("vnetConfiguration",{}).get("internal") is True,"environment")
    q=b.cli(["rest","--method","get","--url","https://management.azure.com"+b.ENV+"/usages?api-version=2025-01-01","--subscription",b.SUB])
    rows=[x for x in q.get("value",[]) if "a100" in json.dumps(x.get("name",{})).lower() and "consumption" in json.dumps(x.get("name",{})).lower()]
    need(not q.get("nextLink") and len(rows)==1 and rows[0].get("currentValue")==0,"A100 not idle")
    image=cc.get("image","");need(re.fullmatch(r"(?:(?:docker\.io/)?(?:library/)?)python(?::[^@]+)?@sha256:[0-9a-f]{64}",image) is not None,"pinned CPU image")
    need(cc.get("resources",{}).get("cpu")==0.5 and cc.get("resources",{}).get("memory")=="1Gi" and not cc.get("resources",{}).get("gpu") and not cc.get("env"),"CPU profile")
    def vol(name,storage,v):
        out={"name":name,"storageType":"AzureFile","storageName":storage}
        if v.get("mountOptions"):out["mountOptions"]=v["mountOptions"]
        return out
    def mount(name,path,scope=None):
        d={"volumeName":name,"mountPath":path}
        if scope is not None:d["subPath"]=scope
        return d
    def cont(name,source,mounts):
        return {"name":name,"image":image,"command":["python3","-u","-c"],"args":[source],"resources":{"cpu":0.5,"memory":"1Gi"},"volumeMounts":mounts}
    t={"containers":[cont(cc["name"],main,[mount("approval","/approval",NEW+"/approval"),mount("attempt-work","/work",NEW+"/work")])],"initContainers":[cont("seed",init,[mount("attempt-work","/seed")])],"volumes":[vol("approval","ltx-synthetic-approval",av),vol("attempt-work","ltx-attempts",wv)]}
    f=b.digest({"cpu":g.job_spec(cpu),"gpu":g.job_spec(gpu),"cpuHistory":sorted(ch),"gpuHistory":sorted(gh),"environment":ep.get("vnetConfiguration"),"aliases":[ro,rw,models],"candidate":t,"request":FIXTURE})
    return cpu,gpu,ch,gh,t,f
def main():
    mode=os.environ.get("P6_MODE")
    need(mode in ("plan","apply"),"mode")
    a=b.cli(["account","show"])
    need(a.get("id")==b.SUB and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","account")
    b.TOKEN=b.cli(["account","get-access-token","--subscription",b.SUB,"--resource","https://management.azure.com/"]).get("accessToken","")
    need(bool(b.TOKEN),"token")
    cpu,gpu,ch,gh,t,f=state()
    mainhash=b.ph(t["containers"][0]);inithash=b.ph(t["initContainers"][0])
    print("PASS exact accepted v3 seed initializer and main; v4 scope-only candidate compiled",flush=True)
    print("PLAN CPU main sha256 "+mainhash+" initializer sha256 "+inithash,flush=True)
    print("PLAN proposed synthetic request sha256 "+FIXTURE,flush=True)
    print("PASS nine terminal CPU and six terminal GPU; same aliases and idle A100; no GPU dispatch",flush=True)
    if mode=="plan":
        with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as out:out.write("fingerprint="+f+"\n")
        return
    need(os.environ.get("GITHUB_EVENT_NAME")=="workflow_dispatch" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1" and os.environ.get("P6_PLAN_FINGERPRINT")==f,"protected plan mismatch")
    b.arm(b.CPU,method="PATCH",body={"properties":{"template":t}})
    for _ in range(30):
        d=b.arm(b.CPU);s=b.prop(d).get("provisioningState")
        need(s not in ("Failed","Canceled"),"CPU update failed")
        if s=="Succeeded" and b.ph(b.one(d))==mainhash:break
        time.sleep(3)
    else:raise SystemExit("BLOCKED CPU readback unavailable; no retry")
    b.verify(d,t)
    need(b.prop(d).get("configuration")==b.prop(cpu).get("configuration") and b.arm(b.GPU)==gpu and b.history(b.CPU,9,9)==ch and b.history(b.GPU,6,1)==gh,"state drift")
    print("PASS fresh CPU-only template readback; one CPU start",flush=True)
    b.arm(b.CPU+"/start",b.EXAPI,method="POST")
    print("PASS CPU seed start returned; never repeat; no GPU start",flush=True)
if __name__=="__main__":
    try:main()
    except (KeyError,TypeError,ValueError):raise SystemExit("BLOCKED unexpected state; no automatic retry") from None
