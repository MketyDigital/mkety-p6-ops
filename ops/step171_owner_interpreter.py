"""One owner-authorized ACR repair build. No job deployment or GPU.
An exclusive receipt plus live tag/run-history checks prevent routine replay.
No raw Azure logs, credentials, or model data emitted.
"""
import hashlib,json,os,re,shutil,subprocess,sys,tempfile,time,urllib.request
from pathlib import Path
REV="78fcdab941178ec759e799820a98ea37b1fb90e2"
FILES=[["step90_gpu.py","a9ab2477f44abfa0f5c68dff0715b351ef9d96a0"],["step104_import_probe.py","6193ad547de0f2521034eaf5678b2223985d3985"],["step104_cpu_preview.py","e75d19717117a83b5f094cf90d03c9b040d6a2d6"],["step142_command_audit.py","4f46fe6844cb3c90d3073c1d8ae94c0bc45b0d62"],["step151_build_preview.py","4ae0a08f527c8f61360ca729497c0670117e3be1"],["step149_requests_repair.py","8ca1389e629cf9ca5bef8768ac7eda0d152ac72b"],["step166_dependency_bundle.py","0d1b8f9383a49465653f0830ed0e883830055780"],["step144_marking_probe.py","1c02ac959d28656c8414253b5de8f8d8d223b82e"],["step169_temporary_installer.py","7f20c250aaa94b5d732625a045af1a230979f046"],["step171_verify_launcher.py","4c286c5f3082f0761fc60bc1a56737b503a4e8e0"],["step171_repair_smoke.py","7df479142f58911ccbfde1f7008ce6dec381302f"],["step171_interpreter_candidate.Dockerfile","d2d55b86463e4af326e601216805130700cdce8c"]]
WHEEL="requests-2.34.2-py3-none-any.whl"
WHEEL_SHA="2a0d60c172f83ac6ab31e4554906c0f3b3588d37b5cb939b1c061f4907e278e0"
URL="https://files.pythonhosted.org/packages/a0/f4/c67b0b3f1b9245e8d266f0f112c500d50e5b4e83cb6f3b71b6528104182a/"+WHEEL
CONFIRM="BUILD-ONE-INTERPRETER-REPAIR"
TAG="p6-requests-2342-fd5ca5f-v5"
TASK="""version: v1.1.0
steps:
  - build: --no-cache --platform linux/amd64 -t $Registry/studio-ltx-runtime:p6-requests-2342-fd5ca5f-v5 -f Dockerfile .
    id: repair
    env:
      - DOCKER_BUILDKIT=1
    timeout: 780
    retries: 0
    ignoreErrors: false
  - push:
      - $Registry/studio-ltx-runtime:p6-requests-2342-fd5ca5f-v5
    when:
      - repair
    timeout: 120
    ignoreErrors: false
"""
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kw):return None
opener=urllib.request.build_opener(NoRedirect())
def need(ok,label):
    if not ok:raise SystemExit("BLOCKED "+label)
def fetch(url,cap):
    try:
        with opener.open(url,timeout=40) as r:
            need(r.status==200,"source HTTP status")
            raw=r.read(cap+1);need(0<len(raw)<=cap,"source size")
            return raw
    except OSError:raise SystemExit("BLOCKED pinned download unavailable") from None
def prepare(root):
    for name,blob in FILES:
        data=fetch("https://raw.githubusercontent.com/MketyDigital/mkety-p6-ops/"+REV+"/ops/"+name,65536)
        need(hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()==blob,"pinned source mismatch")
        if name.endswith(".py"):compile(data,name,"exec")
        (root/name).write_bytes(data)
    data=fetch(URL,200000)
    need(hashlib.sha256(data).hexdigest()==WHEEL_SHA,"public wheel checksum")
    context=root/"context";context.mkdir(mode=0o700)
    for name in ("step169_temporary_installer.py","step149_requests_repair.py","step166_dependency_bundle.py","step104_import_probe.py","step144_marking_probe.py","step171_repair_smoke.py","step171_verify_launcher.py"):
        shutil.copyfile(root/name,context/name)
    shutil.copyfile(root/"step171_interpreter_candidate.Dockerfile",context/"Dockerfile")
    (context/WHEEL).write_bytes(data)
    for filename,digest,path in (
        ("charset_normalizer-3.5.3-py3-none-any.whl","96e268b0cbda016ac519513294fcd17032264085b600abaac58b93049477e132","d2/0d/07ab8eb9b7015274353eac2add4067bde1ab1b51912bbae505392905eedd"),
        ("urllib3-2.8.1-py3-none-any.whl","12e17a1ecf5a4b92c85b50e43c624b039033bf0ffadb98f77cd8e53fa57b0435","2a/6c/4df62db7d535c9b55abf7dfc92f86f15234eb82f7f45ce9ffc2be9f70743"),
    ):
        data=fetch("https://files.pythonhosted.org/packages/"+path+"/"+filename,300000)
        need(hashlib.sha256(data).hexdigest()==digest,"supporting wheel checksum")
        (context/filename).write_bytes(data)
    data=fetch("https://files.pythonhosted.org/packages/d7/7a/63547a792a12148882205d79e07644091d5b7690f40c2bb9d41452a8bdc2/installer-1.1.0-py3-none-any.whl",600000)
    need(hashlib.sha256(data).hexdigest()=="f55f5728ff61d3dd54dbc5a397cf3f7307cb64b180c20b72afbebf01c9e2c8a0","temporary installer checksum")
    (context/"installer-1.1.0-py3-none-any.whl").write_bytes(data)
    files=sorted(context.iterdir())
    need(len(files)==12 and all(p.is_file() and not p.is_symlink() for p in files),"exact context")
    print("PASS immutable source blobs and public wheel; context files "+str(len(files))+" bytes "+str(sum(p.stat().st_size for p in files)),flush=True)
    (context/"acr-task.yaml").write_text(TASK,encoding="utf-8")
    need(len(list(context.iterdir()))==13,"exact task context")
    print("PASS consolidated three-wheel BuildKit context verified",flush=True)
    return context
def prior_history(a,sub,tag):
    runs=a.az(["acr","task","list-runs","--registry","mketyprodacr","--subscription",sub,"--top","100"])
    expected={"ds1":"Failed","ds2":"Succeeded","ds3":"Succeeded","ds4":"Failed","ds5":"Succeeded","ds6":"Failed","ds7":"Failed","ds8":"Succeeded","ds9":"Succeeded","dsa":"Succeeded","dsb":"Failed","dsc":"Failed","dsd":"Failed","dse":"Failed"}
    need(isinstance(runs,list) and len(runs)==len(expected) and all(isinstance(x,dict) for x in runs) and {x.get("runId"):x.get("status") for x in runs}==expected,"original fourteen ACR runs changed; inspect only")
    tags=a.az(["acr","repository","show-tags","--name","mketyprodacr","--repository",a.REPO,"--subscription",sub])
    need(isinstance(tags,list) and tag==TAG and TAG not in tags and "p6-requests-2342-fd5ca5f-v1" not in tags and "p6-requests-2342-fd5ca5f-v2" not in tags and "p6-requests-2342-fd5ca5f-v3" not in tags and "p6-requests-2342-fd5ca5f-v4" not in tags,"candidate tag already exists or inventory unavailable")
    print("PASS reconciled original fourteen ACR runs and absent candidate tags; no replay of an accepted build",flush=True)
def build_command(context,tag,sub):
    context=context.resolve(strict=True)
    task=(context/"acr-task.yaml").resolve(strict=True)
    dockerfile=(context/"Dockerfile").resolve(strict=True)
    need(tag==TAG and context.is_dir() and task.parent==dockerfile.parent==context and task.is_file() and dockerfile.is_file() and not (context/"acr-task.yaml").is_symlink() and not (context/"Dockerfile").is_symlink() and task.read_text()==TASK,"exact local task and Dockerfile")
    return ["az","acr","run","--registry","mketyprodacr","--resource-group","mkety-shared-prod-rg","--subscription",sub,"--file","acr-task.yaml","--platform","linux/amd64","--timeout","900","--no-wait","--only-show-errors","-o","json",str(context)]
def classify_failure(stdout,stderr):
    # No raw CLI strings, storage URLs, tokens or environment values printed.
    text=(str(stdout)[-65536:]+"\n"+str(stderr)[-65536:]).lower()
    rules={
        "local-dockerfile-not-found":("unable to find","dockerfile"),
        "argument-rejected":("unrecognized arguments",),
        "authorization-denied":("authorizationfailed",),
        "authentication-failed":("authenticationfailed",),
        "forbidden":("forbidden",),
        "source-upload-failed":("failed to upload",),
        "registry-not-found":("registrynotfound",),
        "quota-or-limit":("quotaexceeded",),
        "throttled":("toomanyrequests",),
        "service-unavailable":("serviceunavailable",),
        "network-timeout":("timed out",),
        "build-conflict":("conflict",),
    }
    hits=[name for name,parts in rules.items() if all(part in text for part in parts)]
    return hits or ["unclassified"]
def collect(a,sub):
    # Only read the single new run; never resubmit on failure or timeout.
    previous={"ds1","ds2","ds3","ds4","ds5","ds6","ds7","ds8","ds9","dsa","dsb","dsc","dsd","dse"}
    end=time.monotonic()+960;rid=None;status=None
    while time.monotonic()<end:
        rows=a.az(["acr","task","list-runs","--registry","mketyprodacr","--subscription",sub,"--top","100"])
        if isinstance(rows,list):
            hist={x.get("runId"):x for x in rows}
            need(previous<=set(hist) and len(hist)<=15 and len(hist)==len(rows),"unexpected run history; no replay")
            new=set(hist)-previous
            if new:
                exact=next(iter(new));need(isinstance(exact,str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",exact),"new run identity")
                need(rid is None or exact==rid,"run identity changed")
                if rid is None:print("BUILD RUN "+exact,flush=True)
                rid=exact
                state=hist[rid].get("status")
                need(state in ("Succeeded","Failed","Canceled","Cancelled","Error","Timeout","Queued","Started","Running","Pending","Preparing"),"unexpected build state")
                if state!=status:print("BUILD STATUS "+state,flush=True)
                status=state
                if status in ("Succeeded","Failed","Canceled","Cancelled","Error","Timeout"):break
        time.sleep(15)
    if rid is None or status not in ("Succeeded","Failed","Canceled","Cancelled","Error","Timeout"):
        print("HOLD terminal build result not recovered; never resubmit",flush=True);return
    try:
        with tempfile.TemporaryFile() as log:
            r=subprocess.run(["az","acr","task","logs","--registry","mketyprodacr","--run-id",rid,"--subscription",sub,"--no-format"],stdout=log,stderr=log,timeout=90)
            if r.returncode or log.tell()>4*1024*1024:
                print("HOLD build log retrieval unavailable or exceeds bound",flush=True);return
            log.seek(0);raw=log.read().decode("utf-8",errors="replace")
    except (OSError,subprocess.TimeoutExpired):
        print("HOLD build log retrieval unavailable",flush=True);return
    for label,marker in (
        ("three-wheels","PASS three pinned public wheels"),
        ("closure","PASS planned repair closure complete"),
        ("installer","PASS offline wheel installation without pip or permanent installer"),
        ("inventory","PASS exact three distribution additions"),
        ("interpreter-record","PASS interpreter fingerprint recorded"),
        ("interpreter-launch","PASS installer-selected Python retained"),
        ("interpreter-clean","PASS clean nonroot interpreter"),
        ("smoke-start","PASS repair smoke startup"),
        ("imports","PASS repair smoke 29/29"),
    ):print("BUILD_GATE "+label+" "+str(marker in raw),flush=True)
    for label,marker in (
        ("dependency-gate","BLOCKED consolidated dependency gate"),
        ("import-gate","BLOCKED repair import checks failed"),
        ("temporary-installer-gate","BLOCKED temporary wheel installer gate"),
        ("interpreter-gate","BLOCKED interpreter"),
        ("packaging-startup","No module named 'packaging'"),
        ("smoke-child","BLOCKED child"),
        ("smoke-startup","BLOCKED build import verification"),
        ("pip-missing","No module named pip"),
        ("externally-managed","externally-managed-environment"),
        ("builder-network","the --network option requires BuildKit"),
        ("build-timeout","context deadline exceeded"),
    ):
        if marker.lower() in raw.lower():print("BUILD_ERROR "+label,flush=True)
    # Fixed metadata counts only, not private distribution names.
    for line in raw.splitlines():
        m=re.search(r"METADATA (prior issues [0-9]{1,6} projected remaining [0-9]{1,6}|remaining pre-existing issues [0-9]{1,6} resolved [0-9]{1,6})\s*$",line)
        if m:print("METADATA "+m.group(1),flush=True)
    # Print only validated failed import envelopes with fixed public names.
    allowed_roots={"requests","urllib3","charset_normalizer","certifi","idna","decord","cv2","omegaconf","torch","torchvision","torchaudio","transformers","videoseal","audioseal","numpy","scipy","tqdm","ltx_core","ltx_pipelines","unknown"}
    kinds={"ModuleNotFoundError","ImportError","AttributeError","RuntimeError","OSError","ValueError","TypeError","other"}
    seen=set()
    for line in raw.splitlines():
        hit=re.search(r"REPAIR_IMPORT (\{.{1,2048}\})\s*$",line)
        if not hit:continue
        try:v=json.loads(hit.group(1))
        except ValueError:continue
        if not (isinstance(v,dict) and set(v)=={"index","status","chain"} and type(v["index"]) is int and 0<=v["index"]<29 and v["status"] in ("passed","failed") and isinstance(v["chain"],list) and len(v["chain"])<=6):continue
        if not all(isinstance(c,dict) and set(c)=={"kind","dependency"} and all(isinstance(x,str) for x in c.values()) and c["kind"] in kinds for c in v["chain"]):continue
        if (v["status"]=="passed")!=(not v["chain"]):continue
        idx=v["index"]
        if idx in seen:continue
        seen.add(idx)
        if v["status"]=="failed":print("IMPORT_FAILURE target="+str(idx)+" "+json.dumps([{"kind":c["kind"],"dependency":c["dependency"] if c["dependency"] in allowed_roots else "unknown"} for c in v["chain"]],separators=(",",":")),flush=True)
    targets=re.findall(r"REPAIR_TARGET ([0-9]{1,2})\s*$",raw,re.M)
    print("IMPORT_TARGETS started "+str(len(set(x for x in targets if 0<=int(x)<29))),flush=True)
    print("IMPORT_RECORDS "+str(len(seen)),flush=True)
    print("FINAL BUILD "+rid+" "+status+"; no deployment or replay",flush=True)
def main():
    need(len(sys.argv)==1,"no arguments")
    with tempfile.TemporaryDirectory(prefix="mkety-requests-repair-") as tmp:
        root=Path(tmp);context=prepare(root)
        sys.path.insert(0,str(root))
        import step90_gpu as g
        import step151_build_preview as p
        import step142_command_audit as audit
        acct=g.cli(["account","show"])
        need(acct.get("id")==g.SUB and acct.get("state")=="Enabled" and isinstance(acct.get("tenantId"),str),"select exact Startup Credits subscription")
        os.environ["SUB"]=g.SUB;os.environ["TENANT"]=acct["tenantId"]
        receipt=Path.home()/".mkety-p6-step171-interpreter-build"
        need(not os.path.lexists(receipt),"prior receipt exists; inspect, never repeat")
        prior_history(audit,g.SUB,TAG)
        p.TAG=TAG
        before=p.state()
        print("PLAN corrected candidate tag "+TAG+"; prior v1/v2/v3/v4 tags remain absent",flush=True)
        argv=build_command(context,TAG,g.SUB)
        print("PASS exact local task/Dockerfile and explicit context working directory",flush=True)
        print("PLAN one paid ACR BuildKit task; build 780s, push 120s, requested run timeout 900s, not a billing ceiling. Publish candidate only if consolidated closure, exact three-package inventory delta and 29 imports pass. No GPU/job changes.",flush=True)
        print("NOTE dse passed exact installation/inventory but clean PATH selected an unverified interpreter. This candidate verifies the installation interpreter and module origins before and after cleanup. Actual private-image smoke remains unverified. A failed build may incur charges. Do not retry automatically.",flush=True)
        need(sys.stdin.isatty(),"interactive owner terminal required")
        need(input("Type "+CONFIRM+" to authorize exactly one ACR build: ").strip()==CONFIRM,"not authorized")
        prior_history(audit,g.SUB,TAG)
        need(p.state()==before,"admission changed; no build")
        fd=os.open(receipt,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"w") as out:
            json.dump({"tag":TAG,"state":"submission-intent-no-retry","preflight":before,"sourceRevision":REV},out,separators=(",",":"));out.flush();os.fsync(out.fileno())
        try:r=subprocess.run(argv,cwd=str(context),capture_output=True,text=True,timeout=180)
        except (OSError,subprocess.TimeoutExpired):raise SystemExit("BLOCKED build submission uncertain; inspect ACR history, never retry") from None
        if r.returncode!=0:
            print("SUBMISSION exit="+str(r.returncode)+" classified="+",".join(classify_failure(r.stdout,r.stderr)),flush=True)
            raise SystemExit("BLOCKED ACR submission failed or uncertain; inspect history, never retry")
        try:body=json.loads(r.stdout);run=body.get("runId") if isinstance(body,dict) else None
        except ValueError:run=None
        print("PASS ACR build command returned success; inspect actual run before acceptance; never repeat",flush=True)
        if isinstance(run,str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",run):print("BUILD RUN "+run,flush=True)
        print("CANDIDATE TAG "+TAG,flush=True)
        print("No deployment, GPU start or role grant performed.",flush=True)
        collect(audit,g.SUB)
if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,TypeError):raise SystemExit("BLOCKED unexpected response; no replay") from None
