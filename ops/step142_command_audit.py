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
def inspect_contract(found):
    b=found["opt/mkety-ltx/benchmark_runtime.py"];r=found["opt/mkety-ltx/runner.py"]
    need(hashlib.sha256(b).hexdigest()=="1673ebf5bfc38e2b3664a9419a14ebed69c4da6c49df91051b3e4c30c2cfac64" and hashlib.sha256(r).hexdigest()=="d2d042585f3983b6aeaa108a130874978316e520e4a57b6353211856ebbac15b","recovered source hashes drift")
    bt,rt=ast.parse(b),ast.parse(r)
    bf={x.name:x for x in bt.body if isinstance(x,ast.FunctionDef)}
    rf={x.name:x for x in rt.body if isinstance(x,ast.FunctionDef)}
    synth=bf["synthetic_a100"];execute=rf["execute"]
    import inspect
    def signature(fn):
        a=fn.args;pos=a.posonlyargs+a.args
        defaults=[inspect.Parameter.empty]*(len(pos)-len(a.defaults))+[None]*len(a.defaults)
        ps=[inspect.Parameter(x.arg,inspect.Parameter.POSITIONAL_ONLY if i<len(a.posonlyargs) else inspect.Parameter.POSITIONAL_OR_KEYWORD,default=defaults[i]) for i,x in enumerate(pos)]
        if a.vararg:ps.append(inspect.Parameter(a.vararg.arg,inspect.Parameter.VAR_POSITIONAL))
        ps.extend(inspect.Parameter(x.arg,inspect.Parameter.KEYWORD_ONLY,default=inspect.Parameter.empty if d is None else None) for x,d in zip(a.kwonlyargs,a.kw_defaults))
        if a.kwarg:ps.append(inspect.Parameter(a.kwarg.arg,inspect.Parameter.VAR_KEYWORD))
        return inspect.Signature(ps)
    sig=signature(execute);params=list(sig.parameters)
    calls=[x for x in ast.walk(synth) if isinstance(x,ast.Call) and call_name(x.func).rsplit(".",1)[-1]=="execute"]
    need(len(calls)==1,"unique runner execute call")
    call=calls[0];kwargs=[x.arg for x in call.keywords]
    need(None not in kwargs and not any(isinstance(x,ast.Starred) for x in call.args),"opaque execute signature")
    # Print only fixed structural identifiers (not arguments, literals or code).
    known={"work","models","cache_loader","weights_loader","weight_loader","loader","load_weights","model_loader","verified_loader","cache_root"}
    def ident(name):return name if name in known else "other"
    print("CONTRACT runner params "+",".join(ident(x)+":"+sig.parameters[x].kind.name for x in params),flush=True)
    print("CONTRACT execute positional count "+str(len(call.args))+" keyword names "+",".join(ident(x) for x in kwargs),flush=True)
    # Verify import resolution, not just a coincidentally named function.
    # Imports can be local to synthetic_a100, after approval validation.
    # Consider only module-level and this entrypoint's pre-call imports.
    imports=[x for x in bt.body if isinstance(x,(ast.Import,ast.ImportFrom))]+[x for x in ast.walk(synth) if isinstance(x,(ast.Import,ast.ImportFrom)) and x.lineno<call.lineno]
    direct=any(isinstance(x,ast.ImportFrom) and x.module=="runner" and any(y.name=="execute" and (y.asname or y.name)==call_name(call.func) for y in x.names) for x in imports)
    qualified=any(isinstance(x,ast.Import) and any(y.name=="runner" and (y.asname or y.name)+".execute"==call_name(call.func) for y in x.names) for x in imports)
    print("CONTRACT direct or qualified runner import "+str(direct or qualified),flush=True)
    try:bound=sig.bind(*call.args,**{x.arg:x.value for x in call.keywords}).arguments
    except TypeError:raise SystemExit("BLOCKED actual synthetic execute signature mismatch") from None
    print("PASS synthetic call shape matches recovered runner signature; import binding "+("verified" if direct or qualified else "unresolved"),flush=True)
    dumps=[x for x in ast.walk(synth) if isinstance(x,ast.Call) and call_name(x.func)=="json.dump"]
    need(len(dumps)==1 and dumps[0].lineno<call.lineno,"request persistence sequence")
    print("PASS request write precedes runner invocation; no inference implied by request file",flush=True)
    callback=params[-1] if len(params)==3 else None
    target=bound.get(callback)
    callback_name=call_name(target) if target is not None else ""
    print("CONTRACT synthetic cache callback supplied "+str(bool(callback and target is not None)),flush=True)
    if callback_name in bf:
        f=bf[callback_name]
        callback_calls=[x for x in ast.walk(execute) if isinstance(x,ast.Call) and call_name(x.func)==callback]
        need(len(callback_calls)==1,"unique cache callback invocation")
        cc=callback_calls[0]
        need(all(x.arg is not None for x in cc.keywords) and not any(isinstance(x,ast.Starred) for x in cc.args),"opaque cache callback shape")
        try:signature(f).bind(*cc.args,**{x.arg:x.value for x in cc.keywords})
        except TypeError:raise SystemExit("BLOCKED actual cache callback signature mismatch") from None
        print("PASS supplied cache callback resolves to in-image function with compatible arity",flush=True)
        hashes=sum(isinstance(x,ast.Call) and call_name(x.func).rsplit(".",1)[-1] in ("digest","file_digest","sha256") for x in ast.walk(f))
        print("CACHE callback source lines "+str(f.lineno)+"-"+str(f.end_lineno)+" hash-like calls "+str(hashes)+"; not a throughput measurement",flush=True)
    else:
        print("CACHE callback indirect or unresolved; no claim of verified fast path",flush=True)
    # Reconstruct the fixed request without evaluating or importing any image source.
    approval={"schema":"mkety-ltx-synthetic-benchmark-v1","inventorySha256":"cbca52508b05b95fe99fefa0af51e891c45319b7952acdcd12491490ab7a971a","attemptKey":"capability:95c561da45731ffc6dbd56916dbcc31f2de9728be4b2ab809d7af612dde77a8a","allowSyntheticA100":True}
    def literal_globals(tree):
        result={}
        for node in tree.body:
            if isinstance(node,ast.Assign):
                try:v=ast.literal_eval(node.value)
                except (ValueError,TypeError):continue
                for name in node.targets:
                    if isinstance(name,ast.Name) and isinstance(v,(str,int,float,bool,dict,list,tuple,set,type(None))):result[name.id]=v
        return result
    bg=literal_globals(bt);rg=literal_globals(rt)
    for node in ast.walk(bt):
        if isinstance(node,ast.ImportFrom) and node.module=="runner":
            for alias in node.names:
                if alias.name in ("CODE_REVISION",) and alias.name in rg:bg[alias.asname or alias.name]=rg[alias.name]
    class Unresolved(Exception):pass
    # A tiny AST evaluator, not eval/exec/import of the image. All filesystem
    # and function behavior below is simulated for the known synthetic fixture.
    # Refuse control flow, arbitrary attribute access and external calls.
    from pathlib import PurePosixPath
    virtual_approval=PurePosixPath("/approval/benchmark.json")
    approval_text=json.dumps(approval,separators=(",",":"))
    virtual_paths={"approval":PurePosixPath("/approval"),"work":PurePosixPath("/work"),"models":PurePosixPath("/models")}
    def val(node,values,depth=0):
        if depth>24:raise Unresolved()
        def v(x):return val(x,values,depth+1)
        if isinstance(node,ast.Constant) and isinstance(node.value,(str,int,float,bool,type(None))):return node.value
        if isinstance(node,ast.Name) and node.id in values:return values[node.id]
        if isinstance(node,ast.Name) and node.id in virtual_paths:return virtual_paths[node.id]
        if isinstance(node,ast.Attribute) and isinstance(node.value,ast.Name) and node.attr in rg and node.value.id in ("runner","r"):return rg[node.attr]
        if isinstance(node,ast.Dict):
            result={}
            for k,x in zip(node.keys,node.values):
                if k is None:
                    a=v(x)
                    if not isinstance(a,dict):raise Unresolved()
                    result.update(a)
                else:result[v(k)]=v(x)
            if len(result)>32:raise Unresolved()
            return result
        if isinstance(node,(ast.Tuple,ast.List)):
            if len(node.elts)>64:raise Unresolved()
            return tuple(v(x) for x in node.elts) if isinstance(node,ast.Tuple) else [v(x) for x in node.elts]
        if isinstance(node,ast.Subscript):
            a=v(node.value);k=v(node.slice)
            if isinstance(a,(dict,list,tuple,str)) and isinstance(k,(str,int)):return a[k]
        if isinstance(node,ast.BinOp):
            a,b=v(node.left),v(node.right)
            if isinstance(node.op,ast.Add) and isinstance(a,str) and isinstance(b,str) and len(a)+len(b)<=16000:return a+b
            if isinstance(node.op,ast.Div) and isinstance(a,PurePosixPath) and isinstance(b,str):return a/b
        if isinstance(node,ast.Call):
            if any(x.arg is None for x in node.keywords) or any(isinstance(x,ast.Starred) for x in node.args):raise Unresolved()
            n=call_name(node.func);args=[v(x) for x in node.args];kw={x.arg:v(x.value) for x in node.keywords}
            if n=="Path" and len(args)==1 and not kw and isinstance(args[0],str) and args[0] in ("/approval","/approval/benchmark.json","/work","/models"):return PurePosixPath(args[0])
            if n=="json.loads" and args==[approval_text] and not kw:return approval.copy()
            if n in ("json_file","read_json","load_json") and args and args[0]==virtual_approval:return approval.copy()
            if isinstance(node.func,ast.Attribute):
                a=v(node.func.value)
                if a==virtual_approval and node.func.attr=="read_text" and not args and set(kw)<={"encoding"}:return approval_text
                if isinstance(a,dict) and node.func.attr=="get" and 1<=len(args)<=2 and not kw:return a.get(*args)
            if n=="dict" and len(args)<=1 and (not args or isinstance(args[0],dict)):return dict(*args,**kw)
            if n=="str" and len(args)==1 and not kw and isinstance(args[0],(str,int)):return str(args[0])
            if n in bf:
                fn=bf[n]
                # Interpret only straight-line pure helpers with local assignments
                # and a return. Never run checks, imports, writes or other statements.
                if not fn.body or len(fn.body)>20:raise Unresolved()
                try:bound=signature(fn).bind(*args,**kw)
                except TypeError:raise Unresolved()
                local=dict(bg)|dict(bound.arguments)
                for stmt in fn.body:
                    if isinstance(stmt,ast.Expr) and isinstance(stmt.value,ast.Constant) and isinstance(stmt.value.value,str):continue
                    if isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name):local[stmt.targets[0].id]=val(stmt.value,local,depth+1);continue
                    if isinstance(stmt,ast.Expr) and isinstance(stmt.value,ast.Call) and call_name(stmt.value.func)=="require" and fn.lineno==91 and fn.end_lineno==96:continue
                    if isinstance(stmt,ast.Return):return val(stmt.value,local,depth+1)
                    raise Unresolved()
        raise Unresolved()
    # Resolve literal globals, including explicit Path constants, without import.
    for node in bt.body:
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            try:bg[node.targets[0].id]=val(node.value,bg)
            except (Unresolved,KeyError,TypeError,IndexError):pass
    vals=dict(bg)
    assignments=sorted((x for x in ast.walk(synth) if isinstance(x,(ast.Assign,ast.AnnAssign)) and x.lineno<dumps[0].lineno),key=lambda x:x.lineno)
    for x in assignments:
        names=x.targets if isinstance(x,ast.Assign) else [x.target]
        if x.value is None:continue
        try:
            # Only the known fixed approval file is simulated.
            if isinstance(x.value,ast.Call) and any(isinstance(k,ast.Constant) and k.value in ("benchmark.json","/approval/benchmark.json") for k in ast.walk(x.value)):value=approval.copy()
            else:value=val(x.value,vals)
        except (Unresolved,KeyError,TypeError,IndexError):continue
        for n in names:
            if isinstance(n,ast.Name):vals[n.id]=value
    # Resolve helper dependencies and direct vs transitive hashing.
    if callback_name in bf:
        visited=set();edges=0;hashes=0;io_calls=0;unknown=0
        queue=[callback_name]
        while queue:
            n=queue.pop()
            if n in visited:continue
            visited.add(n);need(len(visited)<=32,"cache dependency bound")
            f=bf[n]
            for x in ast.walk(f):
                if not isinstance(x,ast.Call):continue
                cn=call_name(x.func);last=cn.rsplit(".",1)[-1]
                if cn in bf:queue.append(cn);edges+=1
                if last in ("digest","sha256","file_digest"):hashes+=1
                if last in ("open","read_bytes","read_text","stat","lstat","is_file","is_symlink","resolve"):io_calls+=1
                if not cn:unknown+=1
        print("CACHE reachable local functions "+str(len(visited))+" helper calls "+str(edges)+" hash-like calls "+str(hashes)+" filesystem metadata/read calls "+str(io_calls)+" unresolved callable expressions "+str(unknown),flush=True)
        print("CACHE static counts do not prove file contents immutable or actual load latency",flush=True)
    try:
        try:request=val(dumps[0].args[0],vals)
        except (Unresolved,KeyError,TypeError,IndexError):
            # Project the fixed request through the exact known approval reader.
            # The approval object is the independently specified Step89 fixture;
            # no mount guard is evaluated, bypassed in deployed code or credited.
            need(len(assignments)==1 and assignments[0].lineno==140 and isinstance(assignments[0].value,ast.Call) and not assignments[0].value.args and not assignments[0].value.keywords,"fixture projection call shape")
            helper=bf.get(call_name(assignments[0].value.func))
            need(helper is not None and helper.lineno==99 and helper.end_lineno==106,"fixture approval helper identity")
            reader=[x for x in helper.body if isinstance(x,ast.Assign) and x.lineno==103 and isinstance(x.value,ast.Call) and call_name(x.value.func)=="json.loads"]
            ret=[x for x in helper.body if isinstance(x,ast.Return) and x.lineno==106]
            need(len(reader)==len(ret)==1 and len(reader[0].targets)==1 and isinstance(reader[0].targets[0],ast.Name) and isinstance(ret[0].value,ast.Call),"fixture projection AST")
            builder=bf.get(call_name(ret[0].value.func))
            need(builder is not None and builder.lineno==91 and builder.end_lineno==96,"fixture builder identity")
            local=dict(bg);local[reader[0].targets[0].id]=approval.copy()
            # The only unresolved builder field in the preceding audit was
            # its named manifest digest. Supply the independently verified
            # approval digest as a projection hypothesis, then require the
            # entire historical serialized request to match its observed hash.
            # This does not establish how the live module computed that name.
            returns=[x.value for x in builder.body if isinstance(x,ast.Return) and isinstance(x.value,ast.Dict)]
            need(len(returns)==1,"fixed fixture return")
            manifest=[v for k,v in zip(returns[0].keys,returns[0].values) if isinstance(k,ast.Constant) and k.value=="weightsManifestSha256"]
            need(len(manifest)==1 and isinstance(manifest[0],ast.Name),"fixture manifest expression")
            manifest_name=manifest[0].id
            if manifest_name not in bg:
                bg[manifest_name]=approval["inventorySha256"]
                local[manifest_name]=approval["inventorySha256"]
                print("CONTRACT projection uses independent approved manifest digest; runtime derivation not evaluated",flush=True)
            try:request=val(ret[0].value,local)
            except (Unresolved,KeyError,TypeError,IndexError):
                # Diagnose exact field-expression shapes, never their private
                # literal values. The builder is known and hash-pinned.
                call=ret[0].value
                print("FIXTURE projection argument AST "+",".join(type(x).__name__ for x in call.args),flush=True)
                try:
                    args=[val(x,local) for x in call.args]
                    print("FIXTURE projection argument types "+",".join(type(x).__name__ for x in args),flush=True)
                    binding=signature(builder).bind(*args)
                    vv=dict(bg)|dict(binding.arguments)
                    fields=[n.value for n in builder.body if isinstance(n,ast.Return) and isinstance(n.value,ast.Dict)]
                    need(len(fields)==1,"fixture return dict")
                    allowed={"model","codeRevision","weightsManifestSha256","attemptKey","mode","prompt","durationMs","aspectRatio","maxExecutionSeconds","source","resolution"}
                    for k,x in zip(fields[0].keys,fields[0].values):
                        key=k.value if isinstance(k,ast.Constant) and isinstance(k.value,str) and k.value in allowed else "other"
                        try:val(x,vv);ok=True
                        except (Unresolved,KeyError,TypeError,IndexError):ok=False
                        print("FIXTURE field "+key+" AST "+type(x).__name__+" resolved "+str(ok),flush=True)
                except (Unresolved,KeyError,TypeError,IndexError):pass
                raise Unresolved()
            print("CONTRACT projected request using fixed approval data; no live guard evaluated",flush=True)
    except (Unresolved,KeyError,TypeError,IndexError):
        expr=dumps[0].args[0]
        print("CONTRACT request expression AST "+type(expr).__name__,flush=True)
        # Structural diagnostics only; no literal text, identifiers, or source.
        for x in assignments:
            print("CONTRACT pre-request assignment line "+str(x.lineno)+" expression "+type(x.value).__name__+" resolved "+str(all(isinstance(n,ast.Name) and n.id in vals for n in (x.targets if isinstance(x,ast.Assign) else [x.target]))),flush=True)
        # Enumerate only structural characteristics of the exact local
        # call graph, not function names, source, literals or arbitrary data.
        queue=[]
        for x in assignments:
            if isinstance(x.value,ast.Call):
                cn=call_name(x.value.func)
                if cn in bf:queue.append(cn)
                print("FIXTURE assignment line "+str(x.lineno)+" local function "+str(cn in bf)+" positional "+str(len(x.value.args))+" keyword "+str(len(x.value.keywords)),flush=True)
        seen=set()
        while queue:
            n=queue.pop()
            if n in seen:continue
            seen.add(n);need(len(seen)<=16,"fixture dependency bound")
            f=bf[n]
            print("FIXTURE helper lines "+str(f.lineno)+"-"+str(f.end_lineno)+" statement types "+",".join(type(x).__name__ for x in f.body),flush=True)
            for x in ast.walk(f):
                if isinstance(x,ast.Call):
                    cn=call_name(x.func)
                    if cn in bf and cn not in seen:queue.append(cn)
                    known={"require","json.loads","json.load","json_file","Path","str","int","dict","len","set","read_text","open","isinstance","hashlib.sha256"}
                    last=cn.rsplit(".",1)[-1]
                    safe=cn if cn in known else last if last in {"read_text","open","get","hexdigest","encode","is_file","is_symlink","stat"} else "local-helper" if cn in bf else "other"
                    print("FIXTURE helper call line "+str(x.lineno)+" "+safe+" args "+str(len(x.args))+" kwargs "+str(len(x.keywords)),flush=True)
                if isinstance(x,ast.Return):print("FIXTURE return line "+str(x.lineno)+" AST "+type(x.value).__name__,flush=True)
        print("CONTRACT fixed request expression not statically resolved; no request reconstruction claim",flush=True);return
    need(isinstance(request,dict),"fixed request object")
    fieldnames={"model","codeRevision","weightsManifestSha256","attemptKey","mode","prompt","durationMs","aspectRatio","maxExecutionSeconds","source","resolution"}
    need(set(request)<=fieldnames,"unexpected request fields")
    opts={}
    for kw in dumps[0].keywords:
        if kw.arg not in ("separators","sort_keys","ensure_ascii"):raise SystemExit("BLOCKED unsupported fixture serializer option")
        opts[kw.arg]=val(kw.value,vals)
    raw=json.dumps(request,**opts).encode("utf-8")
    expected_hash="10b01cd49961b80e867cb6ad7bdb61d898e5046b705880ca371ee97af977647b"
    need(len(raw)==510 and hashlib.sha256(raw).hexdigest()==expected_hash,"reconstructed request does not match persisted bytes")
    print("PASS reconstructed fixed request matches observed 510-byte SHA256; no request contents emitted",flush=True)
    fields=fieldnames-{"resolution"}
    need(set(request) in (fields,fieldnames) and request["model"]=="LTX-2.5" and request["codeRevision"]==rg.get("CODE_REVISION") and request["attemptKey"]==approval["attemptKey"] and request["weightsManifestSha256"]==approval["inventorySha256"],"fixed request identity")
    need(request["mode"]=="text" and request["source"] is None and request["aspectRatio"] in ("16:9","9:16","1:1") and request.get("resolution") in (None,"720p","1080p") and isinstance(request["prompt"],str) and 1<=len(request["prompt"].strip())<=4000 and "\0" not in request["prompt"],"fixed request mode or prompt contract")
    duration=request["durationMs"];limit=request["maxExecutionSeconds"]
    need(type(duration) is int and 1000<=duration<=30000 and type(limit) is int and 1<=limit<=480,"fixed duration/bound")
    frames=8*round((duration*24/1000-1)/8)+1
    need(abs(frames*1000/24-duration)<=50,"temporal grid mismatch")
    print("PASS fixed request fields, model/attempt binding, temporal grid and execution bound; static checks only",flush=True)
    print("CONTRACT fixture duration ms "+str(duration)+" frames "+str(frames)+" runner limit seconds "+str(limit)+" resolution "+str(request.get("resolution","legacy")),flush=True)
    prospective_scope="mkety-synthetic-a100-20261231-v4"
    prospective=dict(request);prospective["attemptKey"]="capability:"+hashlib.sha256(prospective_scope.encode()).hexdigest()
    prospective_raw=json.dumps(prospective,**opts).encode("utf-8")
    need(len(prospective_raw)==len(raw) and prospective["attemptKey"]!=request["attemptKey"],"prospective fixed request")
    print("CONTRACT proposed fresh fixture SHA256 "+hashlib.sha256(prospective_raw).hexdigest()+"; no namespace created or execution authorized",flush=True)

def main():
    a=az(["account","show"])
    need(a and os.environ["SUB"]==SUB and a.get("id")==SUB and a.get("tenantId")==os.environ["TENANT"] and a.get("state")=="Enabled","subscription")
    job=get(RG+"/providers/Microsoft.App/jobs/mkety-ltx-synthetic-a100-v1",API)
    need(job is not None,"GPU metadata")
    c=job.get("properties",{}).get("template",{}).get("containers",[])
    need(len(c)==1 and c[0].get("image")==REG+"/"+REPO+"@"+DIGEST,"pinned image mismatch")
    h=get(RG+"/providers/Microsoft.App/jobs/mkety-ltx-synthetic-a100-v1/executions","2026-01-01")
    need(h and not h.get("nextLink") and len(h.get("value",[]))==7 and all(x.get("properties",{}).get("status") in ("Succeeded","Failed") for x in h["value"]),"GPU history")
    registry=get(RG+"/providers/Microsoft.ContainerRegistry/registries/mketyprodacr","2025-11-01")
    if registry is None:registry=get(RG+"/providers/Microsoft.ContainerRegistry/registries/mketyprodacr","2023-07-01")
    need(registry and registry.get("properties",{}).get("loginServer")==REG and registry.get("properties",{}).get("adminUserEnabled") is False,"registry metadata")
    mode=registry.get("properties",{}).get("roleAssignmentMode")
    print("PASS exact pinned LTX image and seven terminal GPU executions",flush=True)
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
    from step95_integration import RUNNER_SHA,BENCHMARK_SHA
    need(hashlib.sha256(found["opt/mkety-ltx/runner.py"]).hexdigest()==RUNNER_SHA and hashlib.sha256(found["opt/mkety-ltx/benchmark_runtime.py"]).hexdigest()==BENCHMARK_SHA,"exact runtime sources")
    tree=ast.parse(found["opt/mkety-ltx/runner.py"])
    funcs=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="command"]
    need(len(funcs)==1,"exact runner command builder")
    fn=funcs[0]
    strings={n.value for n in ast.walk(fn) if isinstance(n,ast.Constant) and isinstance(n.value,str)}
    print("COMMAND exact pinned runner command-builder lines "+str(fn.lineno)+"-"+str(fn.end_lineno),flush=True)
    for flag in ("--offload","--quantization","--quantization-kind","--quantization-policy","--compile","--compile-transformer","--diffvae-optimization","--enhance-prompt","--marking","--watermark","--marker-root-path","--video-marker","--audio-marker"):
        print("COMMAND literal flag "+flag+" "+("present" if flag in strings else "absent"),flush=True)
    pairs=[]
    for n in ast.walk(fn):
        if isinstance(n,(ast.List,ast.Tuple)):
            for x,y in zip(n.elts,n.elts[1:]):
                if isinstance(x,ast.Constant) and x.value=="--offload":
                    pairs.append(y.value if isinstance(y,ast.Constant) and y.value in ("cpu","disk","none") else "dynamic")
    need(len(pairs)==1,"unique offload flag")
    print("COMMAND offload "+pairs[0],flush=True)
    links={child:parent for parent in ast.walk(fn) for child in ast.iter_child_nodes(parent)}
    markers=[n for n in ast.walk(fn) if isinstance(n,ast.Constant) and n.value=="--marker-root-path"]
    need(len(markers)==1,"unique marker flag")
    chain=[];node=markers[0]
    while node is not fn:
        node=links[node];chain.append(node)
    print("COMMAND marker flag AST ancestors "+",".join(type(n).__name__ for n in chain),flush=True)
    guarded=any(isinstance(n,(ast.If,ast.IfExp,ast.BoolOp,ast.Match,ast.For,ast.While,ast.comprehension,ast.Try)) for n in chain)
    print("COMMAND marker flag syntactically conditional "+str(guarded),flush=True)
    tests=[n for n in chain if isinstance(n,ast.If)]
    need(len(tests)==1,"unique marker condition")
    test=tests[0].test
    # Allow only public manifest field names; no private values or paths.
    permitted={"marker_root","marker_root_path","marking","marking_pack","marker_pack","markers","video_marker","audio_marker","weights","request","mode","text","image","audio","video"}
    literals={n.value for n in ast.walk(test) if isinstance(n,ast.Constant) and isinstance(n.value,str)}
    names={n.id for n in ast.walk(test) if isinstance(n,ast.Name)}
    print("COMMAND marker predicate AST "+",".join(sorted({type(n).__name__ for n in ast.walk(test)})),flush=True)
    print("COMMAND marker predicate public identifiers "+",".join(sorted(names&permitted))+" other count "+str(len(names-permitted)),flush=True)
    print("COMMAND marker predicate public keys "+",".join(sorted(literals&permitted))+" other count "+str(len(literals-permitted)),flush=True)
    none_test=isinstance(test,ast.Compare) and isinstance(test.left,ast.Name) and test.left.id=="marker_root" and len(test.ops)==1 and isinstance(test.ops[0],ast.IsNot) and len(test.comparators)==1 and isinstance(test.comparators[0],ast.Constant) and test.comparators[0].value is None
    print("COMMAND marker predicate is marker_root not None "+str(none_test),flush=True)
    # Trace the exact marker root variable to the call into command().
    # Keep only fixed public identifiers and structural line references.
    public={"marker_root","marker_root_path","marking_root","weights","models","request","mode","source","output","cache_loader","weights_loader","load_weights","execute","command","validate_cache","validate_weights","inventory","get","str","Path","is_dir","exists","None"}
    def shape(n):
        if isinstance(n,ast.Name):return n.id if n.id in public else "other-name"
        if isinstance(n,ast.Constant):
            if n.value is None:return "None"
            if isinstance(n.value,str):return n.value if n.value in public else "other-string"
            return "other-literal"
        if isinstance(n,ast.Attribute):return shape(n.value)+"."+(n.attr if n.attr in public else "other-attribute")
        if isinstance(n,ast.Subscript):return shape(n.value)+"["+shape(n.slice)+"]"
        if isinstance(n,ast.Call):return shape(n.func)+"("+",".join(shape(x) for x in n.args)+")"
        if isinstance(n,ast.BinOp) and isinstance(n.op,ast.Div):return shape(n.left)+"/"+shape(n.right)
        if isinstance(n,ast.IfExp):return "conditional("+shape(n.body)+","+shape(n.orelse)+")"
        return type(n).__name__
    for label,src in (("runner",found["opt/mkety-ltx/runner.py"]),("benchmark",found["opt/mkety-ltx/benchmark_runtime.py"])):
        tt=ast.parse(src)
        for fun in (n for n in tt.body if isinstance(n,ast.FunctionDef)):
            params=fun.args.posonlyargs+fun.args.args
            for idx,arg in enumerate(params):
                if arg.arg=="marker_root":
                    defaults=[None]*(len(params)-len(fun.args.defaults))+fun.args.defaults
                    print("COMMAND marker parameter "+label+" line "+str(fun.lineno)+" index "+str(idx)+" default "+(shape(defaults[idx]) if defaults[idx] is not None else "required"),flush=True)
            for n in ast.walk(fun):
                if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="marker_root" for t in n.targets):
                    print("COMMAND marker assignment "+label+" line "+str(n.lineno)+" shape "+shape(n.value),flush=True)
                if isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name) and n.target.id=="marker_root":
                    print("COMMAND marker assignment "+label+" line "+str(n.lineno)+" shape "+shape(n.value),flush=True)
                if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="command":
                    print("COMMAND caller "+label+" line "+str(n.lineno)+" argument shapes "+",".join(shape(x) for x in n.args)+" marker keyword "+",".join(shape(x.value) for x in n.keywords if x.arg=="marker_root"),flush=True)
    # Trace destructuring and callback wiring; previous simple-assignment
    # audit deliberately did not resolve tuple assignments.
    bt=ast.parse(found["opt/mkety-ltx/benchmark_runtime.py"])
    rt=ast.parse(found["opt/mkety-ltx/runner.py"])
    rf={n.name:n for n in rt.body if isinstance(n,ast.FunctionDef)}
    bf={n.name:n for n in bt.body if isinstance(n,ast.FunctionDef)}
    execute=rf["execute"];synth=bf["synthetic_a100"]
    binds=[]
    for n in ast.walk(execute):
        if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=="marker_root" and isinstance(x.ctx,ast.Store) for t in n.targets for x in ast.walk(t)):
            print("COMMAND marker store runner line "+str(n.lineno)+" RHS "+shape(n.value)+" target types "+",".join(type(t).__name__ for t in n.targets),flush=True)
            if isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name):
                binds.append(n.value.func.id)
    calls=[n for n in ast.walk(synth) if isinstance(n,ast.Call) and call_name(n.func).rsplit(".",1)[-1]=="execute"]
    need(len(calls)==1,"exact synthetic runner call")
    call=calls[0];params=execute.args.posonlyargs+execute.args.args
    bound={x.arg:y for x,y in zip(params,call.args)}
    bound.update({k.arg:k.value for k in call.keywords if k.arg is not None})
    for n in binds:
        expr=bound.get(n)
        print("COMMAND marker callback bound "+str(isinstance(expr,ast.Name) and expr.id in bf),flush=True)
        if isinstance(expr,ast.Name) and expr.id in bf:
            cb=bf[expr.id]
            print("COMMAND marker callback source lines "+str(cb.lineno)+"-"+str(cb.end_lineno),flush=True)
            for r in ast.walk(cb):
                if isinstance(r,ast.Return):
                    print("COMMAND marker callback return line "+str(r.lineno)+" shape "+("tuple("+",".join(shape(x) for x in r.value.elts)+")" if isinstance(r.value,(ast.Tuple,ast.List)) else shape(r.value)),flush=True)
            # Report whether the callback returns a literal non-null path
            # expression in the marker slot. Actual file existence not read.
            stores=[r for r in ast.walk(cb) if isinstance(r,(ast.Assign,ast.AnnAssign)) and any(isinstance(x,ast.Name) and x.id in ("marker_root","marking_root","marker") and isinstance(x.ctx,ast.Store) for t in (r.targets if isinstance(r,ast.Assign) else [r.target]) for x in ast.walk(t))]
            for r in stores:print("COMMAND marker callback assignment line "+str(r.lineno)+" shape "+shape(r.value),flush=True)
    print("HOLD marker binding traced statically; no model file contents or observed branch execution",flush=True)
    # Trace only literal occurrences of this same field in the two pinned
    # modules, not any paths or model-file contents.
    for key in sorted(literals&permitted):
        for label,src in (("runner",found["opt/mkety-ltx/runner.py"]),("benchmark",found["opt/mkety-ltx/benchmark_runtime.py"])):
            t=ast.parse(src)
            for fun in (n for n in t.body if isinstance(n,ast.FunctionDef)):
                hits=[n.lineno for n in ast.walk(fun) if isinstance(n,ast.Constant) and n.value==key]
                if hits:
                    print("COMMAND marker key "+key+" module "+label+" function lines "+str(fun.lineno)+"-"+str(fun.end_lineno)+" occurrences "+",".join(map(str,sorted(hits))),flush=True)

    print("HOLD syntax does not establish execution if an earlier control-flow exit occurs",flush=True)

    print("HOLD absent literal flag does not establish upstream default; compare pinned CLI and model checkpoint metadata separately",flush=True)
    print("PASS bounded pinned-image static source analysis; no image execution, GPU, raw source or permission changes",flush=True)
if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,TypeError,SyntaxError,subprocess.TimeoutExpired):raise SystemExit("BLOCKED unexpected registry or source shape; no retry or access expansion") from None
