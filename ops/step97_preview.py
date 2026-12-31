"""Compile-only preview of exact prior GPU bootstrap, no Azure writes or execution."""
import ast
import base64
import copy
import hashlib
import json
from pathlib import Path
import zlib
from step90_gpu import NEW_GPU,IMAGE,payload,container
from step95_integration import syntax_equal
OLD="mkety-synthetic-a100-20261231-v2"
NEW="mkety-synthetic-a100-20261231-v3"
NAMES=("step94_diagnostic","step95_integration","step96_attachment","step97_bootstrap")
def need(ok,msg):
    if not ok:raise SystemExit("BLOCKED "+msg)
def embedded():
    modules=[]
    for name in NAMES:
        raw=Path(__file__).with_name(name+".py").read_bytes()
        need(len(raw)<65536,"module source bound")
        compile(raw,name,"exec")
        modules.append((name,hashlib.sha256(raw).hexdigest(),base64.b64encode(zlib.compress(raw,9)).decode("ascii")))
    # Exact checked-in code only; no runtime download, credentials, recovered
    # source or public customer data. Load after the original isolation.
    return """try:
    import sys,types,hashlib,base64,zlib
    modules="""+repr(modules)+"""
    for name,digest,data in modules:
        if name in sys.modules:raise RuntimeError("module collision")
        source=zlib.decompress(base64.b64decode(data,validate=True))
        if len(source)>=65536 or hashlib.sha256(source).hexdigest()!=digest:raise RuntimeError("module integrity")
        module=types.ModuleType(name);module.__file__="<p6-synthetic-"+name+">"
        sys.modules[name]=module
        exec(compile(source,module.__file__,"exec"),vars(module))
    sys.modules["step97_bootstrap"].attach(b)
except BaseException:
    print("BLOCKED SYNTHETIC DIAGNOSTIC ATTACHMENT",flush=True)
    raise SystemExit(1) from None
"""
def inspect_preview(job):
    c=container(job)
    need(payload(c)==NEW_GPU and c.get("image")==IMAGE and c.get("command")==["python","-u","-c"] and len(c.get("args",[]))==1,"exact prior GPU payload")
    original=c["args"][0]
    need(original.count(OLD)==1 and NEW not in original,"scope binding")
    outer=ast.parse(original.replace(OLD,NEW))
    children=[n for n in ast.walk(outer) if isinstance(n,ast.Constant) and isinstance(n.value,str) and "def restrict_local():" in n.value]
    need(len(children)==1,"original nested isolation bootstrap")
    child=children[0];oldchild=child.value
    tree=ast.parse(oldchild)
    hits=[n for n in ast.walk(tree) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and isinstance(n.value.func.value,ast.Name) and n.value.func.value.id=="b" and n.value.func.attr=="synthetic_a100"]
    need(len(hits)==1 and not hits[0].value.args and not hits[0].value.keywords,"unique original synthetic call")
    original_expr=copy.deepcopy(hits[0])
    loader=embedded();compile(loader,"p6-fixed-attachment","exec")
    replacement=ast.parse("exec(compile("+repr(loader)+",'<p6-fixed-attachment>','exec'),{'__name__':'__main__','b':b})").body[0]
    # Locate exact statement by identity; no modification to socket policy,
    # UID changes, preflight, child command or other parent statements.
    class Replace(ast.NodeTransformer):
        def visit_Expr(self,node):
            return ast.copy_location(copy.deepcopy(replacement),node) if node is hits[0] else self.generic_visit(node)
    newtree=Replace().visit(tree);ast.fix_missing_locations(newtree)
    newchild=ast.unparse(newtree)
    compile(newchild,"p6-gpu-child-preview","exec")
    check=ast.parse(newchild)
    class Reverse(ast.NodeTransformer):
        count=0
        def visit_Expr(self,node):
            if syntax_equal(node,replacement):self.count+=1;return copy.deepcopy(original_expr)
            return self.generic_visit(node)
    rev=Reverse();back=rev.visit(check)
    need(rev.count==1 and syntax_equal(back,ast.parse(oldchild)),"child reversibility")
    child.value=newchild
    source=ast.unparse(outer)
    compile(source,"p6-gpu-parent-preview","exec")
    parent=ast.parse(source)
    restored=[n for n in ast.walk(parent) if isinstance(n,ast.Constant) and n.value==newchild]
    need(len(restored)==1,"parent replacement identity")
    restored[0].value=oldchild
    need(syntax_equal(parent,ast.parse(original.replace(OLD,NEW))),"parent reversibility")
    need(len(source.encode())<65536,"conservative command argument bound")
    candidate=dict(c);candidate["args"]=[source]
    print("PASS exact v3 GPU bootstrap preview compiled; original isolation and parent/child AST reversible",flush=True)
    print("PLAN GPU preview command bytes "+str(len(source.encode()))+" sha256 "+payload(candidate),flush=True)
    print("HOLD no live attachment, mount update, API write, seed acceptance or GPU dispatch authorized by preview",flush=True)
    return source
