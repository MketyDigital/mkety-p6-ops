import hashlib,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from step116_diagnostic import DiagnosticFailure,JOURNAL_NAME
from step117_attachment import RequestBoundBridge,DeadlineTracker,compile_benchmark_attachment,compile_runner_attachment

class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name);self.work=self.root/"work";self.models=self.root/"models"
        self.work.mkdir();self.models.mkdir()
        self.raw=b'{"fixed":"offline-synthetic-fixture"}'
        (self.work/"request.json").write_bytes(self.raw)
        self.sha=hashlib.sha256(self.raw).hexdigest()
        self.records=[];self.loader=lambda:None
    def tearDown(self):self.tmp.cleanup()
    def bridge(self,factory,sha=None,limit=10):
        return RequestBoundBridge(work=self.work,models=self.models,expected_request_sha=sha or self.sha,
            expected_cache_loader=self.loader,runner_factory=factory,limit=limit,console=self.records.append)
    def invoke(self,b):return b(self.work,self.models,cache_loader=self.loader)
    def factory(self,tracker,encode=False):
        def run(work,models,*,cache_loader):
            for name in ("request-validation","cache-validation","source-validation","cuda-preflight"):
                with tracker.stage(name):pass
            with tracker.stage("inference"):tracker.run([sys.executable,"-c","print('private-fixture-text')"],3)
            with tracker.stage("native-validation"):pass
            if encode:
                with tracker.stage("encode"):tracker.run([sys.executable,"-c","print('ok')"],3)
            with tracker.stage("output-validation"):pass
            with tracker.stage("result-persist"):pass
            return "test-only"
        return run
    def test_all_stages(self):
        b=self.bridge(self.factory)
        self.assertEqual(self.invoke(b),"test-only")
        self.assertEqual(len(self.records),16)
        journal=(self.work/JOURNAL_NAME).read_text()
        self.assertEqual([json.loads(s) for s in journal.splitlines()],self.records)
        self.assertNotIn("private-fixture-text",journal)
        self.assertEqual((self.work/"request.json").read_bytes(),self.raw)
        with self.assertRaises(DiagnosticFailure):self.invoke(b)
    def test_conditional_encode(self):
        self.invoke(self.bridge(lambda t:self.factory(t,True)))
        self.assertEqual(len(self.records),18)
    def test_wrong_hash_blocks_runner(self):
        with self.assertRaises(DiagnosticFailure):self.invoke(self.bridge(lambda _:self.fail("runner reached"),"0"*64))
        self.assertFalse((self.work/JOURNAL_NAME).exists())
    def test_wrong_callback_blocks_runner(self):
        b=self.bridge(lambda _:self.fail("runner reached"))
        with self.assertRaises(DiagnosticFailure):b(self.work,self.models,cache_loader=lambda:None)
        self.assertFalse((self.work/JOURNAL_NAME).exists())
    def test_incomplete_stages(self):
        with self.assertRaises(DiagnosticFailure):self.invoke(self.bridge(lambda _:(lambda *a,**kw:None)))
    def test_failed_child(self):
        def factory(t):
            def run(*a,**kw):
                for name in ("request-validation","cache-validation","source-validation","cuda-preflight"):
                    with t.stage(name):pass
                with t.stage("inference"):t.run([sys.executable,"-c","raise SystemExit(4)"],3)
            return run
        with self.assertRaises(DiagnosticFailure):self.invoke(self.bridge(factory))
        self.assertEqual(self.records[-1]["outcome"],"nonzero-exit")
    def test_import_detail_bound_to_exact_request(self):
        def factory(t):
            def run(*a,**kw):
                for name in ("request-validation","cache-validation","source-validation","cuda-preflight"):
                    with t.stage(name):pass
                with t.stage("inference"):
                    t.run([sys.executable,"-c","raise ModuleNotFoundError(\"No module named 'ltx_kernels'\")"],3)
            return run
        with self.assertRaises(DiagnosticFailure):self.invoke(self.bridge(factory))
        rows=[json.loads(x) for x in (self.work/JOURNAL_NAME).read_text().splitlines()]
        self.assertEqual(rows,self.records)
        self.assertEqual(rows[-1]["importDetails"],[{"kind":"ModuleNotFoundError","category":"missing-module","dependency":"ltx_kernels","symbol":"unknown"}])
        self.assertEqual((self.work/"request.json").read_bytes(),self.raw)
        self.assertFalse((self.work/"synthetic-stages.jsonl").exists())
    def test_wrong_stage_order(self):
        def factory(t):
            def run(*a,**kw):
                with t.stage("cache-validation"):pass
            return run
        with self.assertRaises(DiagnosticFailure):self.invoke(self.bridge(factory))
        self.assertEqual(self.records,[])
    def test_absolute_deadline(self):
        tracker=DeadlineTracker(self.records.append,100.0)
        with patch("step117_attachment.time.monotonic",return_value=99.5):
            with self.assertRaises(DiagnosticFailure):tracker.run(["not-executed"],10)
    def test_source_hash_mismatch(self):
        for fn in (compile_benchmark_attachment,compile_runner_attachment):
            with self.assertRaises((DiagnosticFailure,ValueError)):fn(b"def execute(): pass")
if __name__=="__main__":unittest.main()
