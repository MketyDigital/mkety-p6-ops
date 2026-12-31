"""Read-only result collector for owner-approved targeted marking and metadata probe.
No replay or mutation. Only fixed validated metadata is published.
"""
import json,os,re,time,urllib.request
from datetime import datetime,timedelta,timezone
import step90_gpu as g
import step104_cpu_preview as p
import step144_marking_probe as i
import step144_marking_preview as recovery
EXEC="mkety-ltx-marking-loader-wk0bo9s"
OVERRIDE="db6620a2c104db080237e2e0e5201eb94c5394f33c925a378097f5c28c082399"
need=g.require
def name(x):return x.get("name","").rsplit("/",1)[-1]
def ts(v):return datetime.fromisoformat(v.replace("Z","+00:00"))
def main():
    a=g.cli(["account","show"]);need(a.get("id")==g.SUB==os.environ["SUB"] and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","subscription")
    c=g.arm_get(g.CPU);gpu=g.arm_get(g.GPU);loader=p.get(p.PROBE)
    need(g.payload(g.container(c))==recovery.CPU and g.payload(g.container(gpu))==recovery.GPU and g.payload(g.container(loader))==p.PROBE_SHA,"original job templates unchanged")
    g.hist(g.CPU,11,11);g.hist(g.GPU,7,1)
    deadline=time.monotonic()+650
    while True:
        h=p.get(p.PROBE+"/executions",g.EXAPI);rows=h.get("value",[])
        need(not h.get("nextLink") and len(rows) in (12,13),"CPU loader history")
        hits=[x for x in rows if name(x)==EXEC]
        if len(rows)==13:
            prior=[x for x in rows if name(x)=="mkety-ltx-marking-loader-8zf4x9n"]
            need(len(prior)==1 and g.prop(prior[0]).get("status")=="Succeeded","prior exact successful probe")
            override=recovery.build(loader,prior[0],gpu)
            need(g.digest(override)==OVERRIDE,"reviewed override")
            need(len(hits)==1 and all(g.prop(x).get("status") in ("Succeeded","Failed","Stopped","Canceled","Cancelled") for x in rows if name(x)!=EXEC),"exact new CPU execution")
            n=hits[0];cc=g.container(n);r=cc.get("resources",{})
            need(g.payload(cc)==g.payload(override["containers"][0]) and cc.get("image")==g.IMAGE and r.get("cpu")==2 and r.get("memory")=="4Gi" and not r.get("gpu"),"execution payload and resources")
            status=g.prop(n).get("status")
            if status in ("Succeeded","Failed","Stopped","Canceled","Cancelled"):break
        need(time.monotonic()<deadline,"CPU not terminal; requery only")
        time.sleep(15)
    print("EXECUTION "+EXEC+" "+status,flush=True)
    print("PASS exact CPU-only override and thirteen loader histories; original CPU/GPU templates unchanged",flush=True)
    st=ts(g.prop(n)["startTime"]);en=ts(g.prop(n)["endTime"]) if g.prop(n).get("endTime") else st+timedelta(minutes=12)
    need(st>=ts("2026-12-31T21:48:41Z"),"execution time")
    print("TIME start "+st.isoformat()+" end "+(en.isoformat() if g.prop(n).get("endTime") else "unreported"),flush=True)
    token=g.cli(["account","get-access-token","--resource","https://api.loganalytics.io","--subscription",g.SUB]).get("accessToken")
    need(isinstance(token,str) and bool(token),"log token")
    opener=urllib.request.build_opener(g.NoRedirect())
    window=" | where TimeGenerated between (datetime("+(st-timedelta(minutes=5)).isoformat()+") .. datetime("+(en+timedelta(minutes=30)).isoformat()+")) | extend Metadata=tostring(pack_all()) | where Metadata matches regex @'(^|[^a-zA-Z0-9-])"+EXEC+"($|[^a-zA-Z0-9]|-)'"
    def query(q,cols):
        req=urllib.request.Request("https://api.loganalytics.azure.com/v1"+g.ENV+"/query",method="POST",headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"},data=json.dumps({"query":q}).encode())
        try:
            with opener.open(req,timeout=35) as resp:
                raw=resp.read(1000001);need(len(raw)<=1000000,"log response bound");d=json.loads(raw)
        except (OSError,ValueError):return None
        tables=d.get("tables",[])
        if d.get("error") or len(tables)!=1 or [x.get("name") for x in tables[0].get("columns",[])]!=cols:return None
        rr=tables[0].get("rows",[])
        need(len(rr)<=100 and all(len(x)==len(cols) for x in rr),"log rows")
        return rr
    cols=["Linked","Started","Exited","MountFailure","OOM","Exit1"]
    sysrows=query("ContainerAppSystemLogs"+window+" | summarize Linked=count(), Started=countif(Metadata contains 'ContainerStarted' or Metadata contains 'Successfully started container'), Exited=countif(Metadata contains 'ProcessExited'), MountFailure=countif(Metadata contains 'VolumeMountFailure' or Metadata contains 'AzAuthenticatorLib'), OOM=countif(Metadata contains 'OOMKilled'), Exit1=countif(Metadata contains 'exit code 1')",cols)
    if sysrows is not None and len(sysrows)==1 and all(type(v) is int and v>=0 for v in sysrows[0]):print("SYSTEM "+json.dumps(dict(zip(cols,sysrows[0])),separators=(",",":")),flush=True)
    # Structured termination evidence is independent of delayed console logs.
    import subprocess
    path=p.PROBE+"/executions/"+EXEC
    response=subprocess.run(["az","rest","--method","get","--url","https://management.azure.com"+path+"?api-version=2026-07-01","--subscription",g.SUB,"--only-show-errors","-o","json"],capture_output=True,text=True,timeout=40)
    if response.returncode==0:
        detail=json.loads(response.stdout)
        need(name(detail)==EXEC and g.prop(detail).get("status")==status and g.payload(g.container(detail))==g.payload(override["containers"][0]),"execution detail binding")
        known={"BackoffLimitExceeded","DeadlineExceeded","Failed","Error","OOMKilled","Completed","ContainerCannotRun","ImagePullBackOff","ErrImagePull","FailedScheduling","Evicted","NodeLost","FailedMount","VolumeMountFailure","CreateContainerError","CreateContainerConfigError","StartError","Succeeded","Terminated"}
        reason=g.prop(detail).get("reason")
        print("DETAIL reason "+(reason if isinstance(reason,str) and reason in known else "other or unavailable"),flush=True)
        replicas=(g.prop(detail).get("detailedStatus") or {}).get("replicas") or []
        need(isinstance(replicas,list) and len(replicas)<=16,"replica detail bound")
        print("DETAIL replicas "+str(len(replicas)),flush=True)
        for replica in replicas:
            containers=replica.get("containers") or []
            need(isinstance(containers,list) and len(containers)<=16,"container detail bound")
            for entry in containers:
                code=entry.get("code")
                print("DETAIL exit "+(str(code) if type(code) is int and -1<=code<=255 else "unavailable"),flush=True)
    else:print("DETAIL newer API unavailable",flush=True)
    # Count only fixed event classes and their timestamp boundaries.
    for label,predicate in (("image-pull","Metadata contains 'Pulled'"),("container-start","Metadata contains 'ContainerStarted' or Metadata contains 'Successfully started container'"),("process-exit","Metadata contains 'ProcessExited'"),("mount-failure","Metadata contains 'VolumeMountFailure' or Metadata contains 'AzAuthenticatorLib'"),("deadline","Metadata contains 'DeadlineExceeded' or Metadata contains 'ReplicaTimeout'")):
        rr=query("ContainerAppSystemLogs"+window+" | where "+predicate+" | summarize Count=count(), First=min(TimeGenerated), Last=max(TimeGenerated)",["Count","First","Last"])
        if rr and len(rr)==1 and type(rr[0][0]) is int and rr[0][0]>0:
            print("EVENT "+label+" count="+str(rr[0][0])+" first="+ts(rr[0][1]).isoformat()+" last="+ts(rr[0][2]).isoformat(),flush=True)
    # Fixed startup evidence only. A successful mount marker is necessary
    # but does not establish that imported libraries cannot read RO weights.
    console="ContainerAppConsoleLogs"+window+" | extend Message=tostring(column_ifexists('Log',column_ifexists('Log_s','')))"
    cols=["Linked","MountAbsent","MountRO","Assertion","Isolation","ProbeRecords","Blocked","RuntimeError"]
    checks=" | summarize Linked=count(), MountAbsent=countif(Message == 'PASS CPU MODEL MOUNT absent'), MountRO=countif(Message == 'PASS CPU MODEL MOUNT inherited-readonly'), Assertion=countif(Message contains 'AssertionError'), Isolation=countif(Message == 'PASS CPU IMPORT PROBE ISOLATION'), ProbeRecords=countif(Message startswith 'MARKING_IMPORT '), Blocked=countif(Message == 'BLOCKED CPU IMPORT PROBE; NO RAW DATA'), RuntimeError=countif(Message contains 'RuntimeError')"
    rr=query(console+checks,cols)
    if rr is not None and len(rr)==1 and all(type(v) is int and v>=0 for v in rr[0]):print("STARTUP "+json.dumps(dict(zip(cols,rr[0])),sort_keys=True,separators=(",",":")),flush=True)
    else:print("STARTUP fixed marker counts unavailable",flush=True)
    # Execution API omits mounts on some versions. Report presence only;
    # omission is not proof of absence within the actual container.
    ct=g.container(n)
    mounts=ct.get("volumeMounts")
    if isinstance(mounts,list):
        paths=[m.get("mountPath") for m in mounts if isinstance(m,dict)]
        print("MOUNTS execution metadata count="+str(len(mounts))+" model="+str("/models" in paths)+" work="+str("/work" in paths)+" approval="+str("/approval" in paths)+" other="+str(sum(v not in ("/models","/work","/approval") for v in paths)),flush=True)
    else:print("MOUNTS execution metadata unavailable; absence not established",flush=True)
    original=g.container(loader).get("volumeMounts",[])
    volumes=g.template(loader).get("volumes",[])
    need(len(original)==len(volumes)==1 and original[0].get("mountPath")=="/models" and original[0].get("volumeName")==volumes[0].get("name") and volumes[0].get("storageName")=="ltx-models" and volumes[0].get("storageType")=="AzureFile","original CPU model mount")
    alias=g.arm_get(g.ENV+"/storages/ltx-models")
    af=g.prop(alias).get("azureFile",{})
    need(af.get("accessMode")=="ReadOnly" and af.get("accountName")=="mketymodelsprod" and af.get("shareName")=="models" and not af.get("accountKey"),"original read-only model alias")
    print("PASS original CPU template retains only its existing read-only model alias",flush=True)
    # Parent runs a fixed seven-line bootstrap. A traceback at its early
    # lines can distinguish inherited paths from import failure.
    # Never emit traceback messages or arbitrary source text.
    rr=query("ContainerAppConsoleLogs"+window+" | extend Message=tostring(column_ifexists('Log',column_ifexists('Log_s',''))) | where Message contains 'File ' and Message contains 'line ' | project Message | take 50",["Message"])
    if rr:
        lines=set()
        for row in rr:
            if isinstance(row[0],str) and len(row[0])<=16000:
                lines.update(int(x) for x in re.findall(r'File "<string>", line ([0-9]{1,4})',row[0]))
        print("DETAIL in-memory traceback line numbers "+",".join(str(x) for x in sorted(lines)),flush=True)
    messages=None
    for table in ("ContainerAppConsoleLogs","ContainerAppConsoleLogs_CL"):
        rr=query(table+window+" | extend Message=tostring(column_ifexists('Log',column_ifexists('Log_s',''))) | project Message | take 101",["Message"])
        if rr is not None:
            need(all(isinstance(x[0],str) and len(x[0])<=16384 for x in rr),"console bounds")
            print("CONSOLE "+table+" linked "+str(len(rr)),flush=True)
            if rr and messages is None:messages=[x[0] for x in rr]
        else:print("CONSOLE "+table+" unavailable",flush=True)
    # Exact or exclusive system-identifier linkage. No raw identifiers,
    # unlinked console content or arbitrary paths are emitted.
    timewindow=" | where TimeGenerated between (datetime("+(st-timedelta(minutes=5)).isoformat()+") .. datetime("+(en+timedelta(minutes=30)).isoformat()+"))"
    fields=("ContainerGroupName","ContainerGroupId","ContainerId","ReplicaName","ReplicaId","PodName","PodUid")
    def column(f):return "tostring(column_ifexists('"+f+"',column_ifexists('"+f+"_s','')))"
    projection=" | project "+", ".join(k+"="+column(k) for k in fields)+" | distinct "+", ".join(fields)+" | take 101"
    candidates=set()
    for table in ("ContainerAppSystemLogs","ContainerAppSystemLogs_CL"):
        rr=query(table+window+projection,list(fields))
        if rr is None:continue
        for row in rr:
            for key,value in zip(fields,row):
                if isinstance(value,str) and 12<=len(value)<=180 and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]*",value) and value not in ("mkety-ltx-marking-loader","mkety-ltx-mount-probe","mkety-ltx-synthetic-a100-v1"):
                    candidates.add((key,value))
    need(len(candidates)<=32,"replica identifier bound")
    print("CORRELATION exact system identifier candidates "+str(len(candidates)),flush=True)
    verified=[]
    exact="Metadata matches regex @'(^|[^a-zA-Z0-9])"+EXEC+"($|[^a-zA-Z0-9]|-)'"
    for key,value in sorted(candidates):
        pred=column(key)+" == '"+value+"'"
        rr=query("ContainerAppSystemLogs"+timewindow+" | where "+pred+" | extend Metadata=tostring(pack_all()) | summarize Total=count(), Linked=countif("+exact+")",["Total","Linked"])
        if rr and len(rr)==1 and type(rr[0][0]) is int and rr[0][0]>0 and rr[0][0]==rr[0][1]:verified.append(pred)
    print("CORRELATION exclusive system identifiers "+str(len(verified)),flush=True)
    if verified:
        match=" | extend Metadata=tostring(pack_all()) | where "+" or ".join(["("+exact+")"]+["("+x+")" for x in verified])
        for table in ("ContainerAppConsoleLogs","ContainerAppConsoleLogs_CL"):
            rr=query(table+timewindow+match+" | extend Message=tostring(column_ifexists('Log',column_ifexists('Log_s',''))) | project Message | take 101",["Message"])
            if rr is None:continue
            need(all(isinstance(x[0],str) and len(x[0])<=16384 for x in rr),"correlated console bounds")
            print("CONSOLE "+table+" exact-or-exclusive-linked "+str(len(rr)),flush=True)
            # Each query returns the complete union, not a concatenation
            # that would double count the same diagnostic records.
            if rr and len(rr)>len(messages or []):messages=[x[0] for x in rr]
    marker_window=" | where TimeGenerated between (datetime("+(st-timedelta(minutes=1)).isoformat()+") .. datetime("+(en+timedelta(minutes=5)).isoformat()+"))"
    cols=["Imports","Metadata","Complete"]
    rr=query("ContainerAppConsoleLogs"+marker_window+" | extend Message=tostring(column_ifexists('Log',column_ifexists('Log_s',''))) | summarize Imports=countif(Message startswith 'MARKING_IMPORT '), Metadata=countif(Message startswith 'DEPENDENCY_METADATA '), Complete=countif(Message == 'PASS CPU MARKING DEPENDENCY AUDIT')",cols)
    if rr and len(rr)==1 and all(type(v) is int and v>=0 for v in rr[0]):print("MARKER window counts only; not accepted as execution evidence "+json.dumps(dict(zip(cols,rr[0])),separators=(",",":")),flush=True)
    need(messages is not None and len(messages)>0,"linked console not yet available; requery only")
    mount_absent=messages.count("PASS CPU MODEL MOUNT absent")
    mount_ro=messages.count("PASS CPU MODEL MOUNT inherited-readonly")
    print("MOUNT GUARD absent="+str(mount_absent)+" inherited-readonly="+str(mount_ro),flush=True)
    isolated=messages.count("PASS CPU IMPORT PROBE ISOLATION")
    blocked=messages.count("BLOCKED CPU IMPORT PROBE; NO RAW DATA")
    print("ISOLATION markers "+str(isolated)+" blocked "+str(blocked),flush=True)
    seen={};metadata=None;unavailable=0
    def validate_metadata(v):
        need(isinstance(v,dict) and set(v)=={"modules","seedMetadataAbsent","visited","requirementsExamined","issues","unknownIssueCount"},"metadata schema")
        m=v["modules"];need(isinstance(m,dict) and set(m)==set(i.ROOTS) and all(isinstance(x,str) and x in ("present","absent","unavailable") for x in m.values()),"module presence schema")
        absent=v["seedMetadataAbsent"];need(isinstance(absent,list) and all(isinstance(x,str) and x in i.SEEDS for x in absent) and len(set(absent))==len(absent),"seed metadata schema")
        for k,maximum in (("visited",100),("requirementsExamined",2000),("unknownIssueCount",2000)):
            need(type(v[k]) is int and 0<=v[k]<=maximum,"metadata count bound")
        issues=v["issues"];need(isinstance(issues,list) and len(issues)<=100,"issue bound")
        seen_issues=set()
        for q in issues:
            need(isinstance(q,dict) and set(q)=={"parent","dependency","status"} and all(isinstance(x,str) for x in q.values()) and q["parent"] in i.KNOWN and q["dependency"] in i.KNOWN and q["status"] in ("missing","version-mismatch"),"issue allowlist")
            row=(q["parent"],q["dependency"],q["status"]);need(row not in seen_issues,"duplicate issue");seen_issues.add(row)
    for msg in messages:
        if msg.startswith("MARKING_IMPORT "):
            v=json.loads(msg[len("MARKING_IMPORT "):])
            need(isinstance(v,dict) and type(v.get("target")) is int and 0<=v["target"]<len(i.TARGETS) and v["target"] not in seen,"target identity")
            idx=v["target"]
            need(i.valid_record(v,idx) or (set(v)=={"target","status","chain"} and v["status"] in ("timeout","invalid","process-failed") and v["chain"]==[]),"marking import record")
            seen[idx]=v
            print("IMPORT "+i.TARGETS[idx][0]+" "+json.dumps(v,sort_keys=True,separators=(",",":")),flush=True)
        elif msg.startswith("DEPENDENCY_METADATA "):
            need(metadata is None,"duplicate metadata")
            v=json.loads(msg[len("DEPENDENCY_METADATA "):]);validate_metadata(v);metadata=v
            print("METADATA "+json.dumps(v,sort_keys=True,separators=(",",":")),flush=True)
        elif msg=="HOLD DEPENDENCY_METADATA unavailable":unavailable+=1
    print("RESULT passed="+str(sum(x["status"]=="passed" for x in seen.values()))+" failed="+str(sum(x["status"]=="failed" for x in seen.values()))+" incomplete="+str(sum(x["status"] not in ("passed","failed") for x in seen.values()))+" of "+str(len(i.TARGETS)),flush=True)
    need(mount_absent+mount_ro==1 and isolated==1 and blocked==0 and messages.count("PASS CPU MARKING DEPENDENCY AUDIT")==1 and set(seen)==set(range(len(i.TARGETS))) and ((metadata is not None and unavailable==0) or (metadata is None and unavailable==1)) and status=="Succeeded","incomplete diagnostic evidence; requery only")
    print("PASS complete marking probe envelopes collected; individual import outcomes separate from execution status; no GPU or inference acceptance",flush=True)
    if metadata is None:print("HOLD transitive metadata unavailable",flush=True)
if __name__=="__main__":
    try:main()
    except (KeyError,ValueError,TypeError):raise SystemExit("BLOCKED unexpected result shape; no replay") from None
