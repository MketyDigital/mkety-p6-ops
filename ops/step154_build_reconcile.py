"""Read-only reconciliation of ambiguous owner ACR submission. No replay."""
import json,os,re
import step90_gpu as g
import step142_command_audit as a
from step151_build_preview import TAG
need=g.require
def main():
    acct=g.cli(["account","show"])
    need(acct.get("id")==g.SUB==os.environ["SUB"] and acct.get("tenantId")==os.environ["TENANT"],"approved subscription")
    runs=a.az(["acr","task","list-runs","--registry","mketyprodacr","--subscription",g.SUB,"--top","100"])
    need(isinstance(runs,list) and 10<=len(runs)<100,"ACR history available")
    print("REGISTRY run count "+str(len(runs)),flush=True)
    for x in runs:
        rid=x.get("runId","");status=x.get("status","")
        need(re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",rid) is not None,"run identity")
        need(status in ("Succeeded","Failed","Canceled","Cancelled","Error","Timeout","Queued","Started","Running","Pending","Preparing"),"run status")
        stamp=x.get("createTime") or x.get("startTime") or ""
        stamp=stamp if isinstance(stamp,str) and re.fullmatch(r"2026-[0-9T:.+Z-]{10,40}",stamp) else "unavailable"
        images=x.get("outputImages") or []
        matched=any(isinstance(y,dict) and y.get("repository")=="studio-ltx-runtime" and y.get("tag")==TAG for y in images)
        print("RUN "+rid+" "+status+" created "+stamp+" candidate-output "+str(matched),flush=True)
    tags=a.az(["acr","repository","show-tags","--name","mketyprodacr","--repository",a.REPO,"--subscription",g.SUB])
    need(isinstance(tags,list) and len(tags)<=1000,"tag list")
    print("REGISTRY candidate tag present "+str(TAG in tags),flush=True)
    cpu=g.arm_get(g.CPU);gpu=g.arm_get(g.GPU)
    need(g.container(gpu).get("image")==g.IMAGE,"rollback still deployed")
    g.hist(g.CPU,11,11);g.hist(g.GPU,7,1)
    print("PASS original GPU image and histories unchanged",flush=True)
    # Only operation categories and status codes; never output messages or caller.
    rows=a.az(["monitor","activity-log","list","--resource-group","mkety-shared-prod-rg","--subscription",g.SUB,"--start-time","2026-12-31T22:15:00Z","--max-events","200"])
    if isinstance(rows,list):
        count=0
        for x in rows:
            op=(x.get("operationName") or {}).get("value","").lower()
            if op not in ("microsoft.containerregistry/registries/schedulerun/action","microsoft.containerregistry/registries/listbuildsourceuploadurl/action"):continue
            resource=x.get("resourceId","").lower()
            if "/registries/mketyprodacr" not in resource:continue
            state=(x.get("status") or {}).get("value","")
            sub=(x.get("subStatus") or {}).get("value","")
            safe={"Succeeded","Failed","Started","Accepted","In Progress"}
            code={"OK","Accepted","BadRequest","Forbidden","Unauthorized","Conflict","TooManyRequests","NotFound","InternalServerError","ServiceUnavailable"}
            print("ACTIVITY "+op.rsplit("/",2)[-2]+" "+(state if state in safe else "other")+" "+(sub if sub in code else "other"),flush=True);count+=1
        print("ACTIVITY matching operations "+str(count)+" (ingestion may lag)",flush=True)
    else:print("HOLD activity log unavailable to existing reader",flush=True)
    if len(runs)==10 and TAG not in tags:print("HOLD no additional ACR run or candidate tag visible at check; not proof of CLI failure cause",flush=True)
    else:print("HOLD changed registry history or tag; inspect exact run before any new submission",flush=True)
if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,TypeError):raise SystemExit("BLOCKED unexpected reconciliation shape; no retry") from None
