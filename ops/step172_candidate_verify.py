"""Read-only verification of one submitted repair build. No build, pull of base layers, or deployment."""
import json,os,re,subprocess,urllib.parse
import step90_gpu as g
import step142_command_audit as a
TAG="p6-requests-2342-fd5ca5f-v5"
need=g.require
OLD={"ds1":"Failed","ds2":"Succeeded","ds3":"Succeeded","ds4":"Failed","ds5":"Succeeded","ds6":"Failed","ds7":"Failed","ds8":"Succeeded","ds9":"Succeeded","dsa":"Succeeded","dsb":"Failed","dsc":"Failed","dsd":"Failed","dse":"Failed"}
def logs(rid):
    # Capture bounded sanitized classifications, never print raw Azure logs.
    # CLI log access may be unavailable under existing Reader.
    import tempfile
    with tempfile.TemporaryFile() as f:
        try:r=subprocess.run(["az","acr","task","logs","--registry","mketyprodacr","--run-id",rid,"--subscription",g.SUB,"--only-show-errors"],stdout=f,stderr=f,timeout=90)
        except (OSError,subprocess.TimeoutExpired):
            print("HOLD build logs unavailable or timed out",flush=True);return
        if r.returncode or f.tell()>4*1024*1024:
            print("HOLD build logs unavailable or exceed bound",flush=True);return
        f.seek(0);s=f.read().decode("utf-8",errors="replace")
    for key,marker in (("wheel","PASS exact public requests wheel checksum"),("closure","PASS existing dependency closure compatible"),("inventory","PASS requests is sole distribution addition"),("smoke","PASS repair smoke 29/29")):
        print("BUILD_GATE "+key+" "+str(any(line.strip().endswith(marker) if key=="smoke" else marker in line for line in s.splitlines())),flush=True)
    for label,patterns in {
        "builder-network-option":("unknown flag: network","the --network option requires buildkit"),
        "base-closure-incomplete":("BLOCKED wheel or base compatibility gate",),
        "inventory-mismatch":("BLOCKED dependency inventory comparison",),
        "import-check-failure":("BLOCKED repair import checks failed",),
        "pip-unavailable":("no module named pip",),
        "build-timeout":("context deadline exceeded",),
    }.items():
        if any(p.lower() in s.lower() for p in patterns):print("BUILD_ERROR "+label,flush=True)
    import step151_repair_smoke as smoke
    from step144_marking_probe import SAFE_ROOTS,KINDS
    records={}
    for line in s.splitlines():
        hit=re.search(r"REPAIR_IMPORT (\{.{1,2048}\})\s*$",line)
        if not hit:continue
        try:v=json.loads(hit.group(1))
        except ValueError:continue
        if not (isinstance(v,dict) and set(v)=={"index","status","chain"} and type(v["index"]) is int and 0<=v["index"]<len(smoke.TARGETS) and v["status"] in ("passed","failed") and isinstance(v["chain"],list) and len(v["chain"])<=6):continue
        if not all(isinstance(c,dict) and set(c)=={"kind","dependency"} and all(isinstance(x,str) for x in c.values()) and c["kind"] in KINDS and c["dependency"] in SAFE_ROOTS|{"unknown"} for c in v["chain"]):continue
        if (v["status"]=="passed")!= (not v["chain"]):continue
        idx=v["index"]
        need(idx not in records or records[idx]==v,"conflicting smoke record")
        records[idx]=v
    for idx,v in sorted(records.items()):print("IMPORT "+smoke.TARGETS[idx][0]+" "+json.dumps(v,separators=(",",":")),flush=True)
    print("RESULT validated build import records "+str(len(records))+" passed "+str(sum(v["status"]=="passed" for v in records.values())),flush=True)
def main():
    acct=g.cli(["account","show"]);need(acct.get("id")==g.SUB==os.environ["SUB"] and acct.get("tenantId")==os.environ["TENANT"],"approved subscription")
    cpu=g.arm_get(g.CPU);gpu=g.arm_get(g.GPU)
    need(g.container(gpu).get("image")==g.IMAGE and g.payload(g.container(gpu))=="455b01d0180649d0e1ada02f457cdcbdf6fa015b7bc2ae87835e7c4c3a16b9cd","unchanged deployed GPU image")
    g.hist(g.CPU,11,11);g.hist(g.GPU,7,1)
    rows=a.az(["acr","task","list-runs","--registry","mketyprodacr","--subscription",g.SUB,"--top","100"])
    need(isinstance(rows,list) and len(rows)==15,"exact one new ACR run not established")
    hist={x.get("runId"):x for x in rows};need(len(hist)==15 and all(hist.get(k,{}).get("status")==v for k,v in OLD.items()),"original fourteen runs unchanged")
    rid=next(iter(set(hist)-set(OLD)));need(isinstance(rid,str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",rid),"new run identity")
    need(rid=="dsf","exact owner-reported run");x=hist[rid];status=x.get("status");need(status in ("Succeeded","Failed","Canceled","Cancelled","Error","Timeout","Queued","Started","Running","Pending","Preparing"),"run state")
    print("RUN "+rid+" "+status,flush=True)
    images=x.get("outputImages") or []
    matches=[y for y in images if isinstance(y,dict) and y.get("repository")==a.REPO and y.get("tag")==TAG]
    if status not in ("Succeeded","Failed","Canceled","Cancelled","Error","Timeout"):
        print("HOLD build not terminal; no replay",flush=True);return
    # Owner screenshot establishes build gates; existing Reader cannot retrieve ACR logs.
    for k in ("createTime","startTime","finishTime"):
        t=x.get(k)
        if isinstance(t,str) and re.fullmatch(r"20[0-9]{2}-[0-9T:.+Z-]{10,40}",t):print("TIME "+k+" "+t,flush=True)
    if status!="Succeeded":
        print("HOLD candidate build failed; no image acceptance",flush=True);return
    if not matches:
        detail=a.az(["acr","task","show-run","--registry","mketyprodacr","--run-id",rid,"--subscription",g.SUB])
        need(isinstance(detail,dict) and detail.get("runId")==rid and detail.get("status")=="Succeeded","exact run detail")
        matches=[y for y in (detail.get("outputImages") or []) if isinstance(y,dict) and y.get("repository")==a.REPO and y.get("tag")==TAG]
    need(len(matches)==1,"exact output image identity")
    d=matches[0].get("digest");need(a.valid_digest(d) and d!=a.DIGEST,"new immutable digest")
    login=a.az(["acr","login","--name","mketyprodacr","--subscription",g.SUB,"--expose-token"])
    need(login and login.get("loginServer")==a.REG and isinstance(login.get("accessToken"),str),"registry auth")
    form=urllib.parse.urlencode({"grant_type":"refresh_token","service":a.REG,"scope":"repository:"+a.REPO+":pull","refresh_token":login["accessToken"]}).encode()
    raw=a.request("https://"+a.REG+"/oauth2/token",method="POST",data=form);need(raw is not None,"pull token")
    token=json.loads(raw).get("access_token");need(isinstance(token,str) and bool(token),"pull token")
    def manifest(ref):
        raw=a.request("https://"+a.REG+"/v2/"+a.REPO+"/manifests/"+ref,token=token,accept="application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json")
        need(raw is not None,"manifest available")
        return a.sha(raw),json.loads(raw)
    bd,b=manifest(a.DIGEST);cd,c=manifest(TAG);need(bd==a.DIGEST and cd==d,"tag and exact run digest")
    base=b.get("layers",[]);cand=c.get("layers",[])
    need(len(base)==23 and len(base)<len(cand)<=len(base)+8 and cand[:len(base)]==base,"exact base layer prefix")
    extra=cand[len(base):]
    need(all(a.valid_digest(y.get("digest")) and type(y.get("size")) is int and y["size"]>=0 for y in extra) and sum(y["size"] for y in extra)<=64*1024*1024,"bounded new layers")
    def config(m):
        z=m["config"];need(a.valid_digest(z.get("digest")) and type(z.get("size")) is int and 0<z["size"]<=262144,"config metadata")
        raw=a.request("https://"+a.REG+"/v2/"+a.REPO+"/blobs/"+z["digest"],token=token,limit=z["size"],blob=True)
        need(raw is not None and a.sha(raw)==z["digest"],"config digest");return json.loads(raw)
    bc,cc=config(b),config(c)
    need(bc.get("os")==cc.get("os")=="linux" and bc.get("architecture")==cc.get("architecture")=="amd64","platform")
    oldcfg=bc.get("config",{});newcfg=cc.get("config",{})
    diff=sorted(k for k in set(oldcfg)|set(newcfg) if oldcfg.get(k)!=newcfg.get(k))
    print("CONFIG differing keys "+str(len(diff))+" known "+",".join(k for k in diff if k in ("Env","User","Entrypoint","Cmd","WorkingDir","Labels","ExposedPorts","Volumes","Healthcheck","StopSignal","Shell","OnBuild","ArgsEscaped")),flush=True)
    print("CANDIDATE "+d+" added layers "+str(len(extra))+" compressed bytes "+str(sum(y["size"] for y in extra)),flush=True)
    need(not diff,"runtime config differs; inspect before acceptance")
    print("PASS exact run output, immutable digest, original layer prefix and runtime config preserved",flush=True)
    print("CANDIDATE "+d+" added layers "+str(len(extra))+" compressed bytes "+str(sum(y["size"] for y in extra)),flush=True)
    print("HOLD candidate not deployed; separate layer and functional acceptance required",flush=True)
if __name__=="__main__":
    try:main()
    except (KeyError,TypeError,ValueError):raise SystemExit("BLOCKED unexpected build result; no replay") from None
