"""Static environment audit against exact pinned command and source.
No source execution, env values from live process or raw source publication.
"""
import ast,hashlib
from step90_gpu import container,payload,IMAGE
from step104_cpu_preview import GPU_SHA
from step95_integration import BENCHMARK_SHA,RUNNER_SHA
from step112_env_compare import label,SAFE
def need(ok,label):
    if not ok:raise SystemExit("BLOCKED "+label)
def inspect_gpu_environment(job,found):
    c=container(job);need(payload(c)==GPU_SHA and c["image"]==IMAGE,"exact GPU payload")
    b=found["opt/mkety-ltx/benchmark_runtime.py"];r=found["opt/mkety-ltx/runner.py"]
    need(hashlib.sha256(b).hexdigest()==BENCHMARK_SHA and hashlib.sha256(r).hexdigest()==RUNNER_SHA,"source digests")
    parent=ast.parse(c["args"][0]);launch=[n for n in ast.walk(parent) if isinstance(n,ast.Call) and label(n.func)=="os.execve"]
    need(len(launch)==1 and len(launch[0].args)==3,"unique launch")
    call=launch[0].args[2]
    if isinstance(call,ast.Name):
        binds=[n.value for n in parent.body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id==call.id]
        need(len(binds)==1,"launch map binding");call=binds[0]
    need(isinstance(call,ast.Call) and not call.args and not call.keywords and isinstance(call.func,ast.Attribute) and isinstance(call.func.value,ast.Name),"fixed launch helper call")
    alias=call.func.value.id;fn_name=call.func.attr
    imports=[n for n in parent.body if isinstance(n,ast.Import) for x in n.names if (x.asname or x.name)==alias and x.name in ("benchmark_runtime","runner")]
    need(len(imports)==1,"launch helper import")
    module=next(x.name for x in imports[0].names if (x.asname or x.name)==alias)
    tree=ast.parse(b if module=="benchmark_runtime" else r)
    funcs=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==fn_name]
    need(len(funcs)==1,"launch helper source")
    fn=funcs[0]
    print("ENV helper bound to exact "+module+" function lines "+str(fn.lineno)+"-"+str(fn.end_lineno),flush=True)
    # Count literal key mentions only, not evidence of runtime presence.
    keys={n.value for n in ast.walk(fn) if isinstance(n,ast.Constant) and isinstance(n.value,str) and n.value in SAFE}
    print("ENV helper allowlisted key mentions "+(",".join(sorted(keys)) or "none"),flush=True)
    # Resolve simple return of dictionary or a named local dictionary.
    returns=[n.value for n in ast.walk(fn) if isinstance(n,ast.Return)]
    if len(returns)==1:
        node=returns[0]
        if isinstance(node,ast.Name):
            binds=[n.value for n in fn.body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id==node.id]
            if len(binds)==1:node=binds[0]
        if isinstance(node,ast.Dict) and all(isinstance(k,ast.Constant) and isinstance(k.value,str) for k in node.keys):
            mapping={k.value:v for k,v in zip(node.keys,node.values)}
            print("ENV helper fixed map keys "+",".join(sorted(set(mapping)&SAFE))+" other count "+str(len(set(mapping)-SAFE)),flush=True)
            # Output only expected equality comparisons, not values.
            expected={"PYTHONPATH":"/opt/ltx-core:/opt/ltx-pipelines","HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","PYTHONDONTWRITEBYTECODE":"1","TOKENIZERS_PARALLELISM":"false"}
            for k,v in expected.items():
                n=mapping.get(k)
                state="absent" if n is None else "matches CPU" if isinstance(n,ast.Constant) and n.value==v else "different literal" if isinstance(n,ast.Constant) else "dynamic"
                print("COMPARE "+k+" "+state,flush=True)
        else:print("HOLD helper return map not statically resolved",flush=True)
    # Follow literal globals referenced by the helper. Only allowlisted key
    # names, counts, equality checks and structural metadata leave the runner.
    globals={}
    for n in tree.body:
        if isinstance(n,ast.Assign):
            for t in n.targets:
                if isinstance(t,ast.Name):
                    globals.setdefault(t.id,[]).append(n.value)
    referenced={n.id for n in ast.walk(fn) if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load)}
    allowed_calls={"dict","os.environ.get","os.environ.items","os.environ.copy","os.getenv","str","set","tuple","list","sorted"}
    print("ENV helper statement types "+",".join(type(n).__name__ for n in fn.body),flush=True)
    for n in ast.walk(fn):
        if isinstance(n,ast.Call):
            l=label(n.func)
            print("ENV helper call "+(l if l in allowed_calls else "other")+" arguments "+str(len(n.args))+" keywords "+str(len(n.keywords)),flush=True)
    seen=set();todo=sorted(referenced&set(globals))
    while todo:
        name=todo.pop()
        if name in seen:continue
        seen.add(name);need(len(seen)<=32,"global dependency bound")
        nodes=globals[name]
        if len(nodes)!=1:continue
        node=nodes[0]
        keys={n.value for n in ast.walk(node) if isinstance(n,ast.Constant) and isinstance(n.value,str) and n.value in SAFE}
        print("ENV helper referenced global AST "+type(node).__name__+" allowlisted key mentions "+(",".join(sorted(keys)) or "none"),flush=True)
        try:value=ast.literal_eval(node)
        except (ValueError,TypeError):value=None
        if isinstance(value,(tuple,list,set)) and all(isinstance(x,str) for x in value):
            print("ENV helper literal sequence keys "+(",".join(sorted(set(value)&SAFE)) or "none")+" other count "+str(len(set(value)-SAFE)),flush=True)
        if isinstance(value,dict) and all(isinstance(x,str) for x in value):
            print("ENV helper literal dict keys "+(",".join(sorted(set(value)&SAFE)) or "none")+" other count "+str(len(set(value)-SAFE)),flush=True)
        todo.extend(sorted({n.id for n in ast.walk(node) if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load)}&set(globals)-seen))
    # Recognize the observed three-statement filtered copy/update/return.
    # Resolve only fixed literal globals; do not evaluate process values.
    if len(fn.body)==3 and isinstance(fn.body[0],ast.Assign) and isinstance(fn.body[1],ast.Expr) and isinstance(fn.body[2],ast.Return):
        assign,expr,ret=fn.body
        if len(assign.targets)==1 and isinstance(assign.targets[0],ast.Name) and isinstance(assign.value,ast.DictComp):
            var=assign.targets[0].id;comp=assign.value
            upd=expr.value
            if isinstance(upd,ast.Call) and label(upd.func)==var+".update" and len(upd.args)==1 and not upd.keywords and isinstance(upd.args[0],ast.Name) and isinstance(ret.value,ast.Name) and ret.value.id==var and len(comp.generators)==1:
                gen=comp.generators[0]
                if isinstance(gen.target,ast.Tuple) and len(gen.target.elts)==2 and all(isinstance(x,ast.Name) for x in gen.target.elts) and not gen.is_async:
                    k,v=gen.target.elts
                    if isinstance(comp.key,ast.Name) and comp.key.id==k.id and isinstance(comp.value,ast.Name) and comp.value.id==v.id and isinstance(gen.iter,ast.Call) and label(gen.iter.func)=="os.environ.items" and not gen.iter.args and not gen.iter.keywords and len(gen.ifs)==1:
                        cond=gen.ifs[0]
                        if isinstance(cond,ast.Compare) and isinstance(cond.left,ast.Name) and cond.left.id==k.id and len(cond.ops)==1 and isinstance(cond.ops[0],ast.In) and isinstance(cond.comparators[0],ast.Name):
                            allowed=globals.get(cond.comparators[0].id,[])
                            fixed=globals.get(upd.args[0].id,[])
                            if len(allowed)==len(fixed)==1:
                                av=ast.literal_eval(allowed[0]);fv=ast.literal_eval(fixed[0])
                                need(isinstance(av,(set,tuple,list)) and all(isinstance(x,str) for x in av) and isinstance(fv,dict) and all(isinstance(x,str) and isinstance(y,str) for x,y in fv.items()),"literal env maps")
                                print("PASS GPU helper is fixed allowlisted inherited environment plus fixed overrides",flush=True)
                                expected={"PATH":"/usr/local/bin:/usr/bin:/bin","PYTHONPATH":"/opt/ltx-core:/opt/ltx-pipelines","HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","PYTHONDONTWRITEBYTECODE":"1","TOKENIZERS_PARALLELISM":"false","CUDA_VISIBLE_DEVICES":"","HOME":"/tmp","OMP_NUM_THREADS":"2","MKL_NUM_THREADS":"2"}
                                # Use actual CPU literals from exact successful preview
                                # rather than assert the above unverified constants.
                                from step109_mount_preview import build
                                from step104_cpu_preview import get,PROBE
                                import step90_gpu as g
                                cp=ast.parse(build(job,get(PROBE))["containers"][0]["args"][0])
                                calls=[n for n in ast.walk(cp) if isinstance(n,ast.Call) and label(n.func)=="os.execve"]
                                need(len(calls)==1 and isinstance(calls[0].args[2],ast.Dict),"CPU fixed environment")
                                expected=ast.literal_eval(calls[0].args[2])
                                for key in sorted(set(expected)&SAFE):
                                    state="same-fixed" if key in fv and fv[key]==expected[key] else "different-fixed" if key in fv else "inherited-if-present" if key in av else "absent-from-GPU-map"
                                    print("COMPARE "+key+" "+state,flush=True)
    print("HOLD static global key inventory is not actual process environment or proof of import causality",flush=True)
    print("PASS exact GPU environment helper source located; no runtime environment or import execution observed",flush=True)
