"""Independent read-only inspector for the single fixed v4 synthetic attempt.
Never prints raw request, result, journal, output, paths or unknown filenames.
No Azure calls, writes, media execution or automatic replay.
"""
import hashlib,json,os,re,stat
from pathlib import Path
from step116_diagnostic import validate_record,DiagnosticFailure
SCOPE="mkety-synthetic-a100-20261231-v4"
REQUEST_SHA="d3f9c90266af55d5b80b8a2498f89181742905b258ca62e4fb69a83ae9eed865"
MANIFEST="cbca52508b05b95fe99fefa0af51e891c45319b7952acdcd12491490ab7a971a"
REVISION="c3a7efb18256cba2d76cc32f5b47811d7c9ad642"
ATTEMPT="capability:"+hashlib.sha256(SCOPE.encode()).hexdigest()
KNOWN={"request.json","synthetic-stages-v2.jsonl","result.json","output.mp4","pending.mp4","native.mp4"}
ORDER=("request-validation","cache-validation","source-validation","cuda-preflight","inference","native-validation","output-validation","result-persist")
ORDERS=(ORDER,ORDER[:6]+("encode",)+ORDER[6:])
MAX_VIDEO=24_000_000
def need(ok,label):
    if not ok:raise DiagnosticFailure(label)
def open_dir(path):
    return os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
def read_file(fd,name,limit,keep=True):
    f=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,dir_fd=fd)
    with os.fdopen(f,"rb") as stream:
        before=os.fstat(stream.fileno())
        need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=limit,"file-type-or-size")
        digest=hashlib.sha256();data=bytearray();header=b"";count=0
        while True:
            chunk=stream.read(min(1024*1024,limit+1-count))
            if not chunk:break
            count+=len(chunk);need(count<=limit,"file-bound")
            digest.update(chunk)
            if len(header)<12:header=(header+chunk)[:12]
            if keep:data.extend(chunk)
        after=os.fstat(stream.fileno())
        need(count==before.st_size==after.st_size and before.st_mtime_ns==after.st_mtime_ns and before.st_ctime_ns==after.st_ctime_ns,"file-changed")
        return {"bytes":count,"sha256":digest.hexdigest(),"data":bytes(data),"header":header}
def parse_journal(raw):
    need(0<len(raw)<=32768,"journal-bound")
    # A terminated write may leave a partial final line; fail closed but
    # preserve already complete records for the separately retained artifact.
    need(raw.endswith(b"\n"),"journal-incomplete-line")
    lines=raw.splitlines();need(1<=len(lines)<=32,"journal-record-count")
    records=[];order=[];active=None;failed=False
    for line in lines:
        need(0<len(line)<=2048 and not failed,"journal-after-failure-or-record-bound")
        rec=json.loads(line);validate_record(rec)
        stage=rec["stage"]
        if rec["event"]=="start":
            need(active is None,"journal-overlap")
            order.append(stage)
            need(any(tuple(order)==s[:len(order)] for s in ORDERS),"journal-order")
            active=stage
        else:
            need(active==stage,"journal-terminal-without-start")
            active=None;failed=rec["outcome"]!="succeeded"
        records.append(rec)
    complete=not failed and active is None and tuple(order) in ORDERS
    return {"records":records,"complete":complete,"active":active,"failed":failed}
def inspect(approval_fd,work_fd):
    expected={"schema":"mkety-ltx-synthetic-benchmark-v1","inventorySha256":MANIFEST,"attemptKey":ATTEMPT,"allowSyntheticA100":True}
    need(os.listdir(approval_fd)==["benchmark.json"],"approval-inventory")
    a=read_file(approval_fd,"benchmark.json",4096)
    need(a["data"]==json.dumps(expected,separators=(",",":")).encode(),"approval-binding")
    names=os.listdir(work_fd);need(len(names)<=100,"inventory-bound")
    report={"approvalMatched":True,"inventoryCount":len(names),"unknownCount":len(set(names)-KNOWN),"files":{},"journal":None,"outputVerified":False}
    if "request.json" in names:
        f=read_file(work_fd,"request.json",24000);need(f["bytes"]==510 and f["sha256"]==REQUEST_SHA,"request-hash")
        report["files"]["request.json"]={k:f[k] for k in ("bytes","sha256")}
    if "synthetic-stages-v2.jsonl" in names:
        need("request.json" in report["files"],"journal-without-request")
        f=read_file(work_fd,"synthetic-stages-v2.jsonl",32768)
        report["files"]["synthetic-stages-v2.jsonl"]={k:f[k] for k in ("bytes","sha256")}
        report["journal"]=parse_journal(f["data"])
    for name in ("native.mp4","pending.mp4","output.mp4"):
        if name in names:
            f=read_file(work_fd,name,MAX_VIDEO,False)
            report["files"][name]={k:f[k] for k in ("bytes","sha256")}
            report["files"][name]["mp4Header"]=len(f["header"])==12 and f["header"][4:8]==b"ftyp"
    if "result.json" in names:
        f=read_file(work_fd,"result.json",24000);r=json.loads(f["data"])
        keys={"attemptKey","codeRevision","weightsManifestSha256","outputSha256","durationMs","elapsedMs","numFrames","frameRate"}
        need(isinstance(r,dict) and set(r)==keys,"result-schema")
        need(r["attemptKey"]==ATTEMPT and r["codeRevision"]==REVISION and r["weightsManifestSha256"]==MANIFEST,"result-binding")
        need(type(r["durationMs"]) in (int,float) and abs(r["durationMs"]-5000)<=50 and type(r["elapsedMs"]) is int and 0<r["elapsedMs"]<=480000 and type(r["numFrames"]) is int and r["numFrames"]==121 and r["frameRate"]==24,"result-parameters")
        output=report["files"].get("output.mp4")
        need(output and output["mp4Header"] and output["sha256"]==r["outputSha256"],"result-output-hash")
        report["files"]["result.json"]={k:f[k] for k in ("bytes","sha256")}
        report["result"]={k:r[k] for k in ("durationMs","elapsedMs","numFrames","frameRate")}
        report["outputVerified"]=True
    need(sorted(os.listdir(work_fd))==sorted(names),"inventory-changed")
    report["complete"]=bool(report["outputVerified"] and report["journal"] and report["journal"]["complete"] and set(names)=={"request.json","synthetic-stages-v2.jsonl","result.json","output.mp4"})
    return report
def main():
    need(os.geteuid()==10001,"inspection-uid")
    rows=Path("/proc/self/mountinfo").read_text().splitlines()
    for path in ("/approval","/work"):
        need(sum(len(r.split())>4 and r.split()[4]==path for r in rows)==1 and bool(os.statvfs(path).f_flag&os.ST_RDONLY),"read-only-mount-required")
    a=open_dir("/approval")
    try:
        w=open_dir("/work")
        try:result=inspect(a,w)
        finally:os.close(w)
    finally:os.close(a)
    print("SYNTHETIC INDEPENDENT INSPECTION "+json.dumps(result,separators=(",",":"),sort_keys=True),flush=True)
    print("PASS INDEPENDENT READONLY INSPECTION",flush=True)
if __name__=="__main__":
    try:main()
    except BaseException:
        print("BLOCKED INDEPENDENT INSPECTION; NO RAW DATA",flush=True)
        raise SystemExit(1) from None
