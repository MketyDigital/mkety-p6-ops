"""Read a bounded subset of the already approved LTX image.
No grants, writes, image execution, raw source, tokens or arbitrary log output.
Stop rather than download a large layer or guess at overlay semantics.
"""
import ast,gzip,hashlib,io,json,os,posixpath,re,subprocess,tarfile
import urllib.request,urllib.error,urllib.parse
SUB="693b87c2-606b-4cd5-8ebb-3b8f36a1a9ad"
REG="mketyprodacr.azurecr.io"
REPO="studio-ltx-runtime"
DIGEST="sha256:fd5ca5f14260ba67a754ca662e847c3b3dfef35254a2e64f02f254f649c6d557"
RG="/subscriptions/"+SUB+"/resourceGroups/mkety-shared-prod-rg"
API="2026-03-02-preview"
CAP=32*1024*1024
MAX_TAR=128*1024*1024
MAX_SOURCE=512*1024
TARGETS={"opt/mkety-ltx/benchmark_runtime.py":"benchmark","opt/mkety-ltx/runner.py":"runner"}
def need(ok,label):
    if not ok:raise SystemExit("BLOCKED "+label)
def az(args):
    p=subprocess.run(["az",*args,"--only-show-errors","-o","json"],capture_output=True,text=True,timeout=45)
    if p.returncode:return None
    try:return json.loads(p.stdout)
    except ValueError:return None
def get(path,version):
    return az(["rest","--method","get","--url","https://management.azure.com"+path+"?api-version="+version,"--subscription",SUB])
def sha(b):return "sha256:"+hashlib.sha256(b).hexdigest()
def valid_digest(d):return isinstance(d,str) and re.fullmatch(r"sha256:[a-f0-9]{64}",d) is not None
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
opener=urllib.request.build_opener(NoRedirect())
def request(url,method="GET",data=None,token=None,accept=None,limit=1024*1024,blob=False):
    headers={"Accept-Encoding":"identity"}
    if token:headers["Authorization"]="Bearer "+token
    if data is not None:headers["Content-Type"]="application/x-www-form-urlencoded"
    if accept:headers["Accept"]=accept
    for _ in range(3):
        parts=urllib.parse.urlsplit(url);host=parts.hostname or ""
        need(parts.scheme=="https" and not parts.username and not parts.password and parts.port in (None,443),"registry URL boundary")
        need(host==REG or (blob and (host.endswith(".blob.core.windows.net") or host.endswith(".data.azurecr.io"))),"registry download host boundary")
        try:
            with opener.open(urllib.request.Request(url,data=data,method=method,headers=headers),timeout=40) as r:
                raw=r.read(limit+1);need(len(raw)<=limit,"registry response exceeds bounded read")
                return raw
        except urllib.error.HTTPError as e:
            if blob and e.code in (301,302,303,307,308):
                next_url=urllib.parse.urljoin(url,e.headers.get("Location",""))
                need(next_url!=url,"registry redirect loop")
                url=next_url
                # Never forward the registry bearer token to a signed blob URL.
                headers.pop("Authorization",None)
                continue
            print("REGISTRY HTTP "+str(e.code),flush=True)
            return None
        except OSError:
            print("REGISTRY network read unavailable",flush=True);return None
    return None
def bounded_tar(raw):
    # Bound expanded bytes as well as compressed bytes. Never extract to disk.
    try:
        if raw[:2]==b"\x1f\x8b":
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:expanded=f.read(MAX_TAR+1)
        else:expanded=raw
        need(len(expanded)<=MAX_TAR,"expanded layer exceeds safe bound")
        with tarfile.open(fileobj=io.BytesIO(expanded),mode="r:") as tf:
            items={};white=set()
            for i,m in enumerate(tf):
                need(i<50000,"layer member cap")
                path=m.name
                while path.startswith("./"):path=path[2:]
                norm=posixpath.normpath(path)
                need(not norm.startswith("/") and norm not in ("..",) and not norm.startswith("../"),"unsafe layer path")
                parent,base=posixpath.split(norm)
                if base.startswith(".wh."):
                    white.add(norm)
                for target in TARGETS:
                    # No symlink, hardlink or non-directory overlay ancestor.
                    if target.startswith(norm+"/") and norm!="." and not m.isdir():
                        need(False,"source ancestor replaced by unsupported layer member")
                    if norm==target:
                        need(target not in items and m.isfile() and 0<m.size<=MAX_SOURCE,"source member type/size")
                        f=tf.extractfile(m);need(f is not None,"source file unavailable")
                        data=f.read(MAX_SOURCE+1);need(len(data)==m.size,"source read mismatch")
                        items[target]=data
            return items,white
    except (tarfile.TarError,EOFError,OSError):
        raise SystemExit("BLOCKED layer format could not be verified") from None
def hidden(target,white):
    bits=target.split("/")
    for i in range(len(bits)):
        parent="/".join(bits[:i])
        name=bits[i]
        if posixpath.join(parent,".wh."+name) in white:return True
        if posixpath.join(parent,".wh..wh..opq") in white:return True
    return False
def call_name(n):
    if isinstance(n,ast.Name):return n.id
    if isinstance(n,ast.Attribute):
        base=call_name(n.value)
        return base+"."+n.attr if base else n.attr
    return ""
def facts(label,data):
    tree=ast.parse(data.decode("utf-8"))
    print("SOURCE "+label+" sha256 "+hashlib.sha256(data).hexdigest()+" bytes "+str(len(data)),flush=True)
    targets={"benchmark":("synthetic_a100","load_verified_weights","load_weights","run_command","execute","main"),
             "runner":("execute","load_weights","run_command","validate_request","command","checked_source","probe")}[label]
    allowed={"execute","runner.execute","r.execute","load_weights","load_verified_weights","run_command","validate_request","checked_source","probe","command","digest","hashlib.file_digest","json.dump","json.dumps","json.load","Path","open","write_text","write_bytes","rename","unlink","subprocess.run","subprocess.Popen","time.monotonic","require","torch.cuda.is_available","torch.cuda.device_count","torch.cuda.get_device_properties","math.ceil","process.wait","os.killpg","print"}
    for node in tree.body:
        if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) or node.name not in targets:continue
        end=getattr(node,"end_lineno",node.lineno)
        print("FUNCTION "+label+" "+node.name+" lines "+str(node.lineno)+"-"+str(end),flush=True)
        args=node.args.posonlyargs+node.args.args+node.args.kwonlyargs
        print("FACT "+label+" "+node.name+" argument count "+str(len(args))+" default count "+str(len(node.args.defaults)+sum(x is not None for x in node.args.kw_defaults)),flush=True)
        events=[]
        for x in ast.walk(node):
            if isinstance(x,ast.Call):
                n=call_name(x.func)
                if n in allowed or n.rsplit(".",1)[-1] in {"write_text","write_bytes","rename","unlink"}:
                    safe=n if n in allowed else n.rsplit(".",1)[-1]
                    events.append((x.lineno,"call "+safe))
                if n in ("subprocess.Popen","subprocess.run"):
                    for kw in x.keywords:
                        if kw.arg in ("stdout","stderr"):
                            val=call_name(kw.value)
                            if val in ("subprocess.DEVNULL","subprocess.PIPE"):events.append((x.lineno,kw.arg+" "+val))
            elif isinstance(x,ast.Constant) and isinstance(x.value,str) and x.value in {"request.json","result.json","output.mp4","pending.mp4","native.mp4","manifest.json"}:
                events.append((x.lineno,"artifact "+x.value))
            elif isinstance(x,ast.ExceptHandler):events.append((x.lineno,"exception handler"))
        for line,label2 in sorted(set(events))[:60]:
            print("STAGE "+label+" "+node.name+" line "+str(line)+" "+label2,flush=True)
    if label=="benchmark":
        need(any(isinstance(x,ast.FunctionDef) and x.name=="synthetic_a100" for x in tree.body),"synthetic entrypoint missing")
    return tree
def main():
    a=az(["account","show"])
    need(a and os.environ["SUB"]==SUB and a.get("id")==SUB and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","subscription")
    job=get(RG+"/providers/Microsoft.App/jobs/mkety-ltx-synthetic-a100-v1",API)
    need(job is not None,"GPU metadata")
    c=job.get("properties",{}).get("template",{}).get("containers",[])
    need(len(c)==1 and c[0].get("image")==REG+"/"+REPO+"@"+DIGEST,"pinned image mismatch")
    h=get(RG+"/providers/Microsoft.App/jobs/mkety-ltx-synthetic-a100-v1/executions","2026-01-01")
    need(h and not h.get("nextLink") and len(h.get("value",[]))==5 and all(x.get("properties",{}).get("status") in ("Succeeded","Failed") for x in h["value"]),"GPU history")
    registry=get(RG+"/providers/Microsoft.ContainerRegistry/registries/mketyprodacr","2025-11-01")
    if registry is None:registry=get(RG+"/providers/Microsoft.ContainerRegistry/registries/mketyprodacr","2023-07-01")
    need(registry and registry.get("properties",{}).get("loginServer")==REG and registry.get("properties",{}).get("adminUserEnabled") is False,"registry metadata")
    mode=registry.get("properties",{}).get("roleAssignmentMode")
    print("PASS exact pinned LTX image and five terminal GPU executions",flush=True)
    print("REGISTRY access mode "+(mode if mode in ("LegacyRegistryPermissions","AbacRepositoryPermissions","rbac","rbac-abac") else "not reported"),flush=True)
    login=az(["acr","login","--name","mketyprodacr","--subscription",SUB,"--expose-token"])
    if not login or login.get("loginServer")!=REG or not isinstance(login.get("accessToken"),str):
        raise SystemExit("BLOCKED existing auditor registry authentication unavailable; no permission changes")
    form=urllib.parse.urlencode({"grant_type":"refresh_token","service":REG,"scope":"repository:"+REPO+":pull","refresh_token":login["accessToken"]}).encode()
    raw=request("https://"+REG+"/oauth2/token",method="POST",data=form)
    need(raw is not None,"existing registry pull authorization unavailable")
    token=json.loads(raw).get("access_token");need(isinstance(token,str) and bool(token),"registry pull token unavailable")
    del login,form,raw
    accept="application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json"
    raw=request("https://"+REG+"/v2/"+REPO+"/manifests/"+DIGEST,token=token,accept=accept)
    need(raw is not None and sha(raw)==DIGEST,"exact manifest read unavailable")
    manifest=json.loads(raw);layers=manifest.get("layers")
    need(isinstance(layers,list) and 1<=len(layers)<=100 and all(isinstance(x,dict) and valid_digest(x.get("digest")) and type(x.get("size")) is int and x["size"]>=0 for x in layers),"manifest layer schema")
    print("PASS exact registry manifest verified; "+str(len(layers))+" layers",flush=True)
    found={};total=0
    for layer in reversed(layers):
        if set(found)==set(TARGETS):break
        if layer["size"]>CAP-total:
            print("HOLD next required image layer exceeds 32 MiB total transfer bound; no large pull",flush=True);break
        need(layer.get("mediaType") in ("application/vnd.oci.image.layer.v1.tar+gzip","application/vnd.docker.image.rootfs.diff.tar.gzip","application/vnd.oci.image.layer.v1.tar"),"unsupported layer media type")
        raw=request("https://"+REG+"/v2/"+REPO+"/blobs/"+layer["digest"],token=token,limit=layer["size"],blob=True)
        need(raw is not None and len(raw)==layer["size"] and sha(raw)==layer["digest"],"verified layer download unavailable")
        total+=len(raw)
        items,white=bounded_tar(raw)
        for target in TARGETS:
            if target in found:continue
            if target in items:found[target]=items[target]
            elif hidden(target,white):raise SystemExit("BLOCKED source hidden by overlay whiteout")
    print("REGISTRY verified layer bytes "+str(total)+" source files "+str(len(found)),flush=True)
    for target,data in found.items():facts(TARGETS[target],data)
    need(set(found)==set(TARGETS),"both exact runtime source files not recovered within bound")
    print("PASS bounded pinned-image static source analysis; no image execution, GPU, raw source or permission changes",flush=True)
if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,TypeError,SyntaxError,subprocess.TimeoutExpired):raise SystemExit("BLOCKED unexpected registry or source shape; no retry or access expansion") from None
