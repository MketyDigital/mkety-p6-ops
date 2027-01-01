"""One owner-authorized ACR repair build. No job deployment or GPU.
An exclusive receipt plus live tag/run-history checks prevent routine replay.
No raw Azure logs, credentials, or model data emitted.
"""
import hashlib,json,os,re,shutil,subprocess,sys,tempfile,urllib.request
from pathlib import Path
REV="1b0e9d9fd4b984535009bd73b21ca9bb6951c082"
FILES=[["step90_gpu.py","a9ab2477f44abfa0f5c68dff0715b351ef9d96a0"],["step104_import_probe.py","6193ad547de0f2521034eaf5678b2223985d3985"],["step104_cpu_preview.py","e75d19717117a83b5f094cf90d03c9b040d6a2d6"],["step142_command_audit.py","4f46fe6844cb3c90d3073c1d8ae94c0bc45b0d62"],["step151_build_preview.py","4ae0a08f527c8f61360ca729497c0670117e3be1"],["step149_requests_repair.py","8ca1389e629cf9ca5bef8768ac7eda0d152ac72b"],["step150_repair_inventory.py","4f036d266839ae7c07186575d0b210fb53e207ff"],["step144_marking_probe.py","1c02ac959d28656c8414253b5de8f8d8d223b82e"],["step151_repair_smoke.py","c8e4108e5d1af9a7ca4c1a47d7dfac8523469581"],["step151_requests_candidate.Dockerfile","900e1424359e2390095384142cfcbfc43ccbb56b"]]
WHEEL="requests-2.34.2-py3-none-any.whl"
WHEEL_SHA="2a0d60c172f83ac6ab31e4554906c0f3b3588d37b5cb939b1c061f4907e278e0"
URL="https://files.pythonhosted.org/packages/a0/f4/c67b0b3f1b9245e8d266f0f112c500d50e5b4e83cb6f3b71b6528104182a/"+WHEEL
CONFIRM="BUILD-ONE-REQUESTS-REPAIR-BUILDKIT"
TAG="p6-requests-2342-fd5ca5f-v2"
TASK="""version: v1.1.0
steps:
  - build: --no-cache --platform linux/amd64 -t $Registry/studio-ltx-runtime:p6-requests-2342-fd5ca5f-v2 -f Dockerfile .
    id: repair
    env:
      - DOCKER_BUILDKIT=1
    timeout: 780
    retries: 0
    ignoreErrors: false
  - push:
      - $Registry/studio-ltx-runtime:p6-requests-2342-fd5ca5f-v2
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
    for name in ("step149_requests_repair.py","step150_repair_inventory.py","step104_import_probe.py","step144_marking_probe.py","step151_repair_smoke.py"):
        shutil.copyfile(root/name,context/name)
    shutil.copyfile(root/"step151_requests_candidate.Dockerfile",context/"Dockerfile")
    (context/WHEEL).write_bytes(data)
    files=sorted(context.iterdir())
    need(len(files)==7 and all(p.is_file() and not p.is_symlink() for p in files),"exact context")
    print("PASS immutable source blobs and public wheel; context files "+str(len(files))+" bytes "+str(sum(p.stat().st_size for p in files)),flush=True)
    (context/"acr-task.yaml").write_text(TASK,encoding="utf-8")
    need(len(list(context.iterdir()))==8,"exact task context")
    print("PASS BuildKit task added; Dockerfile and all seven previous context files unchanged",flush=True)
    return context
def prior_history(a,sub,tag):
    runs=a.az(["acr","task","list-runs","--registry","mketyprodacr","--subscription",sub,"--top","100"])
    expected={"ds1":"Failed","ds2":"Succeeded","ds3":"Succeeded","ds4":"Failed","ds5":"Succeeded","ds6":"Failed","ds7":"Failed","ds8":"Succeeded","ds9":"Succeeded","dsa":"Succeeded","dsb":"Failed"}
    need(isinstance(runs,list) and len(runs)==len(expected) and all(isinstance(x,dict) for x in runs) and {x.get("runId"):x.get("status") for x in runs}==expected,"original eleven ACR runs changed; inspect only")
    tags=a.az(["acr","repository","show-tags","--name","mketyprodacr","--repository",a.REPO,"--subscription",sub])
    need(isinstance(tags,list) and tag==TAG and TAG not in tags and "p6-requests-2342-fd5ca5f-v1" not in tags,"candidate tag already exists or inventory unavailable")
    print("PASS reconciled original eleven ACR runs and absent candidate tags; no replay of an accepted build",flush=True)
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
        receipt=Path.home()/".mkety-p6-step164-requests-buildkit"
        need(not os.path.lexists(receipt),"prior receipt exists; inspect, never repeat")
        prior_history(audit,g.SUB,TAG)
        before=p.state()
        print("PLAN corrected candidate tag "+TAG+"; prior v1 tag remains absent",flush=True)
        argv=build_command(context,TAG,g.SUB)
        print("PASS exact local task/Dockerfile and explicit context working directory",flush=True)
        print("PLAN one paid ACR BuildKit task; build 780s, push 120s, requested run timeout 900s, not a billing ceiling. Publish candidate only if closure, exact inventory delta and 29 imports pass. No GPU/job changes.",flush=True)
        print("NOTE BuildKit enabled by documented task environment; actual builder support, pip and dependency closure still unverified. A failed build may incur charges. Do not retry automatically.",flush=True)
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
if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,TypeError):raise SystemExit("BLOCKED unexpected response; no replay") from None
