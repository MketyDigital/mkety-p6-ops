"""Temporary, pinned wheel installer for the pip-free runtime.
No installer distribution is installed. Caller enforces network isolation.
"""
import hashlib,os,stat,subprocess,sys,tempfile,zipfile
from email.parser import BytesParser
from pathlib import Path
from packaging.specifiers import SpecifierSet
from step166_dependency_bundle import PINS,wheels,active,inventory
NAME="installer-1.1.0-py3-none-any.whl"
SHA="f55f5728ff61d3dd54dbc5a397cf3f7307cb64b180c20b72afbebf01c9e2c8a0"
def need(ok,label):
    if not ok:raise ValueError(label)
def unpack(root,target):
    p=root/NAME
    need(p.is_file() and not p.is_symlink() and 0<p.stat().st_size<=600000,"installer size")
    need(hashlib.sha256(p.read_bytes()).hexdigest()==SHA,"installer hash")
    with zipfile.ZipFile(p) as z:
        entries=z.infolist();names=[x.filename for x in entries]
        need(len(entries)<=500 and len(names)==len(set(names)) and sum(x.file_size for x in entries)<=4000000,"installer archive bound")
        need(all(not x.filename.startswith("/") and "\\" not in x.filename and ".." not in x.filename.split("/") and not stat.S_ISLNK(x.external_attr>>16) for x in entries),"installer paths")
        m=[x for x in entries if x.filename=="installer-1.1.0.dist-info/METADATA"]
        need(len(m)==1 and m[0].file_size<=65536,"installer metadata")
        meta=BytesParser().parsebytes(z.read(m[0]))
        need(meta["Name"]=="installer" and meta["Version"]=="1.1.0" and not active(meta.get_all("Requires-Dist",[])),"installer identity and closure")
        need(SpecifierSet(meta["Requires-Python"]).contains(".".join(map(str,sys.version_info[:3]))),"installer Python compatibility")
        z.extractall(target)
    print("PASS pinned temporary installer wheel; no installer dependencies",flush=True)
def install(root):
    wheels(root)
    before=inventory()
    need(not (set(before)&set(PINS)),"repair distributions already present")
    with tempfile.TemporaryDirectory(prefix="p6-wheel-installer-") as t:
        unpack(root,Path(t))
        env=dict(os.environ,PYTHONPATH=t,PYTHONDONTWRITEBYTECODE="1",PYTHONNOUSERSITE="1")
        argv=[sys.executable,"-B","-m","installer","--no-compile-bytecode","--validate-record","all"]
        argv.extend(str((root/PINS[n][1]).resolve(strict=True)) for n in sorted(PINS))
        r=subprocess.run(argv,env=env,cwd=t,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=90)
        need(r.returncode==0,"temporary installer failed")
    after=inventory()
    need(set(after)-set(before)==set(PINS) and set(before)<=set(after),"temporary installer persisted or unexpected delta")
    need(all(after[n]==before[n] for n in before),"existing distribution changed")
    print("PASS offline wheel installation without pip or permanent installer",flush=True)
if __name__=="__main__":
    try:
        need(len(sys.argv)==2,"usage");install(Path(sys.argv[1]).resolve(strict=True))
    except Exception:raise SystemExit("BLOCKED temporary wheel installer gate") from None
