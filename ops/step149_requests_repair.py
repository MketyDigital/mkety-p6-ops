"""Reviewed requests-only repair candidate. No network or installation here.
Verify the public wheel and existing dependency closure before an authorized
build; no implicit repair of additional packages.
"""
import hashlib,importlib.metadata as md,sys,zipfile
from email.parser import BytesParser
from pathlib import Path
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
VERSION="2.34.2"
WHEEL="requests-2.34.2-py3-none-any.whl"
SHA="2a0d60c172f83ac6ab31e4554906c0f3b3588d37b5cb939b1c061f4907e278e0"
EXPECTED={"charset-normalizer":">=2,<4","idna":">=2.5,<4","urllib3":">=1.26,<3","certifi":">=2023.5.7"}
def need(ok,label):
    if not ok:raise ValueError(label)
def read_wheel(path):
    need(path.name==WHEEL and path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=200000,"wheel size/name")
    raw=path.read_bytes()
    need(hashlib.sha256(raw).hexdigest()==SHA,"wheel digest")
    with zipfile.ZipFile(path) as z:
        entries=z.infolist()
        need(len(entries)<=300 and sum(x.file_size for x in entries)<=2000000,"wheel expansion bound")
        names=[x.filename for x in entries]
        need(len(names)==len(set(names)),"duplicate wheel members")
        need(all(not x.startswith("/") and "\\" not in x and ".." not in x.split("/") for x in names),"wheel paths")
        m=[x for x in entries if x.filename=="requests-2.34.2.dist-info/METADATA"]
        need(len(m)==1 and m[0].file_size<=65536,"metadata envelope")
        meta=BytesParser().parsebytes(z.read(m[0]))
    need(meta["Name"]=="requests" and meta["Version"]==VERSION,"wheel identity")
    need(SpecifierSet(meta["Requires-Python"])==SpecifierSet(">=3.10"),"Python requirement")
    reqs={}
    for item in meta.get_all("Requires-Dist",[]):
        r=Requirement(item)
        if r.marker is not None and not r.marker.evaluate({"extra":""}):continue
        name=canonicalize_name(r.name)
        need(name not in reqs and not r.url and not r.extras,"mandatory requirement shape")
        reqs[name]=r.specifier
    need(set(reqs)==set(EXPECTED) and all(reqs[k]==SpecifierSet(v) for k,v in EXPECTED.items()),"exact mandatory dependency set")
    return reqs
def closure(reqs,distribution=md.distribution):
    states={}
    for name,rule in sorted(reqs.items()):
        try:version=distribution(name).version
        except md.PackageNotFoundError:states[name]="missing";continue
        states[name]="compatible" if rule.contains(version,prereleases=False) else "incompatible"
    return states
def main():
    need(len(sys.argv)==3 and sys.argv[1] in ("wheel","base"),"usage: wheel|base wheel-path")
    reqs=read_wheel(Path(sys.argv[2]))
    print("PASS exact public requests wheel checksum, metadata and four mandatory requirements",flush=True)
    if sys.argv[1]=="base":
        need(sys.version_info>=(3,10),"base Python")
        try:md.distribution("requests")
        except md.PackageNotFoundError:pass
        else:raise ValueError("requests metadata already present; inspect instead of overwrite")
        states=closure(reqs)
        for name,status in states.items():print("CLOSURE "+name+" "+status,flush=True)
        need(all(x=="compatible" for x in states.values()),"base closure incomplete; do not install or upgrade")
        print("PASS existing dependency closure compatible; no installation performed",flush=True)
if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,TypeError,OSError,zipfile.BadZipFile):raise SystemExit("BLOCKED wheel or base compatibility gate") from None
