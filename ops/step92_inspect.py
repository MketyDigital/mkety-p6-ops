"""P6 Step 92: inspect only the fresh synthetic scope with two RO mounts."""
import copy, hashlib, json, os, re, sys, time
import step89_cpu as b

CPU,GPU,ENV=b.CPU,b.GPU,b.ENV
NEW,OLD=b.NEW,b.OLD
NEW_GPU="68591776740968195f3adeff226720be8b251fb3ab319a06876b16549363355f"
EXPECTED_GPU={"mkety-ltx-synthetic-a100-v1-"+x for x in ("28of2l7","bbcng8k","qi91p66","775mdnz","26coree")}
need=b.need
def state():
    c=b.arm(CPU);g=b.arm(GPU)
    b.cpu_guard(c);b.guard(g,GPU)
    need(b.ph(b.one(c))==b.NEW_MAIN,"seed template changed")
    ins=b.temp(c).get("initContainers",[])
    need(len(ins)==1 and b.ph(ins[0])==b.NEW_INIT,"seed initializer changed")
    need(b.ph(b.one(g))==NEW_GPU and b.one(g).get("image")==b.IMAGE,"GPU spec changed")
    ch=b.history(CPU,6,6);gh=b.history(GPU,5,1)
    need(gh==EXPECTED_GPU and {"mkety-ltx-mount-probe-c6vxqv5","mkety-ltx-mount-probe-nv3yuaw"}<=ch,"history identity")
    prev=b.arm(CPU+"/executions/mkety-ltx-mount-probe-c6vxqv5",b.EXAPI)
    need(b.prop(prev).get("status")=="Succeeded" and b.ph(b.one(prev))==b.OLD_CPU,"old RO inspection drift")
    fresh=b.arm(GPU+"/executions/mkety-ltx-synthetic-a100-v1-26coree",b.EXAPI)
    need(b.prop(fresh).get("status")=="Failed" and b.ph(b.one(fresh))==NEW_GPU,"failed GPU identity")
    ro=b.storage("ltx-synthetic-approval","ReadOnly")
    e=b.prop(b.arm(ENV));need(e.get("provisioningState")=="Succeeded" and e.get("vnetConfiguration",{}).get("internal") is True,"environment")
    usage=b.cli(["rest","--method","get","--url","https://management.azure.com"+ENV+"/usages?api-version=2025-01-01","--subscription",b.SUB])
    rows=[x for x in usage.get("value",[]) if "a100" in json.dumps(x.get("name",{})).lower() and "consumption" in json.dumps(x.get("name",{})).lower()]
    need(not usage.get("nextLink") and len(rows)==1 and rows[0].get("currentValue")==0,"A100 not idle")
    prior=b.one(prev);current=b.one(c)
    need(prior.get("image")==current.get("image") and prior.get("command")==["python3","-u","-c"] and len(prior.get("args",[]))==1,"inspection image/command")
    source=prior["args"][0]
    oldkey=hashlib.sha256(OLD.encode()).hexdigest();newkey=hashlib.sha256(NEW.encode()).hexdigest()
    need(OLD in source or oldkey in source,"old binding not found")
    updated=source.replace(OLD,NEW).replace(oldkey,newkey)
    need(updated!=source and OLD not in updated and oldkey not in updated,"scope update")
    compile(updated,"inspection","exec")
    # Preserve the already successful CPU image and config, mount both paths
    # through the same verified RO alias, no writable share or initializer.
    t=copy.deepcopy(b.temp(c))
    # Explicitly clear the previous initializer in the PATCH. Omitting it may
    # leave an old initializer referencing the removed writable volume.
    t["initContainers"]=[]
    container=t["containers"][0]
    container["command"]=prior["command"]
    container["args"]=[updated]
    mounts=container.get("volumeMounts",[])
    need(len(mounts)==2 and {m["mountPath"] for m in mounts}=={"/approval","/work"},"mount count")
    for m in mounts:
        need(m.get("subPath","").strip("/")==NEW+m["mountPath"],"fresh mount binding")
        m["volumeName"]="approval"
    volumes=t.get("volumes",[])
    t["volumes"]=[v for v in volumes if v["name"]=="approval"]
    need(len(t["volumes"])==1 and t["volumes"][0].get("storageType")=="AzureFile" and t["volumes"][0].get("storageName")=="ltx-synthetic-approval" and not t["volumes"][0].get("secrets"),"RO alias")
    r=container.get("resources",{})
    need(r.get("cpu")==0.5 and r.get("memory")=="1Gi" and not r.get("gpu") and not container.get("env"),"CPU resources")
    f=b.digest({"cpu":b.temp(c),"cpuConfiguration":b.prop(c).get("configuration"),"gpu":g,"cpuHistory":sorted(ch),"gpuHistory":sorted(gh),"ro":ro,"candidate":t})
    return c,g,ch,gh,t,f
def verify(d,t):
    b.cpu_guard(d)
    a=b.one(d);v=b.temp(d).get("volumes",[])
    need(b.ph(a)==b.ph(t["containers"][0]) and a.get("image")==t["containers"][0]["image"] and not a.get("env") and not b.temp(d).get("initContainers"),"inspection readback")
    need(a.get("resources",{}).get("cpu")==0.5 and a.get("resources",{}).get("memory")=="1Gi" and not a.get("resources",{}).get("gpu"),"CPU resource readback")
    need(len(v)==1 and v[0].get("storageName")=="ltx-synthetic-approval" and v[0].get("storageType")=="AzureFile","RO volume readback")
    mounts=a.get("volumeMounts",[])
    need(len(mounts)==2 and {(m.get("mountPath"),m.get("volumeName"),m.get("subPath","").strip("/")) for m in mounts}=={("/approval","approval",NEW+"/approval"),("/work","approval",NEW+"/work")},"RO mount readback")
def patch_inspection(t):
    # Exactly the prevalidated CPU job. Never replay an ambiguous write.
    import urllib.request,urllib.error
    need(t.get("initContainers")==[],"initializer must be explicitly cleared")
    req=urllib.request.Request("https://management.azure.com"+CPU+"?api-version="+b.API,method="PATCH",data=json.dumps({"properties":{"template":t}}).encode(),headers={"Authorization":"Bearer "+b.TOKEN,"Content-Type":"application/json","Accept":"application/json"})
    try:
        with urllib.request.build_opener(b.NoRedirect()).open(req,timeout=75) as response:
            need(response.status in (200,201,202,204),"unexpected PATCH response; inspect state only")
            response.read(4*1024*1024+1)
    except urllib.error.HTTPError as exc:
        # Do not print raw provider error bodies, tokens, filenames or source.
        raw=exc.read(65537)
        if len(raw)<=65536:
            msg=raw.decode("utf-8",errors="replace").lower()
            rules={"initializer":"initcontainer" in msg or "init container" in msg,
                   "volume":"volume" in msg,"mount":"mount" in msg,
                   "duplicate":"duplicate" in msg,"invalid-reference":"not found" in msg or "not defined" in msg or "invalid reference" in msg,
                   "subpath":"subpath" in msg,"template":"template" in msg,
                   "validation":"validation" in msg or "invalid" in msg}
            print("PATCH ERROR categories "+(",".join(k for k,v in rules.items() if v) or "unclassified"),flush=True)
        raise SystemExit("BLOCKED ARM PATCH HTTP "+str(exc.code)+"; do not retry mutation") from None
    except OSError:
        raise SystemExit("BLOCKED ARM PATCH unknown response; inspect state only") from None
if __name__=="__main__":
    try:
        mode=os.environ.get("P6_MODE");need(mode in ("plan","apply"),"mode")
        a=b.cli(["account","show"])
        need(a.get("id")==b.SUB and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","account")
        b.TOKEN=b.cli(["account","get-access-token","--subscription",b.SUB,"--resource","https://management.azure.com/"]).get("accessToken","")
        need(bool(b.TOKEN),"token")
        c,g,ch,gh,t,f=state()
        print("PASS fresh scope RO inspection payload compiled "+b.ph(t["containers"][0]),flush=True)
        print("PASS six prior CPU and five terminal GPU executions; idle A100; both mounts use existing RO alias; no initializer",flush=True)
        if mode=="plan":
            with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as out:out.write("fingerprint="+f+"\n")
            sys.exit(0)
        need(os.environ.get("GITHUB_EVENT_NAME")=="workflow_dispatch" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1" and os.environ.get("P6_PLAN_FINGERPRINT")==f,"approved first-attempt plan drift")
        patch_inspection(t)
        for _ in range(30):
            d=b.arm(CPU);s=b.prop(d).get("provisioningState")
            need(s not in {"Failed","Canceled"},"CPU configuration update failed")
            if s=="Succeeded" and b.ph(b.one(d))==b.ph(t["containers"][0]):break
            time.sleep(3)
        else:raise SystemExit("BLOCKED CPU readback unavailable; no replay")
        verify(d,t)
        need(b.prop(d).get("configuration")==b.prop(c).get("configuration") and b.arm(GPU)==g and b.history(CPU,6,6)==ch and b.history(GPU,5,1)==gh,"configuration or history drift")
        print("PASS exact CPU-only read-only inspection; one CPU start",flush=True)
        b.arm(CPU+"/start",b.EXAPI,method="POST")
        print("PASS inspection start returned; results only; do not rerun",flush=True)
    except (KeyError,TypeError,ValueError):raise SystemExit("BLOCKED unexpected response; no automatic retry") from None
