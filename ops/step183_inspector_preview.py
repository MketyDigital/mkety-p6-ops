"""Step125 protected CPU-only inspection candidate for exact terminal v5 attempt.
No GPU mutation/start; no writable storage, model mount, init, or data deletion.
"""
import base64,copy,hashlib,json,os,sys,time,zlib
from pathlib import Path
import step89_cpu as b
SCOPE="mkety-synthetic-a100-20270101-v5"
need=b.need
def build_source():
    modules=[]
    for name in ("step115_import_failure_detail","step116_diagnostic","step119_inspect"):
        data=Path(__file__).with_name(name+".py").read_bytes()
        need(0<len(data)<65536,"module source bound")
        if name=="step119_inspect":
            old=b"mkety-synthetic-a100-20261231-v4"
            oldsha=b"d3f9c90266af55d5b80b8a2498f89181742905b258ca62e4fb69a83ae9eed865"
            new=SCOPE.encode()
            newsha=b"b1bc609bb1edf3115a49b3c8c005b097b13cce4ae8de46f01422bba77cf2ff3e"
            need(data.count(old)==1 and data.count(oldsha)==1 and new not in data and newsha not in data,"exact prior inspector bindings")
            changed=data.replace(old,new).replace(oldsha,newsha)
            need(changed.replace(new,old).replace(newsha,oldsha)==data,"reversible scope/request")
            data=changed
        compile(data,name,"exec")
        modules.append((name,hashlib.sha256(data).hexdigest(),base64.b64encode(zlib.compress(data,9)).decode("ascii")))
    # Only checked-in diagnostic modules, loaded in memory after UID drop.
    # No network access, external source fetch or filesystem writes.
    source="""import os,sys,types,base64,zlib,hashlib,json,stat
from pathlib import Path
try:
    if os.geteuid()==0:
        os.setgroups([]);os.setgid(10001);os.setuid(10001)
    assert os.geteuid()==10001
    rows=Path('/proc/self/mountinfo').read_text().splitlines()
    for p in ('/approval','/work'):
        assert sum(len(x.split())>4 and x.split()[4]==p for x in rows)==1
        assert os.statvfs(p).f_flag & os.ST_RDONLY
        assert Path(p).is_dir() and not Path(p).is_symlink()
    modules="""+repr(modules)+"""
    for name,digest,data in modules:
        assert name not in sys.modules
        raw=zlib.decompress(base64.b64decode(data,validate=True))
        assert 0<len(raw)<65536 and hashlib.sha256(raw).hexdigest()==digest
        m=types.ModuleType(name);m.__file__='<synthetic-inspection-'+name+'>'
        sys.modules[name]=m;exec(compile(raw,m.__file__,'exec'),vars(m))
    # Print fixed inventory presence separately, so malformed evidence does
    # not hide the fact that a known artifact exists. No arbitrary filenames.
    i=sys.modules['step119_inspect']
    fd=i.open_dir('/work')
    try:
        names=os.listdir(fd);assert len(names)<=100
        inventory={'count':len(names),'unknown':len(set(names)-i.KNOWN),'known':sorted(set(names)&i.KNOWN)}
        print('SYNTHETIC INSPECTION INVENTORY '+json.dumps(inventory,separators=(',',':'),sort_keys=True),flush=True)
    finally:os.close(fd)
    i.main()
except BaseException as exc:
    # Only a fixed error class, not an exception message or traceback.
    classes={'DiagnosticFailure','OSError','FileNotFoundError','PermissionError','AssertionError','ValueError','TypeError','KeyError','ImportError','ModuleNotFoundError','JSONDecodeError'}
    label=type(exc).__name__
    print('BLOCKED INDEPENDENT INSPECTION '+(label if label in classes else 'other'),flush=True)
    raise SystemExit(1) from None
"""
    compile(source,"step100-cpu-inspection","exec")
    need(len(source.encode())<65536,"CPU argument bound")
    return source
if __name__=="__main__":
    source=build_source()
    print("PASS v5 independent read-only inspector payload compiled; no Azure calls or dispatch",flush=True)
    print("PLAN inspection payload SHA256 "+b.ph({"command":["python3","-u","-c"],"args":[source]}),flush=True)
