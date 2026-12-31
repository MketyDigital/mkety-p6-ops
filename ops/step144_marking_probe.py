"""Candidate for targeted marking imports and installed metadata audit.
No requested model reads, dependency installation, network calls or model constructors.
Optional module absence is inventory, not a failure. Unknown names are counted.
"""
import importlib
import importlib.metadata as md
import importlib.util
import json,os,sys,signal,subprocess,select,time
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
ROOTS=("blockwise_cpp","ops_cpp","omegaconf","tqdm","mps_sdpa","ltx_kernels",
       "torchcodec","soxr","librosa","soundfile","sentencepiece","google",
       "antlr4","yaml","psutil","regex","requests","packaging","filelock",
       "fsspec","sympy","networkx","jinja2","typing_extensions","markupsafe",
       "httpx","scikit_learn","sklearn","pydantic","einops","numpy","scipy",
       "torch","torchvision","torchaudio","transformers","accelerate","tokenizers",
       "safetensors","huggingface_hub","videoseal","audioseal","cv2","decord",
       "triton","natten","av","OpenImageIO","PIL","cloudpickle","colour",
       "ltx_core","ltx_pipelines","iopath","timm","hydra","skimage","torchmetrics",
       "fvcore","torch_dct","audiocraft","julius","pesq","pystoi","resampy","numba",
       "matplotlib","pandas","imageio","imageio_ffmpeg","scikit_image","seaborn")
SEEDS=("torch","torchvision","torchaudio","transformers","accelerate","tokenizers",
       "huggingface-hub","safetensors","numpy","scipy","colour-science","av",
       "openimageio","cloudpickle","pillow","einops","tqdm","ltx-core","ltx-pipelines",
       "videoseal","audioseal","omegaconf")
KNOWN=frozenset(canonicalize_name(n) for n in SEEDS+ROOTS+(
    "typing-extensions","pyyaml","antlr4-python3-runtime","protobuf","scikit-learn",
    "huggingface-hub","hf-xet","charset-normalizer","urllib3","certifi","idna",
    "httpcore","anyio","h11","sniffio","mpmath","setuptools","wheel","six",
    "opencv-python","opencv-python-headless","nvidia-cudnn-cu13","nvidia-cuda-runtime-cu13",
    "nvidia-cublas-cu13","nvidia-cuda-nvrtc-cu13","nvidia-cufft-cu13","nvidia-curand-cu13",
    "nvidia-cusolver-cu13","nvidia-cusparse-cu13","nvidia-nccl-cu13","nvidia-nvjitlink-cu13",
    "nvidia-cusparselt-cu13","cuda-bindings","cuda-pathfinder","cuda-toolkit"))
def audit(distribution=md.distribution, spec=importlib.util.find_spec):
    modules={}
    for n in ROOTS:
        try:modules[n]="present" if spec(n) is not None else "absent"
        except Exception:modules[n]="unavailable"
    pending=list(SEEDS);seen=set();issues=set();unknown=set();missing_seed=[];edges=0
    def add(parent,dep,kind):
        if parent in KNOWN and dep in KNOWN:issues.add((parent,dep,kind))
        else:unknown.add((parent,dep,kind))
    while pending:
        n=canonicalize_name(pending.pop(0))
        if n in seen:continue
        seen.add(n)
        if len(seen)>100:raise RuntimeError("distribution bound")
        try:d=distribution(n)
        except md.PackageNotFoundError:
            if n in SEEDS:missing_seed.append(n)
            continue
        reqs=d.requires or []
        if len(reqs)>250:raise RuntimeError("requirement bound")
        for raw in reqs:
            edges+=1
            if edges>2000 or not isinstance(raw,str) or len(raw)>2048:raise RuntimeError("metadata bound")
            req=Requirement(raw)
            if req.marker is not None and not req.marker.evaluate({"extra":""}):continue
            dep=canonicalize_name(req.name)
            try:child=distribution(dep)
            except md.PackageNotFoundError:add(n,dep,"missing");continue
            if req.specifier and not req.specifier.contains(child.version,prereleases=True):
                add(n,dep,"version-mismatch")
            if dep not in seen:pending.append(dep)
    if len(issues)>100:raise RuntimeError("issue bound")
    return {"modules":modules,"seedMetadataAbsent":sorted(missing_seed),"visited":len(seen),
            "requirementsExamined":edges,"issues":[{"parent":a,"dependency":b,"status":c} for a,b,c in sorted(issues)],
            "unknownIssueCount":len(unknown)}
# Only exact public marker import/symbol accesses; never call constructors.
TARGETS=(
    ("ltx_pipelines.marking.audio_seal",("AudioSealMarker",)),
    ("ltx_pipelines.marking.video_seal",("VideoSealMarker",)),
    ("videoseal.utils.cfg",("SubModelConfig","VideosealConfig","setup_model")),
    ("omegaconf",("OmegaConf",)),
)
KINDS=frozenset(("ModuleNotFoundError","ImportError","AttributeError","RuntimeError","OSError","ValueError","TypeError","other"))
SAFE_ROOTS=frozenset(ROOTS)
def describe(exc):
    chain=[];seen=set()
    while exc is not None and id(exc) not in seen and len(chain)<6:
        seen.add(id(exc))
        kind=type(exc).__name__
        name=getattr(exc,"name",None) if isinstance(exc,ImportError) else None
        root=name.split(".",1)[0] if isinstance(name,str) else ""
        chain.append({"kind":kind if kind in KINDS else "other","dependency":root if root in SAFE_ROOTS else "unknown"})
        exc=exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return chain
def probe_one(index,loader=importlib.import_module):
    module,symbols=TARGETS[index]
    try:
        obj=loader(module)
        for sym in symbols:getattr(obj,sym)
        return {"target":index,"status":"passed","chain":[]}
    except Exception as exc:
        return {"target":index,"status":"failed","chain":describe(exc)}
def valid_record(v,index):
    return (isinstance(v,dict) and set(v)=={"target","status","chain"} and type(v["target"]) is int and v["target"]==index
        and isinstance(v["status"],str) and v["status"] in ("passed","failed") and isinstance(v["chain"],list) and
        ((v["status"]=="passed" and not v["chain"]) or (v["status"]=="failed" and 1<=len(v["chain"])<=6))
        and all(isinstance(x,dict) and set(x)=={"kind","dependency"} and isinstance(x["kind"],str) and isinstance(x["dependency"],str) and x["kind"] in KINDS and x["dependency"] in SAFE_ROOTS|{"unknown"} for x in v["chain"]))
def guard():
    if os.geteuid()!=10001 or os.environ.get("CUDA_VISIBLE_DEVICES")!="" or os.environ.get("HF_HUB_OFFLINE")!="1" or os.environ.get("TRANSFORMERS_OFFLINE")!="1":raise RuntimeError("CPU isolation")
def child(index):
    guard()
    saved=os.dup(1)
    with open(os.devnull,"wb") as sink:
        os.dup2(sink.fileno(),1);os.dup2(sink.fileno(),2)
        result=probe_one(index)
    raw=json.dumps(result,sort_keys=True,separators=(",",":")).encode("ascii")
    if len(raw)>2048:raise RuntimeError("record bound")
    os.write(saved,raw);os.close(saved)
def bounded_probe(index,source):
    p=subprocess.Popen([sys.executable,"-I","-B","-c",source,str(index)],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True,close_fds=True)
    # -I ignores PYTHONPATH; restore the exact pinned source roots inside the
    # child only, from the inherited reviewed environment, before imports.
    try:
        limit=time.monotonic()+45;data=bytearray()
        while True:
            left=limit-time.monotonic()
            if left<=0:return {"target":index,"status":"timeout","chain":[]}
            ready,_,_=select.select([p.stdout],[],[],left)
            if not ready:return {"target":index,"status":"timeout","chain":[]}
            piece=os.read(p.stdout.fileno(),2049-len(data))
            if not piece:break
            data.extend(piece)
            if len(data)>2048:return {"target":index,"status":"invalid","chain":[]}
        if p.wait(timeout=max(0.1,limit-time.monotonic()))!=0:return {"target":index,"status":"process-failed","chain":[]}
        try:r=json.loads(data)
        except (ValueError,TypeError):return {"target":index,"status":"invalid","chain":[]}
        return r if valid_record(r,index) else {"target":index,"status":"invalid","chain":[]}
    except subprocess.TimeoutExpired:return {"target":index,"status":"timeout","chain":[]}
    finally:
        # Kill the dedicated process group even if an import left descendants.
        try:os.killpg(p.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        p.stdout.close()
        try:p.wait(timeout=3)
        except subprocess.TimeoutExpired:raise RuntimeError("child exit unproven")
def main():
    guard()
    # Source is supplied by the checked-in preview, not read from model storage.
    source=globals().get("MARKING_CHILD_SOURCE")
    if not isinstance(source,str) or len(source)>20000:raise RuntimeError("fixed child source missing")
    saved=os.dup(1);saved_err=os.dup(2)
    try:
        with open(os.devnull,"wb") as sink:
            os.dup2(sink.fileno(),1);os.dup2(sink.fileno(),2)
            for i in range(len(TARGETS)):
                r=bounded_probe(i,source)
                raw=("MARKING_IMPORT "+json.dumps(r,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")
                if len(raw)>2048:raise RuntimeError("marking result envelope")
                os.write(saved,raw)
            try:result=audit()
            except Exception:
                os.write(saved,b"HOLD DEPENDENCY_METADATA unavailable\n")
                return
        raw=("DEPENDENCY_METADATA "+json.dumps(result,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")
        if len(raw)>16384:raise RuntimeError("metadata envelope")
        os.write(saved,raw)
    finally:
        os.dup2(saved,1);os.dup2(saved_err,2);os.close(saved);os.close(saved_err)
if __name__=="__main__":
    try:main()
    except BaseException:raise SystemExit(1) from None
