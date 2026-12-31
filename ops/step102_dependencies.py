"""Bounded static dependency audit for the exact failed v3 image.
No image execution, package install, external data or Azure mutation.
"""
import ast,email.parser,email.policy,gzip,hashlib,io,json,os,posixpath,re,tarfile,urllib.parse
import step93_image_source as b
from step95_integration import RUNNER_SHA
PKGS={"ltx-core","ltx-pipelines","torch","torchvision","torchaudio","transformers","accelerate","diffusers","safetensors","einops","av","numpy","scipy","sentencepiece","protobuf","tokenizers","huggingface-hub","pillow","peft","flash-attn","xformers","triton","bitsandbytes","torchao","opencv-python","opencv-python-headless","tqdm","requests","packaging","pydantic","imageio","imageio-ffmpeg","soundfile","librosa","onnxruntime","omegaconf","regex","ninja","typing-extensions"}
MODULES={p.replace("-","_") for p in PKGS}|{"PIL","cv2","google","ltx_core","ltx_pipelines","importlib","sys","os","pathlib","argparse","logging","typing","dataclasses","functools","math","time","collections","contextlib","json","inspect","enum","itertools","abc","random","warnings"}
VERSION=re.compile(r"[0-9][0-9A-Za-z.+!_-]{0,79}")
def norm(v):return re.sub(r"[-_.]+","-",v.lower())
def need(ok,label):b.need(ok,label)
def safe_metadata(data):
    msg=email.parser.BytesParser(policy=email.policy.default).parsebytes(data,headersonly=True)
    name=norm(msg.get("Name",""));ver=msg.get("Version","")
    if name not in PKGS or not VERSION.fullmatch(ver):return None
    req=set()
    for line in msg.get_all("Requires-Dist",[]):
        m=re.match(r"^\s*([A-Za-z0-9_.-]+)",line)
        if m and norm(m.group(1)) in PKGS:req.add(norm(m.group(1)))
    return name,ver,sorted(req)
def examine_layer(raw):
    if raw[:2]==b"\x1f\x8b":
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:data=f.read(b.MAX_TAR+1)
    else:data=raw
    need(len(data)<=b.MAX_TAR,"expanded layer bound")
    findings={};sources={};white=set();all_names=set()
    with tarfile.open(fileobj=io.BytesIO(data),mode="r:") as t:
        for i,m in enumerate(t):
            need(i<50000,"member bound")
            p=posixpath.normpath(m.name)
            need(not p.startswith("/") and p!=".." and not p.startswith("../"),"unsafe member")
            all_names.add(p)
            if posixpath.basename(p).startswith(".wh."):white.add(p)
            is_meta=bool(re.search(r"/[^/]+\.dist-info/METADATA$",p))
            is_src=p in ("opt/mkety-ltx/runner.py","opt/mkety-ltx/benchmark_runtime.py") or bool(re.search(r"(?:^|/)(?:ltx_core|ltx_pipelines)/(?:__init__|distilled)\.py$",p))
            if not (is_meta or is_src):continue
            if not m.isfile() or not 0<m.size<=512*1024:continue
            f=t.extractfile(m);need(f is not None,"member read")
            content=f.read(512*1024+1);need(len(content)==m.size,"member length")
            if is_meta:
                q=safe_metadata(content)
                if q:findings[p]=q
            else:sources[p]=content
    return findings,sources,white,all_names
def main():
    a=b.az(["account","show"])
    need(a and os.environ["SUB"]==b.SUB and a.get("id")==b.SUB and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","subscription")
    jobpath=b.RG+"/providers/Microsoft.App/jobs/mkety-ltx-synthetic-a100-v1"
    j=b.get(jobpath,b.API);h=b.get(jobpath+"/executions","2026-01-01")
    need(j and h and not h.get("nextLink"),"exact job/history")
    cs=j.get("properties",{}).get("template",{}).get("containers",[])
    expected={"mkety-ltx-synthetic-a100-v1-"+x for x in ("28of2l7","bbcng8k","qi91p66","775mdnz","26coree","4r91944")}
    need(len(cs)==1 and cs[0].get("image")==b.REG+"/"+b.REPO+"@"+b.DIGEST and hashlib.sha256(json.dumps({"command":cs[0].get("command") or [],"args":cs[0].get("args") or []},sort_keys=True,separators=(",",":")).encode()).hexdigest()=="5a3ff17656fe971e608579e5eee26d951caa5b9b3434ace7f1994a3407aa5146","exact instrumented payload")
    rows=h.get("value",[])
    need(len(rows)==6 and {x.get("name","").rsplit("/",1)[-1] for x in rows}==expected and all(x.get("properties",{}).get("status") in ("Succeeded","Failed") for x in rows),"six terminal histories")
    login=b.az(["acr","login","--name","mketyprodacr","--subscription",b.SUB,"--expose-token"])
    need(login and login.get("loginServer")==b.REG and isinstance(login.get("accessToken"),str),"existing ACR auth")
    form=urllib.parse.urlencode({"grant_type":"refresh_token","service":b.REG,"scope":"repository:"+b.REPO+":pull","refresh_token":login["accessToken"]}).encode()
    raw=b.request("https://"+b.REG+"/oauth2/token",method="POST",data=form)
    need(raw is not None,"registry token exchange")
    token=json.loads(raw).get("access_token");need(isinstance(token,str) and bool(token),"pull token")
    del login,form,raw
    url="https://"+b.REG+"/v2/"+b.REPO
    raw=b.request(url+"/manifests/"+b.DIGEST,token=token,accept="application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json")
    need(raw is not None and b.sha(raw)==b.DIGEST,"manifest binding")
    m=json.loads(raw);layers=m["layers"];cfg=m["config"]
    need(1<=len(layers)<=100 and all(b.valid_digest(x.get("digest")) and type(x.get("size")) is int and x["size"]>=0 for x in layers) and b.valid_digest(cfg.get("digest")) and type(cfg.get("size")) is int and 0<cfg["size"]<=1024*1024,"manifest bounds")
    raw=b.request(url+"/blobs/"+cfg["digest"],token=token,limit=cfg["size"],blob=True)
    need(raw is not None and len(raw)==cfg["size"] and b.sha(raw)==cfg["digest"],"configuration digest")
    c=json.loads(raw);hist=c.get("history",[])
    need(isinstance(hist,list) and len(hist)<=200 and len(c.get("rootfs",{}).get("diff_ids",[]))==len(layers),"configuration shape")
    print("PASS exact pinned runtime manifest and configuration verified; six terminal GPU histories",flush=True)
    # History is a build-intent hint only, not an installed-package inventory.
    # Never print raw commands, arguments, paths, env values or private names.
    for n,x in enumerate(hist):
        cmd=x.get("created_by","")
        if not isinstance(cmd,str) or len(cmd)>65536:continue
        lc=cmd.lower()
        if "pip" in lc and ("install" in lc or "uv pip" in lc):
            mentions=[p for p in sorted(PKGS) if re.search(r"(?<![a-z0-9])"+re.escape(p).replace(r"\-",r"[-_]")+r"(?![a-z0-9])",lc)]
            print("BUILD package-install history index "+str(n)+" no-deps="+str("--no-deps" in lc)+" mentions="+(",".join(mentions) or "none allowlisted"),flush=True)
    env=c.get("config",{}).get("Env",[])
    print("BUILD PYTHONPATH declared "+str(any(isinstance(x,str) and x.startswith("PYTHONPATH=") for x in env)),flush=True)
    # Reverse contiguous upper layers only; stop before a large layer.
    # Results in unscanned layers are unknown, never declared absent.
    total=0;count=0;found={};sources={};upper=set();white=set()
    for layer in reversed(layers):
        if layer["size"]>b.CAP-total:
            print("HOLD next layer exceeds existing 32MiB cumulative bound; lower dependency contents unverified",flush=True);break
        need(layer.get("mediaType") in ("application/vnd.oci.image.layer.v1.tar+gzip","application/vnd.docker.distribution.manifest.v2+json","application/vnd.docker.image.rootfs.diff.tar.gzip","application/vnd.oci.image.layer.v1.tar"),"layer format")
        raw=b.request(url+"/blobs/"+layer["digest"],token=token,limit=layer["size"],blob=True)
        need(raw is not None and len(raw)==layer["size"] and b.sha(raw)==layer["digest"],"layer digest")
        total+=len(raw);count+=1
        meta,src,w,paths=examine_layer(raw)
        for p,v in meta.items():
            if p not in upper and not b.hidden(p,white):found[p]=v
        for p,v in src.items():
            if p not in upper and not b.hidden(p,white):sources[p]=v
        upper.update(paths);white.update(w)
        need(len(upper)<=200000,"aggregate path bound")
    print("REGISTRY scanned upper layers "+str(count)+" of "+str(len(layers))+"; verified bytes "+str(total),flush=True)
    for p,(name,ver,req) in sorted(found.items(),key=lambda x:x[1][0]):
        print("PACKAGE observed "+name+" "+ver+" declared allowlisted dependencies "+(",".join(req) or "none"),flush=True)
    r=sources.get("opt/mkety-ltx/runner.py")
    need(r is not None and hashlib.sha256(r).hexdigest()==RUNNER_SHA,"exact runner source")
    tree=ast.parse(r)
    fn=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="command"]
    need(len(fn)==1,"command source")
    literals={n.value for n in ast.walk(fn[0]) if isinstance(n,ast.Constant) and isinstance(n.value,str)}
    need("-m" in literals and "ltx_pipelines." in literals and "distilled" in literals,"text inference entrypoint")
    print("PASS exact runner invokes Python module ltx_pipelines.distilled for text fixture",flush=True)
    for p,data in sources.items():
        if p in ("opt/mkety-ltx/runner.py","opt/mkety-ltx/benchmark_runtime.py"):continue
        imports=set()
        for n in ast.walk(ast.parse(data)):
            if isinstance(n,ast.Import):imports.update(x.name.split(".")[0] for x in n.names)
            if isinstance(n,ast.ImportFrom) and n.module and not n.level:imports.add(n.module.split(".")[0])
        safe=sorted(imports&MODULES)
        print("IMPORT observed "+("ltx_pipelines.distilled" if p.endswith("/distilled.py") else "package-init")+" allowlisted roots "+(",".join(safe) or "none")+" other count "+str(len(imports-MODULES)),flush=True)
    from step104_smoke_compare import inspect_smoke
    inspect_smoke(sources["opt/mkety-ltx/benchmark_runtime.py"],r)
    # Inspect the exact deployed isolation function's dependencies without
    # exposing source. This is for reuse in a separately authorized CPU test.
    outer=ast.parse(cs[0]["args"][0])
    children=[x.value for x in ast.walk(outer) if isinstance(x,ast.Constant) and isinstance(x.value,str) and "def restrict_local():" in x.value]
    need(len(children)==1,"exact nested restriction child")
    child=ast.parse(children[0]);fn=[x for x in child.body if isinstance(x,ast.FunctionDef) and x.name=="restrict_local"]
    need(len(fn)==1,"exact isolation function")
    fixed={"os","sys","ctypes","errno","socket","resource","stat","Path","subprocess","json","hashlib","time","torch","fcntl","platform","struct","signal"}
    imports=set()
    for n in child.body:
        if isinstance(n,ast.Import):imports.update(x.name for x in n.names)
        if isinstance(n,ast.ImportFrom) and n.module:imports.add(n.module)
    import symtable
    table=symtable.symtable(children[0],"<reviewed-isolation-child>","exec")
    subs=[x for x in table.get_children() if x.get_name()=="restrict_local"];need(len(subs)==1,"isolation symbols")
    names={x.get_name() for x in subs[0].get_symbols() if x.is_global() and x.is_referenced()}
    print("ISOLATION existing child imported allowlisted modules "+",".join(sorted(imports&fixed))+" other count "+str(len(imports-fixed)),flush=True)
    print("ISOLATION function external allowlisted names "+",".join(sorted(names&fixed))+" other count "+str(len(names-fixed)),flush=True)
    print("ISOLATION function AST sha256 "+hashlib.sha256(ast.dump(fn[0],include_attributes=False).encode()).hexdigest(),flush=True)
    print("HOLD preserve exact existing restriction AST in proposed CPU-only import bootstrap; CPU live compatibility not established",flush=True)
    print("HOLD static metadata cannot identify exact ImportError symbol, verify binary ABI, or prove installed packages in unscanned layers",flush=True)
    print("PASS dependency audit completed without image execution, installs, GPU or new permission",flush=True)
if __name__=="__main__":
    try:main()
    except (KeyError,ValueError,TypeError,SyntaxError,OSError,tarfile.TarError):raise SystemExit("BLOCKED unexpected bounded dependency audit data") from None
