"""Version inventory gate for a requests-only repair, not a live deployment."""
import importlib.metadata as md, json, os, sys
from pathlib import Path
from packaging.utils import canonicalize_name
from step149_requests_repair import VERSION
def need(ok,label):
    if not ok:raise ValueError(label)
def inventory(distributions=md.distributions):
    out={}
    for d in distributions():
        name=canonicalize_name(d.metadata["Name"])
        need(name not in out and len(name)<=160 and len(d.version)<=100,"ambiguous distribution inventory")
        out[name]=d.version
    need(len(out)<=500,"inventory bound")
    return out
def verify(before,after):
    need("requests" not in before,"requests existed before")
    need(after==dict(before,requests=VERSION),"unexpected distribution change")
def main():
    need(len(sys.argv)==3 and sys.argv[1] in ("before","after"),"mode")
    path=Path(sys.argv[2])
    if sys.argv[1]=="before":
        data=inventory();need("requests" not in data,"requests existed before")
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"w") as f:json.dump(data,f,sort_keys=True,separators=(",",":"))
        print("PASS base distribution inventory recorded privately",flush=True)
    else:
        need(path.is_file() and not path.is_symlink() and path.stat().st_size<100000,"inventory file")
        verify(json.loads(path.read_text()),inventory())
        print("PASS requests is sole distribution addition; existing versions unchanged",flush=True)
if __name__=="__main__":
    try:main()
    except Exception:raise SystemExit("BLOCKED dependency inventory comparison") from None
