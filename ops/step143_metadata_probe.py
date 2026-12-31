"""Offline candidate for fixed installed metadata audit.
No model reads, dependency installation, network calls or package constructors.
Optional module absence is inventory, not a failure. Unknown names are counted.
"""
import importlib.metadata as md
import importlib.util
import json,os,sys
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
ROOTS=("blockwise_cpp","ops_cpp","omegaconf","tqdm","mps_sdpa","ltx_kernels",
       "torchcodec","soxr","librosa","soundfile","sentencepiece","google",
       "antlr4","yaml","psutil","regex","requests","packaging","filelock",
       "fsspec","sympy","networkx","jinja2","typing_extensions","markupsafe",
       "httpx","scikit_learn","sklearn","pydantic","einops","numpy","scipy",
       "torch","torchvision","torchaudio","transformers","accelerate","tokenizers",
       "safetensors","huggingface_hub","videoseal","audioseal","cv2","decord",
       "triton","natten","av","OpenImageIO","PIL","cloudpickle","colour")
SEEDS=("torch","torchvision","torchaudio","transformers","accelerate","tokenizers",
       "huggingface-hub","safetensors","numpy","scipy","colour-science","av",
       "openimageio","cloudpickle","pillow","einops","tqdm","ltx-core","ltx-pipelines")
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
def main():
    if os.geteuid()!=10001 or os.environ.get("CUDA_VISIBLE_DEVICES")!="" or os.environ.get("HF_HUB_OFFLINE")!="1" or os.environ.get("TRANSFORMERS_OFFLINE")!="1":raise RuntimeError("CPU isolation")
    saved=os.dup(1)
    try:
        with open(os.devnull,"wb") as sink:
            os.dup2(sink.fileno(),1);os.dup2(sink.fileno(),2)
            result=audit()
        raw=("DEPENDENCY_METADATA "+json.dumps(result,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")
        if len(raw)>16384:raise RuntimeError("metadata envelope")
        os.write(saved,raw)
    finally:os.close(saved)
if __name__=="__main__":
    try:main()
    except BaseException:raise SystemExit(1) from None
