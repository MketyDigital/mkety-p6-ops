"""Offline candidate: bounded synthetic inference exception classification.

Consumes only the existing in-memory diagnostic tail. No raw output, arbitrary
module/symbol names, paths, model contents, customer data, or network calls.
Not attached to any live job; a separate reviewed synthetic run is required.
"""
import re
LIMIT=8192
ROOTS=frozenset({
    "ltx_core","ltx_pipelines","ltx_kernels","torch","torchvision","torchaudio",
    "transformers","accelerate","safetensors","numpy","scipy","colour","av",
    "OpenImageIO","cloudpickle","PIL","einops","tokenizers","huggingface_hub",
    "triton","natten","videoseal","audioseal","flash_attn","flash_attn_interface",
    "xformers","torchao","bitsandbytes","nvidia","cutlass","cuda","diffusers",
    "packaging","typing_extensions","librosa","cv2","sentencepiece","google",
})
SYMBOLS=frozenset({
    "Gemma4UnifiedProcessor","Gemma4AudioAttention","Gemma4AudioRelPositionalEncoding",
    "GemmaTextEncoderConfigurator","build_gemma_hf_config","ROPE_INIT_FUNCTIONS",
    "AutoModelForImageTextToText","PretrainedConfig","PreTrainedModel","ProcessorMixin",
    "DistilledPipeline","flash_attn_func","flash_attn_varlen_func",
    "scaled_dot_product_attention","SDPBackend","ThrMma",
})
KINDS=frozenset({"ModuleNotFoundError","ImportError","OSError","RuntimeError"})
CATEGORIES=frozenset({"missing-module","missing-symbol","shared-library","undefined-symbol","abi-version","circular-import","import-other"})
TOKEN=r"[A-Za-z_][A-Za-z0-9_.]{0,159}"
EXCEPTION=re.compile(r"^(?:(?:builtins|importlib)\.)?(ModuleNotFoundError|ImportError|OSError|RuntimeError):[ \t]*(.{0,2048})$")
MISSING=re.compile(r"^No module named ['\"]("+TOKEN+r")['\"](?:;|$)")
SYMBOL=re.compile(r"^cannot import name ['\"]("+TOKEN+r")['\"] from (?:partially initialized module )?['\"]("+TOKEN+r")['\"]")
def root(name):
    if not isinstance(name,str):return "unknown"
    value=name.split(".",1)[0]
    return value if value in ROOTS else "unknown"
def classify_tail(tail):
    if not isinstance(tail,(bytes,bytearray)) or len(tail)>LIMIT:raise ValueError("tail bound")
    # First line can be truncated by the bounded tail; match complete
    # exception line syntax only. Classification is evidence, not causality.
    records=[]
    for line in bytes(tail).decode("utf-8",errors="replace").splitlines():
        m=EXCEPTION.fullmatch(line.strip())
        if not m:continue
        kind,body=m.groups();category=None;dependency="unknown";symbol="unknown"
        missing=MISSING.match(body);symbol_match=SYMBOL.match(body);lower=body.lower()
        if missing and kind in ("ModuleNotFoundError","ImportError"):
            category="missing-module";dependency=root(missing.group(1))
        elif symbol_match and kind=="ImportError":
            category="circular-import" if "partially initialized module" in lower else "missing-symbol"
            dependency=root(symbol_match.group(2))
            value=symbol_match.group(1)
            symbol=value if value in SYMBOLS else "unknown"
        elif "undefined symbol:" in lower:category="undefined-symbol"
        elif any(x in lower for x in ("glibcxx_","glibc_","cxxabi_")) and ("not found" in lower or "version" in lower):category="abi-version"
        elif "cannot open shared object file" in lower or "dll load failed" in lower or "library not loaded" in lower:category="shared-library"
        elif kind in ("ModuleNotFoundError","ImportError"):category="import-other"
        if category is None:continue
        rec={"kind":kind,"category":category,"dependency":dependency,"symbol":symbol}
        validate(rec)
        if rec not in records:records.append(rec)
    # Keep at most the final four distinct exception classifications, in
    # observed order. Do not store raw text or assume the last is root cause.
    return records[-4:]
def validate(record):
    if not isinstance(record,dict) or set(record)!={"kind","category","dependency","symbol"}:raise ValueError("record schema")
    if not all(isinstance(v,str) for v in record.values()):raise ValueError("record type")
    if record["kind"] not in KINDS or record["category"] not in CATEGORIES or record["dependency"] not in ROOTS|{"unknown"} or record["symbol"] not in SYMBOLS|{"unknown"}:raise ValueError("record allowlist")
