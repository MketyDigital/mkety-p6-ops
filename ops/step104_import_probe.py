"""Candidate isolated CPU import-only smoke. Not deployed.

Caller must first establish the reviewed runtime isolation, fixed clean env,
CPU-only allocation and exact pinned image. No weight/model constructor,
package install, network request, source or customer data is used.
"""
import importlib,importlib.metadata as md,json,os,re,sys,time
# Explicit targets from the pinned upstream core/pipelines source and manifests.
TARGETS=(
 ("torch",()),("torchvision",()),("torchaudio",()),("transformers",()),
 ("accelerate",()),("safetensors",()),("numpy",()),("scipy",()),("colour",()),
 ("av",()),("OpenImageIO",()),("cloudpickle",()),("PIL",()),("einops",()),
 ("transformers",("AutoModelForImageTextToText","PretrainedConfig","PreTrainedModel","ProcessorMixin")),
 ("transformers.modeling_rope_utils",("ROPE_INIT_FUNCTIONS",)),
 ("transformers.models.gemma4.modeling_gemma4",("Gemma4AudioAttention","Gemma4AudioRelPositionalEncoding")),
 ("transformers.models.gemma4_unified.processing_gemma4_unified",("Gemma4UnifiedProcessor",)),
 ("ltx_core.text_encoders.gemma.gemma_assets",("build_gemma_hf_config",)),
 ("ltx_core.text_encoders.gemma.encoders.encoder_configurator",("GemmaTextEncoderConfigurator",)),
 ("ltx_core.loader.gemma",()),
 ("ltx_pipelines.distilled",("DistilledPipeline",)),
 ("ltx_pipelines.a2vid_two_stage",()),("ltx_pipelines.ic_lora",()),
)
DISTS=("torch","torchvision","torchaudio","transformers","accelerate","safetensors","numpy","scipy","colour-science","av","openimageio","cloudpickle","pillow","einops","tokenizers","huggingface-hub","triton","natten","videoseal","audioseal")
ROOTS=frozenset(x.split(".")[0] for x,_ in TARGETS)|{"tokenizers","huggingface_hub","triton","natten","videoseal","audioseal","librosa","cv2","torchao","flash_attn","xformers","packaging","sentencepiece","protobuf"}
KINDS=frozenset(("ImportError","ModuleNotFoundError","AttributeError","OSError","RuntimeError","TypeError","ValueError","AssertionError","SystemExit"))
VERSION=re.compile(r"[0-9][0-9A-Za-z.+!_-]{0,79}")
def classify(exc):
    kind=type(exc).__name__
    name=getattr(exc,"name",None)
    root=name.split(".")[0] if isinstance(name,str) else None
    return {"kind":kind if kind in KINDS else "other","dependency":root if root in ROOTS else "unknown"}
def probe(index,loader=importlib.import_module):
    if type(index) is not int or not 0<=index<len(TARGETS):raise ValueError("invalid fixed index")
    name,symbols=TARGETS[index];start=time.monotonic();symbol_index=None
    try:
        mod=loader(name)
        for j,symbol in enumerate(symbols):
            symbol_index=j;getattr(mod,symbol)
        status="passed";error=None
    except Exception as exc:
        status="failed";error=classify(exc)
    # A fixed target ID and known symbol index only; never raw exception text.
    return {"target":index,"status":status,"error":error,"symbolIndex":symbol_index if status=="failed" else None,"elapsedMs":max(0,round((time.monotonic()-start)*1000))}
def metadata():
    out={}
    for name in DISTS:
        try:v=md.version(name)
        except md.PackageNotFoundError:v="not-found"
        except Exception:v="unavailable"
        out[name]=v if isinstance(v,str) and (v in ("not-found","unavailable") or VERSION.fullmatch(v)) else "unavailable"
    return out
def guard():
    if os.geteuid()!=10001:raise RuntimeError("nonroot required")
    if os.environ.get("CUDA_VISIBLE_DEVICES")!="":raise RuntimeError("CPU-only required")
    if any(os.path.ismount(p) or os.path.exists(p) for p in ("/models","/work","/approval","/attempts")):raise RuntimeError("model and attempt paths excluded")
    if os.environ.get("HF_HUB_OFFLINE")!="1" or os.environ.get("TRANSFORMERS_OFFLINE")!="1":raise RuntimeError("offline environment required")
def main():
    # Run each fixed target in a fresh child under the independently
    # established isolation. Suppress arbitrary library output at fd level.
    guard()
    if len(sys.argv)!=2:raise RuntimeError("fixed probe required")
    idx=int(sys.argv[1])
    saved=os.dup(1)
    try:
        with open(os.devnull,"wb") as sink:
            os.dup2(sink.fileno(),1);os.dup2(sink.fileno(),2)
            if idx==-1:r={"versions":metadata()}
            else:r=probe(idx)
        raw=("IMPORT_PROBE "+json.dumps(r,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")
        if len(raw)>8192:raise RuntimeError("probe envelope bound")
        os.write(saved,raw)
    finally:os.close(saved)
if __name__=="__main__":
    try:main()
    except BaseException:raise SystemExit(1) from None
