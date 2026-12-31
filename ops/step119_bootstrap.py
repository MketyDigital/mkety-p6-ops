"""Fixed synthetic-only attachment, not installed or authorized for execution."""
import ast
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from step117_attachment import RequestBoundBridge,compile_benchmark_attachment,compile_runner_attachment
from step95_integration import BENCHMARK_SHA,RUNNER_SHA,target
from step116_diagnostic import DiagnosticFailure

SCOPE="mkety-synthetic-a100-20261231-v4"
REQUEST_SHA="d3f9c90266af55d5b80b8a2498f89181742905b258ca62e4fb69a83ae9eed865"
MANIFEST="cbca52508b05b95fe99fefa0af51e891c45319b7952acdcd12491490ab7a971a"
BENCHMARK=Path("/opt/mkety-ltx/benchmark_runtime.py")
RUNNER=Path("/opt/mkety-ltx/runner.py")
def need(ok,reason):
    if not ok:raise DiagnosticFailure(reason)
def read_fixed(path,limit):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as f:
        before=os.fstat(f.fileno())
        need(stat.S_ISREG(before.st_mode) and 0<before.st_size<=limit,"file-bound")
        data=f.read(limit+1);after=os.fstat(f.fileno())
        need(len(data)==before.st_size==after.st_size and before.st_mtime_ns==after.st_mtime_ns and before.st_ctime_ns==after.st_ctime_ns,"file-drift")
        return data
def check_mounts():
    need(os.geteuid()==10001,"runtime-uid")
    rows=Path("/proc/self/mountinfo").read_text().splitlines()
    for name,ro in (("/models",True),("/approval",True),("/work",False)):
        p=Path(name)
        need(p.is_dir() and not p.is_symlink() and sum(len(r.split())>4 and r.split()[4]==name for r in rows)==1,"mount-binding")
        need(bool(os.statvfs(p).f_flag&os.ST_RDONLY)==ro,"mount-access")
    need(not any(Path("/work").iterdir()),"fresh-work-required")
    approval={"schema":"mkety-ltx-synthetic-benchmark-v1","inventorySha256":MANIFEST,"attemptKey":"capability:"+hashlib.sha256(SCOPE.encode()).hexdigest(),"allowSyntheticA100":True}
    need(list(Path("/approval").iterdir())==[Path("/approval/benchmark.json")],"approval-inventory")
    raw=read_fixed(Path("/approval/benchmark.json"),4096)
    need(raw==json.dumps(approval,separators=(",",":")).encode(),"approval-binding")
def attach(benchmark):
    # The original bootstrap reaches this call only after its existing
    # isolation and GPU preflight. Do not modify those checks or policies.
    check_mounts()
    b=read_fixed(BENCHMARK,512*1024);r=read_fixed(RUNNER,512*1024)
    need(hashlib.sha256(b).hexdigest()==BENCHMARK_SHA and hashlib.sha256(r).hexdigest()==RUNNER_SHA,"image-source-drift")
    need(Path(benchmark.__file__)==BENCHMARK and benchmark.synthetic_a100.__globals__ is vars(benchmark),"benchmark-module")
    tree=ast.parse(b);fn=target(tree,"synthetic_a100")
    hits=[x for x in ast.walk(fn) if isinstance(x,ast.Call) and isinstance(x.func,ast.Name) and x.func.id=="execute"]
    need(len(hits)==1 and len(hits[0].keywords)==1 and isinstance(hits[0].keywords[0].value,ast.Name),"cache-loader-binding")
    loader=getattr(benchmark,hits[0].keywords[0].value.id)
    need(callable(loader) and loader.__globals__ is vars(benchmark),"cache-loader-module")
    bcode=compile_benchmark_attachment(b);rcode=compile_runner_attachment(r)
    def factory(tracker):
        # The original synthetic entrypoint performs the runner import
        # before calling our bridge. Do not import it earlier or patch it.
        runner=sys.modules.get("runner")
        need(runner is not None and Path(runner.__file__)==RUNNER and runner.execute.__globals__ is vars(runner),"runner-module")
        need("_p6_diag" not in vars(runner),"runner-collision")
        isolated=dict(vars(runner));isolated["_p6_diag"]=tracker
        exec(rcode,isolated)
        return isolated["execute"]
    bridge=RequestBoundBridge(work=Path("/work"),models=Path("/models"),expected_request_sha=REQUEST_SHA,expected_cache_loader=loader,runner_factory=factory,limit=480)
    need("_p6_execute" not in vars(benchmark),"benchmark-collision")
    isolated=dict(vars(benchmark));isolated["_p6_execute"]=bridge
    exec(bcode,isolated)
    print("PASS SYNTHETIC DIAGNOSTIC ATTACHMENT READY",flush=True)
    isolated["synthetic_a100"]()
    need(bridge.used,"bridge-not-called")
    print("PASS SYNTHETIC DIAGNOSTIC ATTACHMENT RETURNED",flush=True)
