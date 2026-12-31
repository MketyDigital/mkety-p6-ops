"""Offline candidate for fixed synthetic diagnostics only.

Not installed in the deployed image and not a production runner replacement.
Bound output memory; emit only allowlisted classifications, never raw output,
arguments, exception messages, customer data, or paths. No network operations.
"""
import os
import selectors
import signal
import subprocess
import sys
import time

TAIL_LIMIT = 8192
READ_SIZE = 4096
CLASSES = {
    "cuda-init": (b"cuinit", b"cudagetdevicecount", b"cuda initialization"),
    "gpu-memory": (b"outofmemoryerror", b"cuda out of memory"),
    "import": (b"modulenotfounderror", b"importerror"),
    "permission": (b"permissionerror", b"permission denied"),
    "missing-file": (b"filenotfounderror", b"no such file or directory"),
    "invalid-arguments": (b"unrecognized arguments", b"invalid choice"),
    "disk-full": (b"no space left on device",),
    "storage-io": (b"input/output error", b"stale file handle"),
    "network-denied": (b"operation not permitted", b"network is unreachable"),
    "assertion": (b"assertionerror",),
    "runtime": (b"runtimeerror",),
}
STAGES = frozenset(("request-validation","cache-validation","source-validation",
                    "cuda-preflight","inference","encode","output-validation","result-persist"))
class DiagnosticFailure(Exception):
    """Only fixed category, no child output or command."""
def require(ok,reason):
    if not ok:raise DiagnosticFailure(reason)
def classify(tail):
    lower=tail.lower()
    return sorted(k for k,patterns in CLASSES.items() if any(x in lower for x in patterns))
def emit(record):
    # No user-controlled strings; caller constructs records from constants only.
    import json
    print("SYNTHETIC_DIAG "+json.dumps(record,separators=(",",":"),sort_keys=True),flush=True)
def run_bounded(args,seconds,stage,report=emit):
    """Candidate subprocess adapter; intended only for an approved fixed fixture.
    No retries; bounded tail, deadline and process group cleanup.
    Does not accept a shell string or change model parameters.
    """
    require(stage in ("inference","encode"),"invalid-stage")
    require(type(seconds) is int and 1<=seconds<=480,"invalid-bound")
    require(isinstance(args,list) and 1<=len(args)<=128 and all(isinstance(x,str) and "\0" not in x for x in args),"invalid-command")
    started=time.monotonic();deadline=started+seconds
    tail=bytearray();seen=set();proc=None
    outcome="failed";code=None
    old=None
    def terminate(_signum,_frame):
        raise DiagnosticFailure("terminated")
    def stop_group():
        if proc is None:return
        try:os.killpg(proc.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        try:proc.wait(timeout=3)
        except subprocess.TimeoutExpired:raise DiagnosticFailure("cleanup-unconfirmed") from None
    report({"stage":stage,"event":"start"})
    try:
        old=signal.signal(signal.SIGTERM,terminate)
        proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,start_new_session=True,shell=False)
        require(proc.stdout is not None,"missing-pipe")
        fd=proc.stdout.fileno();os.set_blocking(fd,False)
        with selectors.DefaultSelector() as sel:
            sel.register(fd,selectors.EVENT_READ)
            while True:
                remaining=deadline-time.monotonic()
                if remaining<=0:raise DiagnosticFailure("timeout")
                if proc.poll() is not None and not sel.get_map():break
                if not sel.get_map():
                    time.sleep(min(0.05,remaining));continue
                for key,_ in sel.select(min(0.1,remaining)):
                    try:chunk=os.read(key.fd,READ_SIZE)
                    except BlockingIOError:continue
                    if not chunk:sel.unregister(key.fd);continue
                    # Match across chunk boundaries, retain at most 8192 bytes.
                    tail.extend(chunk)
                    seen.update(classify(tail))
                    if len(tail)>TAIL_LIMIT:del tail[:-TAIL_LIMIT]
        code=proc.wait(timeout=max(0.01,deadline-time.monotonic()))
        if code!=0:raise DiagnosticFailure("nonzero-exit")
        outcome="succeeded"
    except DiagnosticFailure as exc:
        outcome=str(exc) if str(exc) in {"timeout","terminated","nonzero-exit","missing-pipe","cleanup-unconfirmed"} else "failed"
        raise
    except (OSError,subprocess.SubprocessError):
        outcome="subprocess-error"
        raise DiagnosticFailure("subprocess-error") from None
    finally:
        if proc is not None:
            try:
                # Even a successfully exited parent may have left descendants.
                stop_group()
            finally:
                if proc.stdout is not None:proc.stdout.close()
        if old is not None:signal.signal(signal.SIGTERM,old)
        report({"stage":stage,"event":"terminal","outcome":outcome,
                "exit":code if type(code) is int and -255<=code<=255 else None,
                "elapsedMs":max(0,round((time.monotonic()-started)*1000)),
                "classifications":sorted(seen),"retainedBytes":len(tail)})
