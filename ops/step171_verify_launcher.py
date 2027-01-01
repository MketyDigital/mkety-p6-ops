"""Preserve the installer-selected Python across clean CPU smoke launch."""
import hashlib,importlib.util,importlib.metadata as md,json,os,sys
from pathlib import Path
ENV={"PATH":"/usr/local/bin:/usr/bin:/bin","PYTHONPATH":"/opt/ltx-core:/opt/ltx-pipelines","HOME":"/tmp","CUDA_VISIBLE_DEVICES":"","HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","PYTHONDONTWRITEBYTECODE":"1","TOKENIZERS_PARALLELISM":"false","OMP_NUM_THREADS":"2","MKL_NUM_THREADS":"2","PYTHONCOERCECLOCALE":"0","PYTHONUTF8":"1"}
MODULES=("packaging","requests","charset_normalizer","urllib3")
DISTS=("packaging","requests","charset-normalizer","urllib3")
def need(ok,msg):
    if not ok:raise SystemExit("BLOCKED interpreter "+msg)
def fingerprint():
    need(os.path.isabs(sys.executable) and os.path.isfile(sys.executable),"executable")
    origins={}
    for mod,dist in zip(MODULES,DISTS):
        spec=importlib.util.find_spec(mod)
        need(spec is not None and isinstance(spec.origin,str) and os.path.isfile(spec.origin),"module unavailable "+mod)
        origins[mod]=[spec.origin,md.version(dist)]
    data={"executable":sys.executable,"prefix":sys.prefix,"version":list(sys.version_info[:3]),"modules":origins}
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def main():
    need(len(sys.argv) in (3,4),"arguments")
    mode=sys.argv[1];receipt=Path(sys.argv[2])
    if mode=="record":
        need(len(sys.argv)==3 and os.geteuid()==0,"record mode")
        fd=os.open(receipt,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o444)
        with os.fdopen(fd,"w") as f:f.write(fingerprint()+"\n")
        print("PASS interpreter fingerprint recorded after exact repair",flush=True)
        return
    need(mode in ("launch","clean") and len(sys.argv)==4 and os.geteuid()==10001,"nonroot verification")
    need(receipt.is_file() and not receipt.is_symlink() and receipt.stat().st_size==65,"receipt")
    expected=receipt.read_text().strip()
    need(fingerprint()==expected,"installation and verification Python differ")
    smoke=Path(sys.argv[3]);need(smoke.is_absolute() and smoke.is_file() and not smoke.is_symlink(),"smoke script")
    if mode=="launch":
        print("PASS installer-selected Python retained for clean launch",flush=True)
        os.execve(sys.executable,[sys.executable,"-B",__file__,"clean",str(receipt),str(smoke)],ENV)
    need(dict(os.environ)==ENV,"clean environment")
    print("PASS clean nonroot interpreter and repaired module origins match installation",flush=True)
    os.execve(sys.executable,[sys.executable,"-B",str(smoke)],ENV)
if __name__=="__main__":
    try:main()
    except Exception:raise SystemExit("BLOCKED interpreter startup") from None
