"""Version 2 fixed synthetic diagnostics candidate; original v1 unchanged.

Not installed in the deployed image and not a production runner replacement.
Bound output memory; emit only allowlisted classifications, never raw output,
arguments, exception messages, customer data, or paths. No network operations.
"""
from step115_import_failure_detail import classify_tail, validate as validate_import_detail
import os
import selectors
import signal
import subprocess
import json
import stat
import hashlib
import re
from contextlib import contextmanager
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
                    "cuda-preflight","inference","native-validation","encode","output-validation","result-persist"))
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
    old=None;termination_requested=False
    def terminate(_signum,_frame):
        nonlocal termination_requested
        termination_requested=True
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
                if termination_requested:raise DiagnosticFailure("terminated")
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
                    # Classify overlap + chunk, then trim before retaining.
                    overlap=tail[-128:]+chunk
                    seen.update(classify(overlap))
                    tail=bytearray((tail+chunk)[-TAIL_LIMIT:])
        code=proc.wait(timeout=max(0.01,deadline-time.monotonic()))
        if termination_requested:raise DiagnosticFailure("terminated")
        if code!=0:raise DiagnosticFailure("nonzero-exit")
        outcome="succeeded"
    except DiagnosticFailure as exc:
        outcome=str(exc) if str(exc) in {"timeout","terminated","nonzero-exit","missing-pipe","cleanup-unconfirmed"} else "failed"
        raise
    except (OSError,subprocess.SubprocessError):
        outcome="subprocess-error"
        raise DiagnosticFailure("subprocess-error") from None
    finally:
        cleanup_failed=False
        try:
            if proc is not None:
                try:stop_group()
                except (OSError,DiagnosticFailure):cleanup_failed=True
                finally:
                    if proc.stdout is not None:proc.stdout.close()
        finally:
            if old is not None:signal.signal(signal.SIGTERM,old)
        if cleanup_failed:outcome="cleanup-unconfirmed"
        elif termination_requested:outcome="terminated"
        report({"stage":stage,"event":"terminal","outcome":outcome,
                "exit":code if type(code) is int and -255<=code<=255 else None,
                "elapsedMs":max(0,round((time.monotonic()-started)*1000)),
                "classifications":sorted(seen),"retainedBytes":len(tail),
                "importDetails":classify_tail(tail) if stage=="inference" and outcome!="succeeded" else []})
        if cleanup_failed:raise DiagnosticFailure("cleanup-unconfirmed")
        if termination_requested:raise DiagnosticFailure("terminated")

# Offline candidate for fixed, synthetic-only attempt evidence.
# Caller must independently prove exact approved namespace and empty work
# before creating the journal. The journal never accepts prompts or paths.
JOURNAL_NAME="synthetic-stages-v2.jsonl"
MAX_RECORDS=32
MAX_JOURNAL_BYTES=32768
OUTCOMES=frozenset(("succeeded","failed","timeout","terminated","nonzero-exit",
                    "missing-pipe","cleanup-unconfirmed","subprocess-error"))
def validate_record(record):
    require(isinstance(record,dict) and record.get("stage") in STAGES,"invalid-record-stage")
    event=record.get("event")
    if event=="start":
        require(set(record)=={"stage","event"},"invalid-start-fields")
    elif event=="terminal":
        require(set(record)=={"stage","event","outcome","exit","elapsedMs","classifications","retainedBytes","importDetails"},"invalid-terminal-fields")
        details=record["importDetails"]
        require(isinstance(details,list) and len(details)<=4,"invalid-import-details")
        require(not details or (record["stage"]=="inference" and record["outcome"]!="succeeded"),"unexpected-import-details")
        for item in details:
            try:validate_import_detail(item)
            except ValueError:raise DiagnosticFailure("invalid-import-detail") from None
        require(record["outcome"] in OUTCOMES,"invalid-outcome")
        require(record["exit"] is None or type(record["exit"]) is int and -255<=record["exit"]<=255,"invalid-exit")
        require(type(record["elapsedMs"]) is int and 0<=record["elapsedMs"]<=600000,"invalid-elapsed")
        require(type(record["retainedBytes"]) is int and 0<=record["retainedBytes"]<=TAIL_LIMIT,"invalid-retained")
        c=record["classifications"]
        require(isinstance(c,list) and all(isinstance(x,str) and x in CLASSES for x in c) and c==sorted(set(c)),"invalid-classifications")
    else:raise DiagnosticFailure("invalid-event")
    data=(json.dumps(record,separators=(",",":"),sort_keys=True)+"\n").encode("ascii")
    require(len(data)<=2048,"record-size")
    return data

class SyntheticJournal:
    """Exclusive append-only metadata journal inside a prevalidated work dir.

    A supplied directory FD pins the exact namespace; neither this class nor
    the tests establish that a live mount is authorized or durable.
    """
    def __init__(self,work_fd,*,request_sha256=None):
        require(type(work_fd) is int and stat.S_ISDIR(os.fstat(work_fd).st_mode),"invalid-work-dir")
        if request_sha256 is None:
            require(not os.listdir(work_fd),"nonempty-work-dir")
        else:
            # Only the fixed synthetic request may precede journal creation.
            # The caller must supply its independently established exact hash.
            require(isinstance(request_sha256,str) and re.fullmatch(r"[a-f0-9]{64}",request_sha256) is not None,"invalid-request-hash")
            require(os.listdir(work_fd)==["request.json"],"unexpected-work-inventory")
            fd=os.open("request.json",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,dir_fd=work_fd)
            with os.fdopen(fd,"rb") as stream:
                before=os.fstat(stream.fileno())
                require(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=24000,"invalid-request-file")
                raw=stream.read(24001)
                after=os.fstat(stream.fileno())
                require(len(raw)==before.st_size and before.st_size==after.st_size and before.st_mtime_ns==after.st_mtime_ns and before.st_ctime_ns==after.st_ctime_ns,"request-drift")
                require(hashlib.sha256(raw).hexdigest()==request_sha256,"request-hash-mismatch")
        self.fd=os.open(JOURNAL_NAME,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600,dir_fd=work_fd)
        self.count=0;self.size=0;self.active=None;self.seen=set();self.failed=False
        try:
            st=os.fstat(self.fd)
            require(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_size==0,"invalid-journal")
        except BaseException:
            os.close(self.fd);self.fd=None
            raise
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
    def close(self):
        if self.fd is not None:
            fd=self.fd;self.fd=None;os.close(fd)
    def __call__(self,record):
        require(self.fd is not None and not self.failed,"journal-closed-or-failed")
        data=validate_record(record)
        stage=record["stage"];event=record["event"]
        if event=="start":require(self.active is None and stage not in self.seen,"stage-replay-or-overlap")
        else:require(self.active==stage,"unmatched-stage-terminal")
        require(self.count<MAX_RECORDS and self.size+len(data)<=MAX_JOURNAL_BYTES,"journal-bound")
        try:
            st=os.fstat(self.fd)
            require(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_size==self.size,"journal-drift")
            written=0
            while written<len(data):
                n=os.write(self.fd,data[written:]);require(n>0,"journal-short-write");written+=n
            os.fsync(self.fd)
        except BaseException:
            self.failed=True
            raise
        self.size+=len(data);self.count+=1
        if event=="start":self.active=stage;self.seen.add(stage)
        else:
            self.active=None
            if record["outcome"]!="succeeded":self.failed=True


class StageTracker:
    """Bridge exact runner stage regions to fixed metadata-only reports.

    No original stage exceptions are suppressed. The trusted caller must
    sanitize any outer exception handling. No customer requests are accepted
    by a future integration; this class alone does not enforce that boundary.
    """
    def __init__(self,report):
        self.report=report
        self.active=None
        self.child=None
        self.child_started=False
    @contextmanager
    def stage(self,name):
        require(name in STAGES and self.active is None,"stage-overlap")
        started=time.monotonic()
        self.report({"stage":name,"event":"start"})
        self.active=name;self.child=None;self.child_started=False
        outcome="failed"
        try:
            yield
            if name in ("inference","encode"):
                require(self.child and self.child["outcome"]=="succeeded","missing-successful-subprocess")
            outcome="succeeded"
        except BaseException:
            if self.child and self.child["outcome"]!="succeeded":outcome=self.child["outcome"]
            raise
        finally:
            c=self.child
            record={"stage":name,"event":"terminal","outcome":outcome,
                    "exit":c["exit"] if c else None,
                    "elapsedMs":max(0,round((time.monotonic()-started)*1000)),
                    "classifications":c["classifications"] if c else [],
                    "retainedBytes":c["retainedBytes"] if c else 0,
                    "importDetails":c["importDetails"] if c else []}
            self.active=None;self.child=None;self.child_started=False
            self.report(record)
    def run(self,args,seconds):
        name=self.active
        require(name in ("inference","encode") and not self.child_started,"unexpected-or-duplicate-subprocess")
        self.child_started=True
        def capture(record):
            validate_record(record)
            require(record["stage"]==name,"subprocess-stage-drift")
            if record["event"]=="terminal":
                require(self.child is None,"duplicate-subprocess-terminal")
                self.child=record
        run_bounded(args,seconds,name,capture)
