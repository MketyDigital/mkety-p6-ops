"""Preview exact v5 GPU template using accepted repaired image, original
restriction policy and instrumented v4 attachment with only scope/request changes.
"""
import ast,base64,copy,hashlib,re,zlib
from pathlib import Path
import step90_gpu as g
from step95_integration import syntax_equal
from step119_preview import NAMES,module_records,replace_literal
from step122_gpu import CANDIDATE as PRIOR,REQUEST as OLD_REQUEST
from step175_seed import OLD,NEW
IMAGE="mketyprodacr.azurecr.io/studio-ltx-runtime@sha256:16baf6f2a3c6a0703790ee27065e992a7815b5ad14889653680f718dd44f585d"
need=g.require
def preview(job,request_sha):
    need(re.fullmatch("[0-9a-f]{64}",request_sha) is not None and request_sha!=OLD_REQUEST,"new fixed request")
    c=g.container(job);need(g.payload(c)==PRIOR and c.get("image")==g.IMAGE and c.get("command")==["python","-u","-c"] and len(c.get("args",[]))==1,"prior exact GPU")
    original=c["args"][0];pt=ast.parse(original)
    children=[n for n in ast.walk(pt) if isinstance(n,ast.Constant) and isinstance(n.value,str) and "def restrict_local():" in n.value]
    need(len(children)==1 and original.count(OLD)==1 and NEW not in original,"parent scope")
    child=children[0].value;ct=ast.parse(child)
    loaders=[n for n in ast.walk(ct) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'sys.modules["step119_bootstrap"].attach(b)' in n.value]
    need(len(loaders)==1,"exact v4 loader")
    loader=loaders[0].value;lt=ast.parse(loader)
    bindings=[n.value for n in ast.walk(lt) if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id=="modules"]
    need(len(bindings)==1,"embedded module binding")
    old=ast.literal_eval(bindings[0]);expected=module_records(NAMES)
    need(old==expected,"all exact embedded v4 module records")
    records=list(old)
    name,digest,data=records[-1];need(name=="step119_bootstrap","bootstrap module")
    raw=zlib.decompress(base64.b64decode(data,validate=True))
    need(len(raw)<65536 and hashlib.sha256(raw).hexdigest()==digest,"module digest")
    src=raw.decode();need(src.count(OLD)==1 and src.count(OLD_REQUEST)==1,"bootstrap scope and request binding")
    updated=src.replace(OLD,NEW).replace(OLD_REQUEST,request_sha)
    need(updated.replace(NEW,OLD).replace(request_sha,OLD_REQUEST)==src,"bootstrap reversibility")
    compile(updated,"v5-attachment","exec");newraw=updated.encode()
    records[-1]=(name,hashlib.sha256(newraw).hexdigest(),base64.b64encode(zlib.compress(newraw,9)).decode("ascii"))
    newloader=replace_literal(loader,bindings[0],records)
    newchild=replace_literal(child,loaders[0],newloader)
    need(newchild.count(OLD)==1,"child scope")
    newchild=newchild.replace(OLD,NEW)
    source=replace_literal(original,children[0],newchild)
    for part in (newloader,newchild,source):compile(part,"v5-preview","exec")
    need(len(source.encode())<65536,"argument bound")
    nt=ast.parse(newchild);nodes=[n for n in ast.walk(nt) if isinstance(n,ast.Constant) and n.value==newloader]
    need(len(nodes)==1,"new loader identity");nodes[0].value=loader
    need(syntax_equal(nt,ast.parse(child.replace(OLD,NEW))),"child reversible")
    np=ast.parse(source);nodes=[n for n in ast.walk(np) if isinstance(n,ast.Constant) and n.value==newchild]
    need(len(nodes)==1,"new child identity");nodes[0].value=child
    need(syntax_equal(np,pt),"parent reversible")
    filters=lambda x:[ast.get_source_segment(x,n) for n in ast.parse(x).body if isinstance(n,ast.FunctionDef) and n.name=="restrict_local"]
    need(len(filters(child))==1 and filters(child)==filters(newchild),"exact unchanged network restriction")
    t=copy.deepcopy(g.template(job));cc=t["containers"][0];cc["args"]=[source];cc["image"]=IMAGE
    for m in cc["volumeMounts"]:
        if m["mountPath"] in ("/approval","/work"):
            need(m["subPath"].strip("/")==OLD+m["mountPath"],"prior attempt mount")
            m["subPath"]=m["subPath"].replace(OLD,NEW)
    back=copy.deepcopy(t);bc=back["containers"][0];bc["args"]=c["args"];bc["image"]=c["image"]
    for m in bc["volumeMounts"]:
        if m["mountPath"] in ("/approval","/work"):m["subPath"]=m["subPath"].replace(NEW,OLD)
    need(back==g.template(job),"template scope/image/attachment changes only")
    print("PASS v5 template compile; exact prior modules, restriction and reversible scope/request/image changes only",flush=True)
    print("PLAN GPU payload "+g.payload(cc)+" request "+request_sha+" template "+g.digest(t),flush=True)
    return t
