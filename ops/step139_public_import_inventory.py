"""Static import inventory of pinned public LTX source; no imports executed."""
import ast,sys,subprocess
from pathlib import Path
from step115_import_failure_detail import ROOTS
REV="c3a7efb18256cba2d76cc32f5b47811d7c9ad642"
def need(ok,msg):
    if not ok:raise SystemExit("BLOCKED "+msg)
root=Path("upstream-ltx")
p=subprocess.run(["git","-C",str(root),"rev-parse","HEAD"],capture_output=True,text=True,timeout=10)
need(p.returncode==0 and p.stdout.strip()==REV,"pinned public source revision")
class Inventory(ast.NodeVisitor):
    def __init__(self):self.depth=0;self.rows=[]
    def visit_FunctionDef(self,n):
        self.depth+=1;self.generic_visit(n);self.depth-=1
    visit_AsyncFunctionDef=visit_FunctionDef
    def visit_Import(self,n):
        for alias in n.names:self.rows.append((alias.name.split(".")[0],self.depth>0))
    def visit_ImportFrom(self,n):
        if not n.level and n.module:self.rows.append((n.module.split(".")[0],self.depth>0))
counts={};late={}
files=[]
for part in ("ltx-core","ltx-pipelines"):
    files.extend(sorted((root/"packages"/part/"src").rglob("*.py")))
need(0<len(files)<=1500,"source inventory bound")
for path in files:
    need(path.is_file() and not path.is_symlink() and path.stat().st_size<=1000000,"source file bound")
    tree=ast.parse(path.read_bytes());v=Inventory();v.visit(tree)
    for name,inside in v.rows:
        if name in sys.stdlib_module_names or name in ROOTS:continue
        need(name.isidentifier() and len(name)<=80,"public source import identifier")
        counts[name]=counts.get(name,0)+1
        if inside:late[name]=late.get(name,0)+1
need(len(counts)<=150,"root count bound")
print("PASS pinned public source files parsed "+str(len(files)),flush=True)
for name in sorted(counts):
    print("CANDIDATE "+name+" static-sites="+str(counts[name])+" function-local-sites="+str(late.get(name,0)),flush=True)
print("HOLD public source roots outside existing classifier; includes optional and platform-specific imports, no claim installed or missing",flush=True)
