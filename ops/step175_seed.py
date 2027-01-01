"""Prepare exact fresh v5 SMB CPU seed, with existing protected write gate.
No GPU start or modification. Never reuse failed v4 scope."""
import copy,hashlib,json,os,sys,time
import step89_cpu as b
import step90_gpu as g
from step120_seed import initializer
from step122_gpu import CPU_MAIN,CPU_INIT,CANDIDATE
OLD="mkety-synthetic-a100-20261231-v4"
NEW="mkety-synthetic-a100-20270101-v5"
INSPECT="5593999334555789721d4bbd8c5dd533ab19ecf5d336f49ea6c9ff219e0da228"
need=g.require
def name(x):return x.get("name","").rsplit("/",1)[-1]
def scope(source):
    oldkey=hashlib.sha256(OLD.encode()).hexdigest()
    newkey=hashlib.sha256(NEW.encode()).hexdigest()
    need(OLD in source and oldkey in source and NEW not in source and newkey not in source,"exact old scope")
    out=source.replace(OLD,NEW).replace(oldkey,newkey)
    need(out.replace(NEW,OLD).replace(newkey,oldkey)==source,"scope reversibility")
    compile(out,"fresh-v5-seed","exec")
    return out
def state():
    c=g.arm_get(g.CPU);d=g.arm_get(g.GPU);e=g.arm_get(g.ENV)
    b.cpu_guard(c);cfg=b.guard(d,g.GPU)
    cc=g.container(c);dc=g.container(d)
    need(g.payload(cc)==INSPECT and not g.template(c).get("initContainers"),"exact prior RO inspector")
    need(g.payload(dc)==CANDIDATE and dc.get("image")==g.IMAGE and cfg.get("replicaTimeout")==600,"unchanged seventh GPU")
    ch=g.hist(g.CPU,11,11);gh=g.hist(g.GPU,7,1)
    need(any(name(x)=="mkety-ltx-mount-probe-w0uporx" and g.payload(g.container(x))==INSPECT for x in ch),"prior inspection history")
    need(any(name(x)=="mkety-ltx-synthetic-a100-v1-ykiyg5q" and g.prop(x).get("status")=="Failed" and g.payload(g.container(x))==CANDIDATE for x in gh),"prior failed GPU history")
    cm=b.mounts(c);gm=b.mounts(d)
    need(set(cm)=={"/approval","/work"} and set(gm)=={"/approval","/work","/models"},"mount sets")
    for p in cm:b.alias(cm,p,"ltx-synthetic-approval",OLD+p)
    b.alias(gm,"/approval","ltx-synthetic-approval",OLD+"/approval")
    b.alias(gm,"/work","ltx-attempts",OLD+"/work")
    need(gm["/models"][1].get("storageName")=="ltx-models","model volume")
    aliases={n:g.arm_get(g.ENV+"/storages/"+n) for n in g.ALIASES}
    ei=(e.get("identity") or {}).get("userAssignedIdentities",{})
    ids={}
    for n,account,share,mode in (("ltx-models","mketymodelsprod","models","ReadOnly"),("ltx-synthetic-approval","mketyattemptsprod","attempts","ReadOnly"),("ltx-attempts","mketyattemptsprod","attempts","ReadWrite")):
        f=g.prop(aliases[n]).get("azureFile",{})
        need(f.get("accountName")==account and f.get("shareName")==share and f.get("accessMode")==mode and f.get("identity") in ei and not f.get("accountKey") and not f.get("accountKeyVaultProperties"),"existing SMB alias")
        ids[n]=f["identity"]
    need(len(ei)==2 and ids["ltx-models"]!=ids["ltx-attempts"]==ids["ltx-synthetic-approval"],"alias identities")
    need(g.prop(e).get("provisioningState")=="Succeeded" and g.prop(e).get("vnetConfiguration",{}).get("internal") is True,"private environment")
    q=g.arm_get(g.ENV+"/usages","2025-01-01")
    rr=[x for x in q.get("value",[]) if "a100" in json.dumps(x.get("name",{})).lower() and "consumption" in json.dumps(x.get("name",{})).lower()]
    need(not q.get("nextLink") and len(rr)==1 and rr[0].get("currentValue")==0,"idle A100")
    prev=[x for x in ch if name(x)=="mkety-ltx-mount-probe-dj49b3p"]
    need(len(prev)==1,"exact v4 seed")
    pc=g.container(prev[0]);need(g.payload(pc)==CPU_MAIN and pc.get("image")==cc.get("image") and pc.get("command")==["python3","-u","-c"],"verified seed image and main")
    init=initializer(OLD)
    need(g.payload({"command":["python3","-u","-c"],"args":[init]})==CPU_INIT,"verified historical initializer")
    main=scope(pc["args"][0]);init=scope(init)
    av=gm["/approval"][1];wv=gm["/work"][1]
    def vol(n,v):
        out={"name":n,"storageType":"AzureFile","storageName":v["storageName"]}
        if v.get("mountOptions"):out["mountOptions"]=v["mountOptions"]
        return out
    def mount(n,p,sub=None):
        out={"volumeName":n,"mountPath":p}
        if sub:out["subPath"]=sub
        return out
    def cont(n,src,mm):return {"name":n,"image":pc["image"],"command":["python3","-u","-c"],"args":[src],"resources":{"cpu":0.5,"memory":"1Gi"},"volumeMounts":mm}
    t={"containers":[cont(cc["name"],main,[mount("approval","/approval",NEW+"/approval"),mount("attempt-work","/work",NEW+"/work")])],"initContainers":[cont("seed",init,[mount("attempt-work","/seed")])],"volumes":[vol("approval",av),vol("attempt-work",wv)]}
    f=g.digest({"snapshot":g.snapshot(c,d,e,ch,gh,aliases),"candidate":t})
    return c,d,e,ch,gh,aliases,t,f
def main():
    mode=os.environ.get("P6_MODE");need(mode in ("plan","apply"),"mode")
    a=g.cli(["account","show"]);need(a.get("id")==g.SUB and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","subscription")
    c,d,e,ch,gh,aliases,t,f=state()
    print("PASS exact prior seed reconstructed with fresh exclusive v5 scope, unchanged private aliases, idle A100",flush=True)
    print("PLAN CPU seed main "+g.payload(t["containers"][0])+" init "+g.payload(t["initContainers"][0]),flush=True)
    if mode=="plan":
        print("HOLD CPU seed not started; protected manual dispatch required",flush=True)
        with open(os.environ["GITHUB_OUTPUT"],"a") as out:out.write("fingerprint="+f+"\n")
        return
    need(os.environ.get("GITHUB_EVENT_NAME")=="workflow_dispatch" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1" and os.environ.get("P6_PLAN_FINGERPRINT")==f,"protected first-attempt fingerprint")
    b.TOKEN=b.cli(["account","get-access-token","--subscription",g.SUB,"--resource","https://management.azure.com/"]).get("accessToken","")
    need(bool(b.TOKEN),"writer token")
    b.arm(g.CPU,method="PATCH",body={"properties":{"template":t}})
    for _ in range(30):
        c2=g.arm_get(g.CPU);st=g.prop(c2).get("provisioningState")
        need(st not in ("Failed","Canceled"),"CPU update failure")
        if st=="Succeeded" and g.payload(g.container(c2))==g.payload(t["containers"][0]):break
        time.sleep(3)
    else:raise SystemExit("BLOCKED CPU readback unavailable; no start")
    b.verify(c2,t)
    need(g.job_spec(c2,False)==g.job_spec(c,False) and g.job_spec(g.arm_get(g.GPU))==g.job_spec(d),"job drift")
    need(g.execution_spec(g.hist(g.CPU,11,11))==g.execution_spec(ch) and g.execution_spec(g.hist(g.GPU,7,1))==g.execution_spec(gh),"history drift")
    need(g.env_spec(g.arm_get(g.ENV),{n:g.arm_get(g.ENV+"/storages/"+n) for n in g.ALIASES})==g.env_spec(e,aliases),"environment drift")
    print("PASS exact CPU seed readback; one start only",flush=True)
    b.arm(g.CPU+"/start",g.EXAPI,method="POST")
    print("PASS one fresh v5 seed start returned; never repeat; no GPU start",flush=True)
if __name__=="__main__":
    try:main()
    except (KeyError,TypeError,ValueError,SyntaxError):raise SystemExit("BLOCKED unexpected state; no replay") from None
