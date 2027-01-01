"""Build-only CPU import verification, no models or network requests.
Caller must use network-disabled build step, nonroot and no mounts.
Never instantiate model or marker classes. All subprocess output suppressed.
"""
import json,os,signal,subprocess,sys,time
from step104_import_probe import TARGETS as BASE
from step144_marking_probe import TARGETS as MARK, probe_one,valid_record,describe
import importlib
TARGETS=BASE+MARK+(("requests",("Session",)),)
def need(ok,label):
    if not ok:raise SystemExit("BLOCKED "+label)
def guard():
    need(os.geteuid()==10001 and os.environ.get("CUDA_VISIBLE_DEVICES")=="" and os.environ.get("HF_HUB_OFFLINE")=="1" and os.environ.get("TRANSFORMERS_OFFLINE")=="1","build smoke environment")
    need(not any(os.path.ismount(p) for p in ("/models","/work","/approval","/attempts")),"unexpected model or attempt mount")
def child(index):
    guard()
    need(0<=index<len(TARGETS),"target index")
    name,symbols=TARGETS[index]
    saved=os.dup(1)
    with open(os.devnull,"wb") as sink:
        os.dup2(sink.fileno(),1);os.dup2(sink.fileno(),2)
        try:
            mod=importlib.import_module(name)
            for symbol in symbols:getattr(mod,symbol)
            result={"index":index,"status":"passed","chain":[]}
        except Exception as e:result={"index":index,"status":"failed","chain":describe(e)}
    os.write(saved,json.dumps(result,separators=(",",":")).encode("ascii"));os.close(saved)
def batch():
    guard()
    print("PASS repair smoke startup; 29 fixed targets",flush=True)
    from step144_marking_probe import SAFE_ROOTS,KINDS
    end=time.monotonic()+450;passed=0
    for index in range(len(TARGETS)):
        remaining=end-time.monotonic();need(remaining>0,"total smoke timeout")
        print("REPAIR_TARGET "+str(index),flush=True)
        p=subprocess.Popen([sys.executable,"-B",__file__,str(index)],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,close_fds=True,start_new_session=True)
        try:
            # Child emits only a fixed envelope; hard cap stdout independently.
            import select
            stop=min(end,time.monotonic()+45);data=bytearray()
            while True:
                left=stop-time.monotonic();need(left>0,"child timeout")
                ready,_,_=select.select([p.stdout],[],[],left);need(bool(ready),"child timeout")
                chunk=os.read(p.stdout.fileno(),2049-len(data))
                if not chunk:break
                data.extend(chunk);need(len(data)<=2048,"child envelope bound")
            need(p.wait(timeout=max(.1,stop-time.monotonic()))==0,"child process failed")
            v=json.loads(data)
            need(isinstance(v,dict) and set(v)=={"index","status","chain"} and type(v["index"]) is int and v["index"]==index and v["status"] in ("passed","failed") and isinstance(v["chain"],list) and len(v["chain"])<=6,"child schema")
            for row in v["chain"]:
                need(isinstance(row,dict) and set(row)=={"kind","dependency"} and all(isinstance(x,str) for x in row.values()) and row["kind"] in KINDS and row["dependency"] in SAFE_ROOTS|{"unknown"},"child chain")
            need((v["status"]=="passed")== (not v["chain"]),"child status")
            print("REPAIR_IMPORT "+json.dumps(v,separators=(",",":")),flush=True)
            passed+=int(v["status"]=="passed")
        finally:
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            p.stdout.close();p.wait(timeout=3)
    need(passed==len(TARGETS),"repair import checks failed; no publication")
    print("PASS repair smoke "+str(passed)+"/"+str(len(TARGETS)),flush=True)
if __name__=="__main__":
    try:
        if len(sys.argv)==2:child(int(sys.argv[1]))
        else:need(len(sys.argv)==1,"arguments");batch()
    except Exception:raise SystemExit("BLOCKED build import verification") from None
