"""Step95 static integration plan for the exact existing synthetic LTX image.

No Azure operations, model loads, image imports, execution of recovered
code, or modification of the production runner. The AST transformation is
only an offline candidate. It preserves all original checks and parameters.
"""
import ast
import copy
import hashlib

RUNNER_SHA="d2d042585f3983b6aeaa108a130874978316e520e4a57b6353211856ebbac15b"
BENCHMARK_SHA="1673ebf5bfc38e2b3664a9419a14ebed69c4da6c49df91051b3e4c30c2cfac64"
# Exact line intervals of the digest-pinned runner. The first assignment
# starts the original execution deadline before any new stage is emitted.
GROUPS=(
    (197,199,"request-validation"),
    (200,205,"cache-validation"),
    (206,206,"source-validation"),
    (207,216,"cuda-preflight"),
    (217,217,"inference"),
    (218,222,"native-validation"),
    (223,232,"encode"),
    (233,246,"output-validation"),
    (247,249,"result-persist"),
)
def require(ok,reason):
    if not ok:raise ValueError(reason)
def target(tree,name):
    matches=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name]
    require(len(matches)==1,"function binding")
    return matches[0]
def called(node,name):
    return isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id==name
def syntax_equal(a,b):
    return ast.dump(a,include_attributes=False)==ast.dump(b,include_attributes=False)
def instrument_runner(source):
    require(isinstance(source,bytes) and hashlib.sha256(source).hexdigest()==RUNNER_SHA,"runner source digest")
    original=ast.parse(source)
    tree=copy.deepcopy(original)
    execute=target(tree,"execute")
    old=target(original,"execute")
    require(execute.lineno==195 and execute.end_lineno==249,"runner line layout")
    require(not any(isinstance(n,ast.Name) and n.id=="_p6_diag" for n in ast.walk(tree)),"diagnostic name collision")
    require(len(execute.body)>=12 and execute.body[0].lineno==196,"original deadline assignment")
    calls=[n for n in ast.walk(execute) if called(n,"run_command")]
    require(len(calls)==2 and sorted(x.lineno for x in calls)==[217,227],"exact subprocess call sites")
    # Transform only these two calls, preserving the original arguments,
    # including the remaining deadline, command, output paths and flags.
    for n in calls:
        require(len(n.args)==2 and not n.keywords,"subprocess argument shape")
        n.func=ast.Attribute(value=ast.Name(id="_p6_diag",ctx=ast.Load()),attr="run",ctx=ast.Load())
    body=execute.body[1:]
    transformed=[execute.body[0]]
    covered=[]
    for first,last,stage in GROUPS:
        stmts=[n for n in body if first<=n.lineno<=last]
        require(stmts and all(n.end_lineno<=last for n in stmts),"stage boundaries")
        covered.extend(stmts)
        # Leave the original conditional encode decision outside the
        # stage, so skipped encoding never becomes a false completed stage.
        if stage=="encode":
            require(len(stmts)==1 and isinstance(stmts[0],ast.If) and not stmts[0].orelse,"encode branch shape")
            branch=stmts[0]
            inside=ast.With(items=[ast.withitem(context_expr=ast.Call(func=ast.Attribute(value=ast.Name(id="_p6_diag",ctx=ast.Load()),attr="stage",ctx=ast.Load()),args=[ast.Constant(stage)],keywords=[]))],body=branch.body)
            branch.body=[ast.copy_location(inside,branch.body[0])]
            transformed.append(branch)
        else:
            ctx=ast.With(items=[ast.withitem(context_expr=ast.Call(func=ast.Attribute(value=ast.Name(id="_p6_diag",ctx=ast.Load()),attr="stage",ctx=ast.Load()),args=[ast.Constant(stage)],keywords=[]))],body=stmts)
            transformed.append(ast.copy_location(ctx,stmts[0]))
    require([id(n) for n in covered]==[id(n) for n in body],"no original statement may be dropped or moved")
    execute.body=transformed
    ast.fix_missing_locations(tree)
    # Reconstruct the original tree from the candidate. Equality of the
    # full normalized AST proves no original validation, command, timing,
    # output checks, functions or constants were removed or changed.
    recovered=copy.deepcopy(tree)
    fn=target(recovered,"execute")
    flat=[fn.body[0]]
    for stmt in fn.body[1:]:
        if isinstance(stmt,ast.With):flat.extend(stmt.body)
        else:
            require(isinstance(stmt,ast.If) and len(stmt.body)==1 and isinstance(stmt.body[0],ast.With),"reverse encode branch")
            stmt.body=stmt.body[0].body
            flat.append(stmt)
    fn.body=flat
    count=0
    for n in ast.walk(fn):
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Name) and n.func.value.id=="_p6_diag" and n.func.attr=="run":
            n.func=ast.Name(id="run_command",ctx=ast.Load());count+=1
    require(count==2 and syntax_equal(original,recovered),"reversibility failed")
    code=compile(tree,"p6-synthetic-runner-candidate","exec")
    return tree,code
def inspect_integration(found):
    benchmark=found["opt/mkety-ltx/benchmark_runtime.py"]
    runner=found["opt/mkety-ltx/runner.py"]
    require(hashlib.sha256(benchmark).hexdigest()==BENCHMARK_SHA,"benchmark source digest")
    tree,code=instrument_runner(runner)
    b=ast.parse(benchmark);f=target(b,"synthetic_a100")
    dump=[n for n in ast.walk(f) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Name) and n.func.value.id=="json" and n.func.attr=="dump"]
    calls=[n for n in ast.walk(f) if called(n,"execute")]
    require(len(dump)==1 and len(calls)==1 and dump[0].lineno<calls[0].lineno,"request-before-runner sequence")
    # The actual attachment is not authorized by this static check. A future
    # bootstrap must bind the fixed fresh attempt and approval; preserve the
    # exact existing isolation policy; and create journal only after verifying
    # the request bytes. This candidate does not implement that bootstrap.
    print("PASS pinned runner AST candidate compiled; original whole AST reconstructed exactly",flush=True)
    print("PASS nine stage regions; original conditional encoding and original deadline preserved",flush=True)
    print("PASS exactly two original subprocess calls redirected with unchanged arguments",flush=True)
    print("HOLD synthetic-only attachment, approval/namespace binding, journal integration and actual seccomp behavior not yet verified",flush=True)
