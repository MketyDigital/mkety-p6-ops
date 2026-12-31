"""Candidate mount guard for CPU import-only diagnostics.
Allows only the existing, verified read-only model mount, if inherited.
Does not enumerate, open, hash, or load any model file.
Not authorized for live execution by these tests.
"""
import os,stat
from pathlib import Path
PROTECTED=("/models","/work","/approval","/attempts")
def validate(rows,exists,lstat,flags):
    # mountinfo path field uses octal escapes. Decode fixed escape grammar
    # before checking exact and nested mount paths.
    import re
    mounts=[]
    for row in rows:
        parts=row.split()
        if len(parts)<10 or "-" not in parts:raise RuntimeError("mountinfo malformed")
        path=re.sub(r"\\([0-7]{3})",lambda m:chr(int(m.group(1),8)),parts[4])
        if any(path==p or path.startswith(p+"/") for p in PROTECTED):
            mounts.append((path,parts[5].split(",")))
    if any(exists(p) for p in PROTECTED[1:]):raise RuntimeError("attempt path present")
    if any(p!="/models" for p,_ in mounts) or len(mounts)>1:raise RuntimeError("unexpected scoped mount")
    if not exists("/models"):
        if mounts:raise RuntimeError("inconsistent mount visibility")
        return "absent"
    mode=lstat("/models").st_mode
    if not stat.S_ISDIR(mode) or not mounts:raise RuntimeError("model path not verified mount")
    if "ro" not in mounts[0][1] or "rw" in mounts[0][1] or not flags("/models")&os.ST_RDONLY:raise RuntimeError("model mount not read-only")
    return "inherited-readonly"
def check():
    if os.geteuid()!=10001:raise RuntimeError("nonroot required")
    return validate(Path("/proc/self/mountinfo").read_text().splitlines(),os.path.lexists,os.lstat,lambda p:os.statvfs(p).f_flag)
