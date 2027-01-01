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
    d=matches[0].get("digest");need(d=="sha256:16baf6f2a3c6a0703790ee27065e992a7815b5ad14889653680f718dd44f585d","exact verified candidate digest")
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
    # Docker legacy config emits zero-valued fields which BuildKit omits.
    # Only these documented inert defaults are eligible for normalization.
    defaults={"Hostname":"","Domainname":"","AttachStdin":False,"AttachStdout":False,"AttachStderr":False,"Tty":False,"OpenStdin":False,"StdinOnce":False,"Image":"","NetworkDisabled":False,"MacAddress":""}
    known=set(defaults)|{"Env","User","Entrypoint","Cmd","WorkingDir","Labels","ExposedPorts","Volumes","Healthcheck","StopSignal","Shell","OnBuild","ArgsEscaped"}
    diff=sorted(k for k in set(oldcfg)|set(newcfg) if oldcfg.get(k)!=newcfg.get(k))
    print("CONFIG differing keys "+str(len(diff)),flush=True)
    for k in diff:
        if k not in known:continue
        x,y=oldcfg.get(k),newcfg.get(k)
        inert=k in defaults and (x is None or type(x)==type(defaults[k]) and x==defaults[k]) and (y is None or type(y)==type(defaults[k]) and y==defaults[k])
        print("CONFIG "+k+" old-present="+str(k in oldcfg)+" new-present="+str(k in newcfg)+" inert-default="+str(inert),flush=True)
    # Legacy Image may be a parent image identifier, not a runtime setting.
    # Do not normalize nonempty Image or any unknown difference automatically.
    need(set(diff)=={"AttachStderr","AttachStdin","AttachStdout","Domainname","Hostname","Image","OpenStdin","StdinOnce","Tty"},"exact nine reviewed legacy keys")
    # Moby API v1.46/v1.50 changelog: Image is not an image runtime
    # config field; container creation selects the image externally.
    # Permit only removal of a bounded legacy reference, never a change
    # to a functional field or addition of any new config value.
    legacy=oldcfg.get("Image")
    need(isinstance(legacy,str) and re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}",legacy) is not None and "Image" not in newcfg,"legacy parent reference shape")
    print("CONFIG legacy Image reference removed; digest-shaped, not runtime setting",flush=True)
    need(all(k=="Image" or k in defaults and (oldcfg.get(k) is None or type(oldcfg[k])==type(defaults[k]) and oldcfg[k]==defaults[k]) and (newcfg.get(k) is None or type(newcfg[k])==type(defaults[k]) and newcfg[k]==defaults[k]) for k in diff),"non-default config difference; review before use")
    need(all(oldcfg.get(k)==newcfg.get(k) for k in ("Env","User","Entrypoint","Cmd","WorkingDir","Labels","ExposedPorts","Volumes","Healthcheck","StopSignal","Shell","OnBuild","ArgsEscaped")),"runtime configuration drift")
    need(bc.get("rootfs",{}).get("type")==cc.get("rootfs",{}).get("type")=="layers","rootfs type")
    oldroots=bc["rootfs"]["diff_ids"];newroots=cc["rootfs"]["diff_ids"]
    need(len(oldroots)==23 and len(newroots)==len(cand) and newroots[:23]==oldroots,"rootfs diff-id prefix")
    print("PASS all functional runtime config preserved; only reviewed legacy non-runtime fields omitted",flush=True)
    print("CANDIDATE "+d+" added layers "+str(len(extra))+" compressed bytes "+str(sum(y["size"] for y in extra)),flush=True)
    import io,tarfile,posixpath
    allowed_roots=("requests","charset_normalizer","urllib3","requests-2.34.2.dist-info","charset_normalizer-3.5.3.dist-info","urllib3-2.8.1.dist-info")
    counts={"package":0,"repair-context":0,"receipt":0,"smoke":0,"whiteout":0,"directories":0,"normalizer-entrypoint":0,"other":0}
    for i,layer in enumerate(extra):
        size=layer["size"];need(0<size<=4*1024*1024,"small added layer bound")
        raw=a.request("https://"+a.REG+"/v2/"+a.REPO+"/blobs/"+layer["digest"],token=token,limit=size,blob=True)
        need(raw is not None and a.sha(raw)==layer["digest"],"added layer digest")
        with tarfile.open(fileobj=io.BytesIO(raw),mode="r:*") as tar:
            total=0;n=0
            for m in tar:
                n+=1;total+=m.size
                need(n<=3000 and total<=16*1024*1024 and m.size>=0,"added layer expansion bound")
                name=m.name.removeprefix("./").strip("/")
                need(not m.name.startswith("/") and ".." not in name.split("/") and not m.issym() and not m.islnk(),"added layer path/type")
                if m.isdir():counts["directories"]+=1;continue
                need(m.isfile(),"unexpected added layer entry type")
                if name.startswith("tmp/p6-requests-repair/"):counts["repair-context"]+=1
                elif name=="tmp/.wh.p6-requests-repair":counts["whiteout"]+=1
                elif name=="tmp/p6-repair-python.sha256":
                    counts["receipt"]+=1;need(m.size==65 and re.fullmatch(rb"[0-9a-f]{64}\n",tar.extractfile(m).read()) is not None,"fingerprint receipt")
                elif name=="tmp/p6-repair-verified.py":counts["smoke"]+=1
                elif any("/site-packages/"+r+"/" in "/"+name for r in allowed_roots):counts["package"]+=1
                elif name.endswith("/bin/normalizer"):
                    # charset-normalizer declares the console script normalizer.
                    # PyPA installer generates this launcher; require its exact
                    # known import and no arbitrary code or setuid bits.
                    need(0<m.size<=2048 and not m.mode&0o6000 and m.mode&0o111,"console script metadata")
                    content=tar.extractfile(m).read()
                    shebang,sep,body=content.partition(b"\n")
                    need(sep==b"\n" and re.fullmatch(rb"#!/[a-zA-Z0-9_./-]+/python(?:3(?:\.[0-9]+)?)?",shebang) is not None,"normalizer interpreter")
                    need(posixpath.dirname(shebang[2:].decode()).strip("/")==posixpath.dirname(name),"normalizer interpreter directory")
                    expected=('# -*- coding: utf-8 -*-\nimport re\nimport sys\nfrom charset_normalizer.cli import cli_detect\nif __name__ == "__main__":\n    sys.argv[0] = re.sub(r"(-script\\.pyw|\\.exe)?$", "", sys.argv[0])\n    sys.exit(cli_detect())\n').encode()
                    need(body==expected,"exact PyPA installer1.1.0 launcher template")
                    counts["normalizer-entrypoint"]+=1
                else:
                    counts["other"]+=1
                    # Fixed structural hints only, never an unreviewed pathname.
                    print("LAYER unclassified entry layer="+str(i)+" bytes="+str(m.size)+" bin="+str("/bin/" in "/"+name)+" whiteout="+str(posixpath.basename(name).startswith(".wh."))+" normalizer="+str(posixpath.basename(name)=="normalizer"),flush=True)
    print("LAYER bounded entry categories "+json.dumps(counts,sort_keys=True,separators=(",",":")),flush=True)
    need(counts["other"]==0 and counts["package"]>0 and counts["receipt"]==1 and counts["smoke"]==1 and counts["normalizer-entrypoint"]<=1,"unexpected added files; inspect before use")
    print("PASS bounded added layer contents match reviewed repair scope; no model data read",flush=True)
    print("HOLD candidate not deployed; functional generation and billing admission remain",flush=True)
if __name__=="__main__":
    try:main()
    except (KeyError,TypeError,ValueError):raise SystemExit("BLOCKED unexpected build result; no replay") from None
