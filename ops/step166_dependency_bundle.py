"""Consolidated offline repair: exact three missing distributions only.
Compare all active mandatory requirements before/after, not just requests.
No model loading, implicit upgrades, or dependency resolution against network.
"""
import hashlib,importlib.metadata as md,json,sys,zipfile
from email.parser import BytesParser
from pathlib import Path
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from step149_requests_repair import read_wheel
PINS={
 "requests":("2.34.2","requests-2.34.2-py3-none-any.whl","2a0d60c172f83ac6ab31e4554906c0f3b3588d37b5cb939b1c061f4907e278e0"),
 "charset-normalizer":("3.5.3","charset_normalizer-3.5.3-py3-none-any.whl","96e268b0cbda016ac519513294fcd17032264085b600abaac58b93049477e132"),
 "urllib3":("2.8.1","urllib3-2.8.1-py3-none-any.whl","12e17a1ecf5a4b92c85b50e43c624b039033bf0ffadb98f77cd8e53fa57b0435"),
}
def need(ok,label):
    if not ok:raise ValueError(label)
def active(raws):
    result=[]
    for raw in raws:
        need(isinstance(raw,str) and len(raw)<=4096,"requirement bound")
        req=Requirement(raw)
        if req.marker is None or req.marker.evaluate({"extra":""}):result.append(req)
    return result
def wheels(root):
    out={}
    for name,(version,filename,digest) in PINS.items():
        p=root/filename
        need(p.is_file() and not p.is_symlink() and 0<p.stat().st_size<=300000,"wheel bound")
        need(hashlib.sha256(p.read_bytes()).hexdigest()==digest,"wheel hash")
        with zipfile.ZipFile(p) as z:
            entries=z.infolist();names=[x.filename for x in entries]
            need(len(entries)<=500 and len(names)==len(set(names)) and sum(x.file_size for x in entries)<=4000000,"wheel expansion")
            need(all(not x.startswith("/") and "\\" not in x and ".." not in x.split("/") for x in names),"wheel paths")
            m=[x for x in entries if x.filename.endswith(".dist-info/METADATA")]
            need(len(m)==1 and m[0].file_size<=65536,"wheel metadata")
            meta=BytesParser().parsebytes(z.read(m[0]))
        need(canonicalize_name(meta["Name"])==name and meta["Version"]==version,"wheel identity")
        need(SpecifierSet(meta["Requires-Python"]).contains(".".join(map(str,sys.version_info[:3]))),"wheel Python compatibility")
        reqs=active(meta.get_all("Requires-Dist",[]))
        if name=="requests":read_wheel(p)
        else:need(not reqs,"unexpected mandatory supporting dependency")
        out[name]=[version,sorted(str(r) for r in reqs)]
    print("PASS three pinned public wheels and complete mandatory wheel dependency declarations",flush=True)
    return out
def inventory(distributions=md.distributions):
    out={};total=0
    for d in distributions():
        name=canonicalize_name(d.metadata["Name"])
        need(name not in out and len(name)<=160 and len(d.version)<=100,"ambiguous distribution inventory")
        reqs=d.requires or [];total+=len(reqs)
        need(len(reqs)<=2000 and total<=40000 and len(out)<1500,"inventory bounds")
        out[name]=[d.version,sorted(str(r) for r in active(reqs))]
    return out
def issues(data):
    bad=set()
    for name,(_,reqs) in data.items():
        for r in active(reqs):
            dep=canonicalize_name(r.name)
            if dep not in data:bad.add((name,dep,"missing"))
            elif r.specifier and not r.specifier.contains(data[dep][0],prereleases=True):bad.add((name,dep,"version-mismatch"))
    return bad
def plan(base,add):
    need(not(set(base)&set(add)),"existing repair package; no overwrite")
    need(set(add)==set(PINS),"exact additions")
    after=dict(base,**add)
    old=issues(base);new=issues(after)
    need(not(new-old),"new dependency conflict or unresolved repair closure")
    need(not any(row[0] in add or row[1] in add for row in new),"repair closure incomplete")
    return after,old,new
def main():
    need(len(sys.argv)==3 and sys.argv[1] in ("wheel","before","after"),"usage")
    root=Path(sys.argv[2]);add=wheels(root)
    if sys.argv[1]=="wheel":return
    current=inventory();p=root/"before.json"
    if sys.argv[1]=="before":
        after,old,new=plan(current,add)
        with p.open("x") as f:json.dump(current,f,sort_keys=True,separators=(",",":"))
        print("PASS planned repair closure complete; no new requirement conflicts",flush=True)
        print("METADATA prior issues "+str(len(old))+" projected remaining "+str(len(new)),flush=True)
    else:
        need(p.is_file() and not p.is_symlink() and p.stat().st_size<=8000000,"before inventory")
        before=json.loads(p.read_text());after,old,new=plan(before,add)
        # Only versions and normalized active dependency declarations may be
        # compared here. No raw distribution inventory leaves the build.
        need(current==after,"unexpected installed distribution or metadata change")
        print("PASS exact three distribution additions; all existing versions and active requirements preserved",flush=True)
        print("METADATA remaining pre-existing issues "+str(len(new))+" resolved "+str(len(old-new)),flush=True)
if __name__=="__main__":
    try:main()
    except Exception:raise SystemExit("BLOCKED consolidated dependency gate; no publication") from None
