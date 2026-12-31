"""Version 2 isolated synthetic attachment candidate; offline only.

The caller must independently establish exact fresh authorized mounts,
original bootstrap isolation, pinned module hashes, and the independently
computed fixed request digest. No Azure calls or deployed changes here.
"""
import ast
import copy
import hashlib
import math
import os
from pathlib import Path
import re
import stat
import time
from step116_diagnostic import SyntheticJournal,StageTracker,emit,DiagnosticFailure,validate_record
from step95_integration import BENCHMARK_SHA,RUNNER_SHA,instrument_runner,target,syntax_equal

def require(ok,label):
    if not ok:raise DiagnosticFailure(label)

def compile_benchmark_attachment(source):
    require(isinstance(source,bytes) and hashlib.sha256(source).hexdigest()==BENCHMARK_SHA,"benchmark-hash")
    original=ast.parse(source);tree=copy.deepcopy(original)
    fn=target(tree,"synthetic_a100")
    require(not any(isinstance(n,ast.Name) and n.id=="_p6_execute" for n in ast.walk(tree)),"bridge-collision")
    hits=[n for n in ast.walk(fn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="execute"]
    require(len(hits)==1 and hits[0].lineno==146 and len(hits[0].args)==2 and len(hits[0].keywords)==1 and hits[0].keywords[0].arg=="cache_loader","call-shape")
    hits[0].func=ast.Name(id="_p6_execute",ctx=ast.Load())
    ast.fix_missing_locations(tree)
    reversed_tree=copy.deepcopy(tree);rev=target(reversed_tree,"synthetic_a100")
    matches=[n for n in ast.walk(rev) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="_p6_execute"]
    require(len(matches)==1,"reverse-call")
    matches[0].func=ast.Name(id="execute",ctx=ast.Load())
    require(syntax_equal(original,reversed_tree),"benchmark-reversibility")
    module=ast.Module(body=[fn],type_ignores=[])
    return compile(ast.fix_missing_locations(module),"p6-synthetic-entrypoint-candidate","exec")

def compile_runner_attachment(source):
    tree,_=instrument_runner(source)
    module=ast.Module(body=[target(tree,"execute")],type_ignores=[])
    return compile(ast.fix_missing_locations(module),"p6-synthetic-runner-function-candidate","exec")

class DeadlineTracker(StageTracker):
    def __init__(self,report,deadline):
        super().__init__(report);self.deadline=deadline
    def run(self,args,seconds):
        require(type(seconds) is int and 1<=seconds<=480,"invalid-runner-bound")
        remaining=math.floor(self.deadline-time.monotonic())
        require(remaining>=1,"diagnostic-deadline-exhausted")
        return super().run(args,min(seconds,remaining))

class RequestBoundBridge:
    """Single-use exact-request bridge for trusted synthetic caller only.

    The bridge does not establish mount authorization, namespace freshness,
    source immutability, or subprocess isolation by itself. It must not be
    used for customer requests. The work/model paths are supplied by the
    trusted fixed bootstrap (temporary paths in offline tests).
    """
    def __init__(self,*,work,models,expected_request_sha,expected_cache_loader,
                 runner_factory,limit,console=emit):
        require(isinstance(expected_request_sha,str) and re.fullmatch(r"[a-f0-9]{64}",expected_request_sha) is not None,"request-digest")
        require(type(limit) is int and 1<=limit<=480,"runner-bound")
        require(callable(expected_cache_loader) and callable(runner_factory) and callable(console),"bridge-callback")
        self.work=Path(work);self.models=Path(models)
        self.sha=expected_request_sha;self.loader=expected_cache_loader
        self.factory=runner_factory;self.limit=limit;self.console=console
        self.used=False
    def __call__(self,work,models,*,cache_loader):
        require(not self.used,"bridge-replay")
        self.used=True
        require(Path(work)==self.work and Path(models)==self.models and cache_loader is self.loader,"bridge-binding")
        fd=os.open(self.work,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
        try:
            start=time.monotonic()
            with SyntheticJournal(fd,request_sha256=self.sha) as journal:
                mandatory=("request-validation","cache-validation","source-validation","cuda-preflight","inference","native-validation","output-validation","result-persist")
                ordered=[]
                def report(record):
                    validate_record(record)
                    if record["event"]=="start":
                        candidate=tuple(ordered+[record["stage"]])
                        with_encode=mandatory[:6]+("encode",)+mandatory[6:]
                        require(any(candidate==sequence[:len(candidate)] for sequence in (mandatory,with_encode)),"unexpected-stage-order")
                        ordered.append(record["stage"])
                    journal(record)  # persist before console; fail closed on write failure
                    self.console(record)
                tracker=DeadlineTracker(report,start+self.limit)
                runner=self.factory(tracker)
                require(callable(runner),"runner-factory")
                require(time.monotonic()<tracker.deadline,"diagnostic-deadline-exhausted")
                result=runner(self.work,self.models,cache_loader=cache_loader)
                require(tracker.active is None and not journal.failed and journal.active is None,"incomplete-stage")
                require(journal.seen in (
                    {"request-validation","cache-validation","source-validation","cuda-preflight","inference","native-validation","output-validation","result-persist"},
                    {"request-validation","cache-validation","source-validation","cuda-preflight","inference","native-validation","encode","output-validation","result-persist"}
                ),"incomplete-stage-coverage")
                require(time.monotonic()<=tracker.deadline,"diagnostic-deadline-exhausted")
                return result
        finally:os.close(fd)

def inspect_attachment(found):
    benchmark=found["opt/mkety-ltx/benchmark_runtime.py"]
    runner=found["opt/mkety-ltx/runner.py"]
    compile_benchmark_attachment(benchmark)
    compile_runner_attachment(runner)
    print("PASS exact synthetic entrypoint attachment compiled; only execute call redirected; whole benchmark AST reversible",flush=True)
    print("PASS isolated instrumented runner function compiled; no module import or recovered source execution",flush=True)
    print("HOLD live fixed namespace/approval binding and actual seccomp, mount and GPU acceptance required",flush=True)
