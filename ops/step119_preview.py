"""Compile-only v4 bootstrap from exact failed v3 payload.
Replace embedded modules and fresh scope only. No job writes or starts.
"""
import ast,base64,hashlib,zlib,os
from pathlib import Path
import step90_gpu as g
from step104_cpu_preview import GPU_SHA,isolate
from step95_integration import syntax_equal
from step119_bootstrap import SCOPE,REQUEST_SHA
OLD="mkety-synthetic-a100-20261231-v3"
OLD_NAMES=("step94_diagnostic","step95_integration","step96_attachment","step97_bootstrap")
NAMES=("step115_import_failure_detail","step116_diagnostic","step95_integration","step117_attachment","step119_bootstrap")
need=g.require
def module_records(names):
    records=[]
    for name in names:
        raw=Path(__file__).with_name(name+".py").read_bytes()
        need(0<len(raw)<65536,"module bound")
        compile(raw,name,"exec")
        records.append((name,hashlib.sha256(raw).hexdigest(),base64.b64encode(zlib.compress(raw,9)).decode("ascii")))
    return records
def replace_literal(source,node,value):
    literal=ast.get_source_segment(source,node)
    need(isinstance(literal,str) and source.count(literal)==1,"unique literal")
    return source.replace(literal,repr(value))
def preview(job):
    c=g.container(job);need(g.payload(c)==GPU_SHA and c.get("image")==g.IMAGE,"exact failed GPU payload")
    original=c["args"][0];tree=ast.parse(original)
    children=[n for n in ast.walk(tree) if isinstance(n,ast.Constant) and isinstance(n.value,str) and "def restrict_local():" in n.value]
    need(len(children)==1 and original.count(OLD)==1 and SCOPE not in original,"fresh scope binding")
    child=children[0].value;ct=ast.parse(child)
    loaders=[n for n in ast.walk(ct) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'sys.modules["step97_bootstrap"].attach(b)' in n.value]
    need(len(loaders)==1,"exact old loader")
    loader=loaders[0].value;lt=ast.parse(loader)
    bindings=[n.value for n in ast.walk(lt) if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id=="modules"]
    need(len(bindings)==1,"module binding")
    old=ast.literal_eval(bindings[0]);expected=module_records(OLD_NAMES)
    need(isinstance(old,list) and len(old)==len(expected),"old module count")
    for (name,digest,data),(ename,edigest,edata) in zip(old,expected):
        need(name==ename and digest==edigest and len(data)<65536,"old module digest")
        raw=zlib.decompress(base64.b64decode(data,validate=True))
        need(len(raw)<65536 and hashlib.sha256(raw).hexdigest()==digest and raw==zlib.decompress(base64.b64decode(edata)),"exact embedded module")
    newloader=replace_literal(loader,bindings[0],module_records(NAMES))
    needle='sys.modules["step97_bootstrap"].attach(b)'
    need(newloader.count(needle)==1,"old attach binding")
    newloader=newloader.replace(needle,'sys.modules["step119_bootstrap"].attach(b)')
    newchild=replace_literal(child,loaders[0],newloader)
    need(newchild.count(OLD)==1,"child scope")
    newchild=newchild.replace(OLD,SCOPE)
    source=replace_literal(original,children[0],newchild)
    for part in (newloader,newchild,source):compile(part,"v4-preview","exec")
    need(len(source.encode())<65536,"argument bound")
    # Reverse the exact loader and scope change, compare the whole parent
    # and child AST on this interpreter. The restriction code is byte exact.
    nt=ast.parse(newchild)
    newnodes=[n for n in ast.walk(nt) if isinstance(n,ast.Constant) and n.value==newloader]
    need(len(newnodes)==1,"new loader identity")
    newnodes[0].value=loader
    need(syntax_equal(nt,ast.parse(child.replace(OLD,SCOPE))),"child reversible")
    pt=ast.parse(source)
    newchildren=[n for n in ast.walk(pt) if isinstance(n,ast.Constant) and n.value==newchild]
    need(len(newchildren)==1,"new child identity")
    newchildren[0].value=child
    need(syntax_equal(pt,tree),"parent reversible")
    f=[n for n in ast.parse(newchild).body if isinstance(n,ast.FunctionDef) and n.name=="restrict_local"]
    need(len(f)==1 and ast.get_source_segment(newchild,f[0])==isolate(job),"exact unchanged isolation source")
    candidate=dict(c);candidate["args"]=[source]
    print("PASS exact prior loader modules verified; v4 scope and versioned attachment compile; parent and child reversible",flush=True)
    print("PLAN v4 GPU payload SHA256 "+g.payload(candidate)+" bytes "+str(len(source.encode()))+" request "+REQUEST_SHA,flush=True)
    return source
def main():
    a=g.cli(["account","show"]);need(a.get("id")==g.SUB==os.environ["SUB"] and a.get("tenantId")==os.environ["TENANT"],"subscription")
    gpu=g.arm_get(g.GPU);g.hist(g.CPU,9,9);g.hist(g.GPU,6,1)
    preview(gpu)
    print("HOLD no v4 storage seed, GPU mutation or dispatch; compile-only candidate",flush=True)
if __name__=="__main__":
    try:main()
    except (ValueError,TypeError,KeyError,SyntaxError):raise SystemExit("BLOCKED unexpected v4 preview") from None
