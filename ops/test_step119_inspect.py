import hashlib,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import step119_inspect as i
from step116_diagnostic import DiagnosticFailure
def line(stage,event,outcome="succeeded"):
    d={"stage":stage,"event":event}
    if event=="terminal":d.update(outcome=outcome,exit=0 if outcome=="succeeded" else 1,elapsedMs=10,classifications=[],retainedBytes=0,importDetails=[])
    return (json.dumps(d,separators=(",",":"))+"\n").encode()
class InspectTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.a=p/"approval";self.w=p/"work";self.a.mkdir();self.w.mkdir()
        approval={"schema":"mkety-ltx-synthetic-benchmark-v1","inventorySha256":i.MANIFEST,"attemptKey":i.ATTEMPT,"allowSyntheticA100":True}
        (self.a/"benchmark.json").write_text(json.dumps(approval,separators=(",",":")))
        self.raw=b"x"*510
        self.hash=hashlib.sha256(self.raw).hexdigest()
        self.afd=i.open_dir(self.a);self.wfd=i.open_dir(self.w)
    def tearDown(self):
        os.close(self.afd);os.close(self.wfd);self.tmp.cleanup()
    def inspect(self):
        with patch.object(i,"REQUEST_SHA",self.hash):return i.inspect(self.afd,self.wfd)
    def request(self):(self.w/"request.json").write_bytes(self.raw)
    def complete(self):
        self.request()
        (self.w/"synthetic-stages-v2.jsonl").write_bytes(b"".join(line(s,e) for s in i.ORDER for e in ("start","terminal")))
        data=b"\x00\x00\x00\x18ftypisom"+b"fixture"
        (self.w/"output.mp4").write_bytes(data)
        (self.w/"result.json").write_text(json.dumps({"attemptKey":i.ATTEMPT,"codeRevision":i.REVISION,"weightsManifestSha256":i.MANIFEST,"outputSha256":hashlib.sha256(data).hexdigest(),"durationMs":5000,"elapsedMs":500,"numFrames":121,"frameRate":24}))
    def test_empty(self):
        r=self.inspect();self.assertEqual(r["inventoryCount"],0);self.assertFalse(r["complete"])
    def test_request_only(self):
        self.request();r=self.inspect();self.assertEqual(r["files"]["request.json"]["sha256"],self.hash);self.assertFalse(r["complete"])
    def test_incomplete_stage(self):
        self.request();(self.w/"synthetic-stages-v2.jsonl").write_bytes(line("request-validation","start"))
        r=self.inspect();self.assertEqual(r["journal"]["active"],"request-validation");self.assertFalse(r["complete"])
    def test_failure_stage(self):
        self.request();(self.w/"synthetic-stages-v2.jsonl").write_bytes(line("request-validation","start")+line("request-validation","terminal","failed"))
        self.assertTrue(self.inspect()["journal"]["failed"])
    def test_versioned_import_detail(self):
        self.request()
        stages=i.ORDER[:5]
        data=b"".join(line(stage,event) for stage in stages[:-1] for event in ("start","terminal"))
        terminal=json.loads(line("inference","terminal","failed"))
        terminal["classifications"]=["import"]
        terminal["importDetails"]=[{"kind":"ModuleNotFoundError","category":"missing-module","dependency":"ltx_kernels","symbol":"unknown"}]
        (self.w/"synthetic-stages-v2.jsonl").write_bytes(data+line("inference","start")+json.dumps(terminal).encode()+b"\n")
        r=self.inspect()
        self.assertTrue(r["journal"]["failed"])
        self.assertEqual(r["journal"]["records"][-1]["importDetails"],terminal["importDetails"])
        self.assertFalse(r["complete"])
    def test_v1_journal_not_accepted(self):
        self.request()
        (self.w/"synthetic-stages.jsonl").write_bytes(line("request-validation","start"))
        r=self.inspect()
        self.assertEqual(r["unknownCount"],1)
        self.assertIsNone(r["journal"])
        self.assertFalse(r["complete"])
    def test_complete_hash_not_media_quality(self):
        self.complete();r=self.inspect();self.assertTrue(r["complete"]);self.assertTrue(r["outputVerified"])
    def test_tampered_output(self):
        self.complete();(self.w/"output.mp4").write_bytes(b"\x00\x00\x00\x18ftypisom"+"tampered".encode())
        with self.assertRaises(DiagnosticFailure):self.inspect()
    def test_wrong_request(self):
        (self.w/"request.json").write_bytes(b"y"*510)
        with self.assertRaises(DiagnosticFailure):self.inspect()
    def test_symlink(self):
        (self.w/"request.json").symlink_to("/dev/null")
        with self.assertRaises(OSError):self.inspect()
    def test_invalid_journal(self):
        self.request();(self.w/"synthetic-stages-v2.jsonl").write_bytes(line("inference","start"))
        with self.assertRaises(DiagnosticFailure):self.inspect()
    def test_unknown_name_not_emitted(self):
        (self.w/"private-fixture-filename").write_bytes(b"secret")
        r=self.inspect();self.assertEqual(r["unknownCount"],1);self.assertNotIn("private-fixture-filename",json.dumps(r))
    def test_partial_line(self):
        self.request();(self.w/"synthetic-stages-v2.jsonl").write_bytes(line("request-validation","start")+b'{"stage":')
        with self.assertRaises(DiagnosticFailure):self.inspect()
if __name__=="__main__":unittest.main()
