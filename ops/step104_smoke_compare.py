"""Compare CPU help smoke and synthetic generation paths in the exact image.
Static AST only; no execution or raw source publication.
"""
import ast,hashlib
import step93_image_source as b
from step95_integration import BENCHMARK_SHA,RUNNER_SHA
def need(ok,label):b.need(ok,label)
def inspect_smoke(benchmark,runner):
    need(hashlib.sha256(benchmark).hexdigest()==BENCHMARK_SHA and hashlib.sha256(runner).hexdigest()==RUNNER_SHA,"exact runtime source digests")
    bt=ast.parse(benchmark);rt=ast.parse(runner)
    bf={x.name:x for x in bt.body if isinstance(x,ast.FunctionDef)}
    need("synthetic_a100" in bf,"synthetic entrypoint")
    public={"cpu_smoke","synthetic_a100","run_command","load_verified_weights","load_weights","execute","require","subprocess.run","subprocess.Popen","sys.executable","print","json.dump","importlib.import_module","os.execve","os.environ","torch.cuda.is_available","torch.cuda.get_device_properties","torch.cuda.device_count"}
    cli={"--help","-m","ltx_pipelines.distilled","ltx_pipelines.a2vid_two_stage","ltx_pipelines.ic_lora","ltx_pipelines."}
    def walk(name):
        seen=set();q=[name];records=[]
        while q:
            fn=q.pop()
            if fn in seen:continue
            seen.add(fn);need(len(seen)<=32,"function graph bound")
            for n in ast.walk(bf[fn]):
                if isinstance(n,ast.Call):
                    cn=b.call_name(n.func)
                    if cn in bf:q.append(cn)
                    if cn in public:records.append((n.lineno,cn))
                if isinstance(n,ast.Constant) and isinstance(n.value,str) and n.value in cli:records.append((n.lineno,"CLI "+n.value))
                if isinstance(n,ast.ImportFrom) and n.module in ("runner","torch","ltx_pipelines","ltx_core"):records.append((n.lineno,"import "+n.module))
                if isinstance(n,ast.Import):
                    for a in n.names:
                        if a.name in ("torch","ltx_pipelines","ltx_core"):records.append((n.lineno,"import "+a.name))
        return seen,sorted(set(records))
    smoke=[n for n,f in bf.items() if n=="cpu_smoke"]
    if not smoke:
        smoke=[n for n,f in bf.items() if any(isinstance(x,ast.Constant) and x.value=="--help" for x in ast.walk(f))]
    need(1<=len(smoke)<=4,"smoke function selection")
    for label,names in (("CPU help",smoke),("GPU synthetic",["synthetic_a100"])):
        combined=set();records=set()
        for n in names:
            seen,events=walk(n);combined.update(seen);records.update(events)
        print("COVERAGE "+label+" local functions "+str(len(combined)),flush=True)
        for line,event in sorted(records):print("COVERAGE "+label+" line "+str(line)+" "+event,flush=True)
    for n in rt.body:
        if isinstance(n,ast.FunctionDef) and n.name=="execute":
            calls=[(x.lineno,b.call_name(x.func)) for x in ast.walk(n) if isinstance(x,ast.Call) and b.call_name(x.func) in {"run_command","command","validate_request","checked_source"}]
            print("COVERAGE runner execute "+",".join(str(l)+":"+name for l,name in sorted(calls)),flush=True)
    print("PASS exact CPU help and GPU generation static call paths compared; no imports executed",flush=True)
