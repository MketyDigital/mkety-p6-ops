"""Read-only dsb failure reconciliation. Never schedule another build."""
import os,re,subprocess,json
import step90_gpu as g
import step142_command_audit as a
from step158_build_results import OLD
from step151_build_preview import TAG
need=g.require
RULES={
 "builder-network-option":("unknown flag: network","the --network option requires buildkit","--network requires buildkit","the --network option is only supported"),
 "base-closure-gate":("blocked wheel or base compatibility gate",),
 "inventory-gate":("blocked dependency inventory comparison",),
 "smoke-gate":("blocked repair import checks failed","blocked build import verification"),
 "pip-unavailable":("no module named pip",),
 "authorization-denied":("authorizationfailed","does not have authorization","forbidden","403 client error"),
 "authentication-failed":("authenticationfailed","unauthorized"),
 "build-timeout":("context deadline exceeded","timeout exceeded"),
 "registry-pull":("failed to pull","manifest unknown","pull access denied"),
 "dependency-missing":("modulenotfounderror",),
 "dockerfile-parse":("dockerfile parse error","unknown instruction"),
 "logs-not-available":("logs are not available","log is not available","log file not found"),
}
def classify(s):
    s=s.lower()
    return [k for k,v in RULES.items() if any(x in s for x in v)] or ["unclassified"]
def inspect_text(label,s):
    print(label+" classifications "+",".join(classify(s)),flush=True)
def main():
    acct=g.cli(["account","show"])
    need(acct.get("id")==g.SUB==os.environ["SUB"] and acct.get("tenantId")==os.environ["TENANT"],"subscription")
    rows=a.az(["acr","task","list-runs","--registry","mketyprodacr","--subscription",g.SUB,"--top","100"])
    need(isinstance(rows,list) and len(rows)==11,"exact eleven ACR runs")
    hist={x.get("runId"):x for x in rows}
    need(set(hist)==set(OLD)|{"dsb"} and all(hist[k].get("status")==v for k,v in OLD.items()) and hist["dsb"].get("status")=="Failed","exact failed build")
    tags=a.az(["acr","repository","show-tags","--name","mketyprodacr","--repository",a.REPO,"--subscription",g.SUB])
    need(isinstance(tags,list) and TAG not in tags,"candidate tag absent")
    gpu=g.arm_get(g.GPU);need(g.container(gpu).get("image")==g.IMAGE,"original deployed image")
    g.hist(g.CPU,11,11);g.hist(g.GPU,7,1)
    print("PASS exact failed dsb; original ten builds, deployed image and seven GPU histories unchanged; no candidate tag",flush=True)
    row=a.az(["acr","task","show-run","--registry","mketyprodacr","--run-id","dsb","--subscription",g.SUB])
    need(isinstance(row,dict) and row.get("runId")=="dsb" and row.get("status")=="Failed","exact run details")
    for k in ("createTime","startTime","finishTime"):
        v=row.get(k)
        if isinstance(v,str) and re.fullmatch(r"20[0-9]{2}-[0-9T:.+Z-]{10,40}",v):print("TIME "+k+" "+v,flush=True)
    for k in ("runErrorMessage","errorMessage","error","provisioningState"):
        v=row.get(k)
        if v is not None:inspect_text("DETAIL "+k,json.dumps(v)[:65536])
    # Retain only fixed categories for any read permission error or build failure.
    try:
        p=subprocess.run(["az","acr","task","logs","--registry","mketyprodacr","--run-id","dsb","--subscription",g.SUB,"--only-show-errors"],capture_output=True,timeout=60)
        raw=(p.stdout+p.stderr)
        if len(raw)>4*1024*1024:print("HOLD log response exceeds bound",flush=True);return
        print("LOG exit "+str(p.returncode)+" bytes "+str(len(raw)),flush=True)
        inspect_text("LOG",raw.decode("utf-8",errors="replace"))
        if p.returncode:print("HOLD existing reader cannot retrieve logs; no role expansion",flush=True)
        else:
            for label,needle in (("wheel","PASS exact public requests wheel checksum"),("closure","PASS existing dependency closure compatible"),("inventory","PASS requests is sole distribution addition"),("smoke","PASS repair smoke 29/29")):
                print("BUILD_GATE "+label+" "+str(needle.encode() in raw),flush=True)
    except (OSError,subprocess.TimeoutExpired):print("HOLD log retrieval unavailable or timed out",flush=True)
if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,TypeError):raise SystemExit("BLOCKED unexpected failure detail; no replay") from None
