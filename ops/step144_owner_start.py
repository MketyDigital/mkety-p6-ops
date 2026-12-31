"""Owner-only targeted CPU marking dependency diagnostic. No role grants or persistent job updates.
Run with existing Azure CLI authentication, from a trusted owner shell.
Requires interactive confirmation and an exclusive local submission receipt.
"""
import hashlib,importlib,json,os,re,sys,tempfile,urllib.request,urllib.error
from pathlib import Path
REV="f961ddd8867f9c0d1581cca4a21b92cf068f4af2"
MODULES=[["step90_gpu","a9ab2477f44abfa0f5c68dff0715b351ef9d96a0"],["step104_import_probe","6193ad547de0f2521034eaf5678b2223985d3985"],["step104_cpu_preview","e75d19717117a83b5f094cf90d03c9b040d6a2d6"],["step144_marking_probe","1c02ac959d28656c8414253b5de8f8d8d223b82e"],["step144_marking_preview","8a22064b7afa724ddedf9fba759ad6c939bcc040"]]
OVERRIDE="db6620a2c104db080237e2e0e5201eb94c5394f33c925a378097f5c28c082399"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
opener=urllib.request.build_opener(NoRedirect())
def need(ok,label):
    if not ok:raise SystemExit("BLOCKED "+label)
def load(root):
    for name,expected in MODULES:
        url="https://raw.githubusercontent.com/MketyDigital/mkety-p6-ops/"+REV+"/ops/"+name+".py"
        try:
            with opener.open(url,timeout=30) as res:raw=res.read(65537)
        except OSError:raise SystemExit("BLOCKED pinned source download unavailable") from None
        need(0<len(raw)<=65536 and hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()==expected,"pinned module source mismatch")
        compile(raw,name,"exec")
        (root/(name+".py")).write_bytes(raw)
    sys.path.insert(0,str(root))
def main():
    need(len(sys.argv)==1,"no arguments supported")
    with tempfile.TemporaryDirectory(prefix="mkety-cpu-marking-") as tmp:
        load(Path(tmp))
        import step90_gpu as g
        import step104_cpu_preview as p
        import step144_marking_preview as recovery
        account=g.cli(["account","show"])
        need(account.get("id")==g.SUB and account.get("state")=="Enabled" and isinstance(account.get("tenantId"),str),"select exact approved Startup Credits subscription first")
        os.environ["TENANT"]=account["tenantId"]
        os.environ["SUB"]=g.SUB
        def check():
            override,fingerprint=recovery.main()
            need(g.digest(override)==OVERRIDE,"reviewed override checksum mismatch")
            q=g.arm_get(g.ENV+"/usages","2025-01-01")
            rows=[x for x in q.get("value",[]) if "a100" in json.dumps(x.get("name",{})).lower() and "consumption" in json.dumps(x.get("name",{})).lower()]
            need(not q.get("nextLink") and len(rows)==1 and rows[0].get("currentValue")==0,"A100 not idle")
            return override,fingerprint
        receipt=Path.home()/".mkety-p6-step144-marking-submission"
        need(not os.path.lexists(receipt),"submission receipt already exists; inspect history only, never replay")
        override,fingerprint=check()
        print("PLAN one CPU-only execution, 2CPU/4Gi, 600s timeout, zero retries; no persistent PATCH, permission or GPU change.",flush=True)
        print("NOTE actual CPU billing is not yet known; existing verified read-only model mount may remain readable to the trusted marking import process. No weight loading or model file reads requested; writable or attempt mounts rejected.",flush=True)
        need(sys.stdin.isatty(),"interactive owner terminal required")
        need(input("Type RUN-ONE-CPU-RO-MARKING to authorize exactly one start: ").strip()=="RUN-ONE-CPU-RO-MARKING","not authorized")
        fresh,f=check();need(f==fingerprint and fresh==override,"configuration/history drift; no start")
        token=g.cli(["account","get-access-token","--subscription",g.SUB,"--resource","https://management.azure.com/"]).get("accessToken")
        need(isinstance(token,str) and bool(token),"owner ARM token unavailable")
        # Record intent before POST, even if response is ambiguous. No retry.
        fd=os.open(receipt,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"w") as out:
            json.dump({"overrideSha256":OVERRIDE,"fingerprint":f,"state":"submission-intent-no-retry"},out,separators=(",",":"));out.flush();os.fsync(out.fileno())
        req=urllib.request.Request("https://management.azure.com"+p.PROBE+"/start?api-version="+g.EXAPI,method="POST",data=json.dumps(fresh,separators=(",",":")).encode(),headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json"})
        try:
            with opener.open(req,timeout=75) as response:
                status=response.status
                raw=response.read(1048577)
                need(status in (200,202) and len(raw)<=1048576,"unexpected response; inspect only, never retry")
        except urllib.error.HTTPError as e:raise SystemExit("BLOCKED start HTTP "+str(e.code)+"; inspect history, never retry") from None
        except OSError:raise SystemExit("BLOCKED start response uncertain; inspect history, never retry") from None
        print("PASS one CPU start accepted HTTP "+str(status)+"; never repeat",flush=True)
        if raw:
            try:body=json.loads(raw);name=body.get("name","")
            except (ValueError,AttributeError):name=""
            if re.fullmatch(r"mkety-ltx-marking-loader-[a-z0-9]+",name):print("EXECUTION "+name,flush=True)
        print("No GPU start, persistent PATCH or role grant performed.",flush=True)
if __name__=="__main__":
    try:main()
    except (KeyError,ValueError,TypeError):raise SystemExit("BLOCKED unexpected response; no replay") from None
