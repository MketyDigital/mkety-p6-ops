"""Compare exact CPU and GPU process launch environments, without execution."""
import ast,os
import step90_gpu as g
import step104_cpu_preview as p
import step109_mount_preview as r
need=g.require
EXPECTED="1ad5510d6695c958ebe61a22b02de0cb44242e88dde76eacb88c64758b69eaaa"
EXEC="mkety-ltx-marking-loader-8zf4x9n"
SAFE=set("PATH PYTHONPATH LD_LIBRARY_PATH HOME TMPDIR XDG_CACHE_HOME HF_HOME HF_HUB_CACHE HF_HUB_OFFLINE TRANSFORMERS_OFFLINE HF_DATASETS_OFFLINE CUDA_VISIBLE_DEVICES NVIDIA_VISIBLE_DEVICES NVIDIA_DRIVER_CAPABILITIES CUDA_HOME CUDA_PATH PYTORCH_CUDA_ALLOC_CONF PYTORCH_ALLOC_CONF TORCH_LOGS TORCH_HOME PYTHONDONTWRITEBYTECODE TOKENIZERS_PARALLELISM OMP_NUM_THREADS MKL_NUM_THREADS PYTHONNOUSERSITE PYTHONUNBUFFERED".split())
def label(node):
    if isinstance(node,ast.Name):return node.id
    if isinstance(node,ast.Attribute):return label(node.value)+"."+node.attr
    return ""
def inspect_env(source):
    tree=ast.parse(source)
    # Resolve only literal dictionaries and directly bound literal maps.
    # Dynamic dictionaries or assignments are reported as unresolved.
    binds={}
    for n in tree.body:
        if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):
            binds.setdefault(n.targets[0].id,[]).append(n.value)
    def strings(n):
        if isinstance(n,(ast.Tuple,ast.List,ast.Set)) and all(isinstance(x,ast.Constant) and isinstance(x.value,str) for x in n.elts):
            return {x.value for x in n.elts}
        if isinstance(n,ast.Name) and len(binds.get(n.id,[]))==1:
            z=binds[n.id][0]
            if isinstance(z,(ast.Tuple,ast.List,ast.Set)):return strings(z)
        return None
    def resolve(n,depth=0):
        if depth>8:return None
        if isinstance(n,ast.Name) and len(binds.get(n.id,[]))==1:return resolve(binds[n.id][0],depth+1)
        if isinstance(n,ast.BinOp) and isinstance(n.op,ast.BitOr):
            l=resolve(n.left,depth+1);r=resolve(n.right,depth+1)
            return None if l is None or r is None else l|r
        if isinstance(n,ast.Call) and label(n.func)=="dict" and len(n.args)<=1:
            out=resolve(n.args[0],depth+1) if n.args else {}
            if out is None:return None
            for kw in n.keywords:
                if kw.arg is None:
                    more=resolve(kw.value,depth+1)
                    if more is None:return None
                    out.update(more)
                else:out[kw.arg]=kw.value.value if isinstance(kw.value,ast.Constant) and isinstance(kw.value.value,str) else None
            return out
        if isinstance(n,ast.Dict):
            out={}
            for k,v in zip(n.keys,n.values):
                if k is None:
                    more=resolve(v,depth+1)
                    if more is None:return None
                    out.update(more)
                elif isinstance(k,ast.Constant) and isinstance(k.value,str):
                    out[k.value]=v.value if isinstance(v,ast.Constant) and isinstance(v.value,str) else None
                else:return None
            return out
        if isinstance(n,ast.DictComp) and len(n.generators)==1:
            gen=n.generators[0]
            # Recognize only positive fixed allowlist over os.environ.items().
            # Candidate keys may be absent at runtime. Never evaluate values.
            if not gen.is_async and isinstance(gen.target,ast.Tuple) and len(gen.target.elts)==2 and all(isinstance(x,ast.Name) for x in gen.target.elts):
                k,v=gen.target.elts
                it=gen.iter
                if isinstance(n.key,ast.Name) and n.key.id==k.id and isinstance(n.value,ast.Name) and n.value.id==v.id and isinstance(it,ast.Call) and label(it.func)=="os.environ.items" and not it.args and not it.keywords and len(gen.ifs)==1:
                    cond=gen.ifs[0]
                    if isinstance(cond,ast.Compare) and isinstance(cond.left,ast.Name) and cond.left.id==k.id and len(cond.ops)==1 and isinstance(cond.ops[0],ast.In):
                        keys=strings(cond.comparators[0])
                        if keys is not None:return {k:None for k in keys}
        return None
    launches=[]
    for n in ast.walk(tree):
        if not isinstance(n,ast.Call):continue
        call=label(n.func)
        if call in ("os.execve","os.execvpe"):
            env=resolve(n.args[2]) if len(n.args)>=3 else None
            if env is None and len(n.args)>=3:
                target=n.args[2]
                if isinstance(target,ast.Name) and len(binds.get(target.id,[]))==1:target=binds[target.id][0]
                # Recognize only exact os.environ.copy() (all inherited keys).
                inherited=isinstance(target,ast.Call) and label(target.func)=="os.environ.copy" and not target.args and not target.keywords
                print("ENV launch uses complete os.environ.copy "+str(inherited),flush=True)
                allowed={"dict","os.environ.copy","os.environ.get","os.getenv","os.environ.items","os.environ.keys"}
                calls=[label(x.func) for x in ast.walk(target) if isinstance(x,ast.Call)]
                print("ENV launch call shapes "+",".join(x if x in allowed else "other" for x in calls),flush=True)
                funcs=[x for x in tree.body if isinstance(x,ast.FunctionDef)]
                print("ENV local function call match "+str(any(label(x.func)==fn.name for x in ast.walk(target) if isinstance(x,ast.Call) for fn in funcs)),flush=True)
                types={type(x).__name__ for x in ast.walk(target)}
                print("ENV launch expression node types "+",".join(sorted(types)),flush=True)
            launches.append((call,n.lineno,env))
        elif call in ("subprocess.run","subprocess.Popen","subprocess.check_call","subprocess.check_output"):
            env=[k.value for k in n.keywords if k.arg=="env"]
            launches.append((call,n.lineno,resolve(env[0]) if len(env)==1 else None))
    mutations=0
    for n in ast.walk(tree):
        if isinstance(n,(ast.Assign,ast.AugAssign,ast.AnnAssign,ast.Delete)):
            targets=n.targets if isinstance(n,(ast.Assign,ast.Delete)) else [n.target]
            mutations+=sum((isinstance(t,ast.Subscript) and label(t.value)=="os.environ") or label(t)=="os.environ" for t in targets)
        if isinstance(n,ast.Call) and label(n.func) in ("os.environ.update","os.environ.clear","os.environ.pop","os.environ.setdefault","os.putenv","os.unsetenv"):mutations+=1
    return launches,mutations
def show(where,source):
    launches,mutations=inspect_env(source)
    print("ENV "+where+" explicit environment mutation sites "+str(mutations),flush=True)
    for call,line,env in launches:
        print("ENV "+where+" "+call+" line "+str(line)+" static environment projection "+("resolved" if env is not None else "not resolved or inherited"),flush=True)
        if env is not None:
            print("ENV "+where+" allowlisted keys "+(",".join(sorted(set(env)&SAFE)) or "none")+" other key count "+str(len(set(env)-SAFE)),flush=True)
    return [env for _,_,env in launches if env is not None]
def child(source):
    hits=[x.value for x in ast.walk(ast.parse(source)) if isinstance(x,ast.Constant) and isinstance(x.value,str) and "def restrict_local():" in x.value]
    need(len(hits)==1,"exact isolation child")
    return hits[0]
def main():
    a=g.cli(["account","show"]);need(a.get("id")==g.SUB==os.environ["SUB"] and a.get("tenantId")==os.environ["TENANT"],"subscription")
    gpu=g.arm_get(g.GPU);cpu=g.arm_get(g.CPU);loader=p.get(p.PROBE)
    need(g.payload(g.container(gpu))==p.GPU_SHA and g.payload(g.container(cpu))==p.CPU_SHA and g.payload(g.container(loader))==p.PROBE_SHA,"unchanged original job payloads")
    g.hist(g.CPU,9,9);g.hist(g.GPU,6,1)
    h=p.get(p.PROBE+"/executions",g.EXAPI);rows=h.get("value",[])
    need(not h.get("nextLink") and len(rows)==12 and all(g.prop(x).get("status") in ("Succeeded","Failed","Stopped","Canceled","Cancelled") for x in rows),"CPU history")
    t=r.build(gpu,loader);need(g.digest(t)==EXPECTED,"exact accepted CPU override")
    hits=[x for x in rows if x.get("name","").rsplit("/",1)[-1]==EXEC]
    need(len(hits)==1 and g.prop(hits[0]).get("status")=="Succeeded" and g.payload(g.container(hits[0]))==g.payload(t["containers"][0]),"exact successful CPU probe")
    gs=g.container(gpu)["args"][0];cs=t["containers"][0]["args"][0]
    gp=show("GPU parent",gs);cp=show("CPU parent",cs)
    gc=show("GPU child",child(gs));cc=show("CPU child",child(cs))
    if len(gp)==len(cp)==1:
        left,right=gp[0],cp[0]
        print("ENV compare static parent launch maps; allowlisted inherited keys may be absent; dynamic values unresolved",flush=True)
        for k in sorted((set(left)|set(right))&SAFE):
            state="CPU-only" if k not in left else "GPU-only" if k not in right else "dynamic" if left[k] is None or right[k] is None else "same" if left[k]==right[k] else "different"
            print("COMPARE "+k+" "+state,flush=True)
    else:print("HOLD parent static maps not uniquely resolved",flush=True)
    print("PASS exact successful CPU and failed GPU launch sources compared statically; no payload execution or environment values published",flush=True)
    print("HOLD CPU imports do not reproduce CUDA/model initialization, generation CLI execution or dynamic dependency selection",flush=True)
if __name__=="__main__":
    try:main()
    except (KeyError,TypeError,ValueError,SyntaxError):raise SystemExit("BLOCKED unexpected comparison shape") from None
