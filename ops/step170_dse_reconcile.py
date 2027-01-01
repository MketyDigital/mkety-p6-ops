"""Read-only dse failure reconciliation. Never schedule another build."""
import os,re,subprocess,json
import step90_gpu as g
import step142_command_audit as a
from step158_build_results import OLD as PRIOR
OLD=dict(PRIOR,dsb="Failed",dsc="Failed",dsd="Failed")
TAG="p6-requests-2342-fd5ca5f-v4"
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
    need(isinstance(rows,list) and len(rows)==14,"exact fourteen ACR runs")
    hist={x.get("runId"):x for x in rows}
    need(set(hist)==set(OLD)|{"dse"} and all(hist[k].get("status")==v for k,v in OLD.items()) and hist["dse"].get("status")=="Failed","exact failed build")
    tags=a.az(["acr","repository","show-tags","--name","mketyprodacr","--repository",a.REPO,"--subscription",g.SUB])
    need(isinstance(tags,list) and TAG not in tags,"candidate tag absent")
    gpu=g.arm_get(g.GPU);need(g.container(gpu).get("image")==g.IMAGE,"original deployed image")
    g.hist(g.CPU,11,11);g.hist(g.GPU,7,1)
    print("PASS exact failed dse; original thirteen builds, deployed image and seven GPU histories unchanged; no candidate tag",flush=True)
    row=a.az(["acr","task","show-run","--registry","mketyprodacr","--run-id","dse","--subscription",g.SUB])
    need(isinstance(row,dict) and row.get("runId")=="dse" and row.get("status")=="Failed","exact run details")
    for k in ("createTime","startTime","finishTime"):
        v=row.get(k)
        if isinstance(v,str) and re.fullmatch(r"20[0-9]{2}-[0-9T:.+Z-]{10,40}",v):print("TIME "+k+" "+v,flush=True)
    for k in ("runErrorMessage","errorMessage","error","provisioningState"):
        v=row.get(k)
        if v is not None:inspect_text("DETAIL "+k,json.dumps(v)[:65536])
    print("PASS exact dse terminal metadata recovered; no image publication or replay",flush=True)
if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,TypeError):raise SystemExit("BLOCKED unexpected failure detail; no replay") from None
