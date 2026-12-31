import json
import hashlib
import sys
import unittest
import os
import signal
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from step116_diagnostic import DiagnosticFailure,run_bounded,TAIL_LIMIT,SyntheticJournal,JOURNAL_NAME,StageTracker
class Tests(unittest.TestCase):
    def run_case(self,program,seconds=3,stage="inference"):
        records=[]
        try:run_bounded([sys.executable,"-c",program],seconds,stage,records.append)
        except DiagnosticFailure:pass
        self.assertEqual(len(records),2)
        self.assertEqual(records[0],{"stage":stage,"event":"start"})
        self.assertEqual(records[-1]["event"],"terminal")
        self.assertLessEqual(records[-1]["retainedBytes"],TAIL_LIMIT)
        self.assertNotIn("private-fixture-text",json.dumps(records))
        return records[-1]
    def test_details_persisted_in_v2(self):
        with tempfile.TemporaryDirectory() as tmp:
            fd=os.open(tmp,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with SyntheticJournal(fd) as journal:
                    tracker=StageTracker(journal)
                    with self.assertRaises(DiagnosticFailure):
                        with tracker.stage("inference"):
                            tracker.run([sys.executable,"-c","raise ImportError(\"cannot import name 'Gemma4UnifiedProcessor' from 'transformers' (/private/fixture.py)\")"],3)
                rows=[json.loads(x) for x in (Path(tmp)/JOURNAL_NAME).read_text().splitlines()]
                self.assertEqual(JOURNAL_NAME,"synthetic-stages-v2.jsonl")
                self.assertEqual(rows[-1]["importDetails"],[{"kind":"ImportError","category":"missing-symbol","dependency":"transformers","symbol":"Gemma4UnifiedProcessor"}])
                self.assertNotIn("private",json.dumps(rows))
                from step94_diagnostic import validate_record as v1_validate,DiagnosticFailure as V1Failure
                with self.assertRaises(V1Failure):v1_validate(rows[-1])
            finally:os.close(fd)
    def test_success(self):
        r=self.run_case("print('private-fixture-text')")
        self.assertEqual(r["outcome"],"succeeded")
        self.assertEqual(r["exit"],0)
    def test_failure(self):
        r=self.run_case("import sys; print('CUDA out of memory private-fixture-text',file=sys.stderr); sys.exit(1)")
        self.assertEqual(r["outcome"],"nonzero-exit")
        self.assertEqual(r["exit"],1)
        self.assertIn("gpu-memory",r["classifications"])
    def test_large_output(self):
        r=self.run_case("import sys; print('ImportError private-fixture-text'); print('a'*2000000); sys.exit(2)")
        self.assertEqual(r["outcome"],"nonzero-exit")
        self.assertIn("import",r["classifications"])
        self.assertEqual(r["retainedBytes"],TAIL_LIMIT)
    def test_timeout(self):
        r=self.run_case("import time; time.sleep(20)",1)
        self.assertEqual(r["outcome"],"timeout")
        self.assertLess(r["elapsedMs"],4500)
    def test_encode(self):
        r=self.run_case("print('ok')",stage="encode")
        self.assertEqual(r["outcome"],"succeeded")
    def test_reject_invalid_bound_or_stage(self):
        for seconds,stage in [(481,"inference"),(0,"inference"),(1,"arbitrary")]:
            with self.assertRaises(DiagnosticFailure):run_bounded([sys.executable,"-c","raise Exception()"],seconds,stage)
    def test_descendant_holding_pipe(self):
        # Parent exits but child inherits its pipe; timeout must kill the group.
        with tempfile.TemporaryDirectory() as tmp:
            sentinel=str(Path(tmp)/"unexpected")
            child="import time; from pathlib import Path; time.sleep(1.6); Path("+repr(sentinel)+").touch()"
            prog="import subprocess,sys; subprocess.Popen([sys.executable,'-c',"+repr(child)+"])"
            r=self.run_case(prog,1)
            self.assertEqual(r["outcome"],"timeout")
            time.sleep(0.9)
            self.assertFalse(Path(sentinel).exists())
    def test_sigterm_restore(self):
        before=signal.getsignal(signal.SIGTERM)
        prog="import os,signal,time; os.kill(os.getppid(),signal.SIGTERM); time.sleep(20)"
        r=self.run_case(prog,3)
        self.assertEqual(r["outcome"],"terminated")
        self.assertEqual(signal.getsignal(signal.SIGTERM),before)
    def test_missing_executable(self):
        records=[]
        with self.assertRaises(DiagnosticFailure):
            run_bounded(["/nonexistent/mkety-test"],1,"inference",records.append)
        self.assertEqual(records[-1]["outcome"],"subprocess-error")
    def test_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            fd=os.open(tmp,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with SyntheticJournal(fd) as journal:
                    run_bounded([sys.executable,"-c","print('private-fixture-text')"],3,"inference",journal)
                    with self.assertRaises(DiagnosticFailure):journal({"stage":"inference","event":"start"})
                raw=(Path(tmp)/JOURNAL_NAME).read_text()
                self.assertNotIn("private-fixture-text",raw)
                rows=[json.loads(x) for x in raw.splitlines()]
                self.assertEqual(len(rows),2)
                self.assertEqual(rows[-1]["outcome"],"succeeded")
                with self.assertRaises(DiagnosticFailure):SyntheticJournal(fd)
            finally:os.close(fd)
    def test_journal_rejects_raw_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            fd=os.open(tmp,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with SyntheticJournal(fd) as journal:
                    with self.assertRaises(DiagnosticFailure):journal({"stage":"inference","event":"start","raw":"private-fixture-text"})
                    self.assertEqual((Path(tmp)/JOURNAL_NAME).stat().st_size,0)
            finally:os.close(fd)
    def test_journal_existing_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            fd=os.open(tmp,os.O_RDONLY|os.O_DIRECTORY)
            try:
                (Path(tmp)/JOURNAL_NAME).symlink_to("/dev/null")
                with self.assertRaises(DiagnosticFailure):SyntheticJournal(fd)
            finally:os.close(fd)
    def test_journal_failure_blocks_next_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            fd=os.open(tmp,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with SyntheticJournal(fd) as journal:
                    with self.assertRaises(DiagnosticFailure):run_bounded([sys.executable,"-c","raise SystemExit(2)"],3,"inference",journal)
                    with self.assertRaises(DiagnosticFailure):journal({"stage":"encode","event":"start"})
                self.assertEqual(len((Path(tmp)/JOURNAL_NAME).read_text().splitlines()),2)
            finally:os.close(fd)
    def test_journal_io_failure_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            fd=os.open(tmp,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with SyntheticJournal(fd) as journal:
                    with patch("step116_diagnostic.os.fsync",side_effect=OSError):
                        with self.assertRaises(OSError):journal({"stage":"inference","event":"start"})
                    with self.assertRaises(DiagnosticFailure):journal({"stage":"encode","event":"start"})
            finally:os.close(fd)
    def test_journal_bound_to_preexisting_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw=b'{"fixture":"private-fixture-text"}'
            (Path(tmp)/"request.json").write_bytes(raw)
            fd=os.open(tmp,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with self.assertRaises(DiagnosticFailure):SyntheticJournal(fd,request_sha256="0"*64)
                self.assertFalse((Path(tmp)/JOURNAL_NAME).exists())
                with SyntheticJournal(fd,request_sha256=hashlib.sha256(raw).hexdigest()) as journal:
                    tracker=StageTracker(journal)
                    with tracker.stage("request-validation"):pass
                    with tracker.stage("inference"):tracker.run([sys.executable,"-c","print('private-fixture-text')"],3)
                self.assertEqual((Path(tmp)/"request.json").read_bytes(),raw)
                self.assertNotIn("private-fixture-text",(Path(tmp)/JOURNAL_NAME).read_text())
            finally:os.close(fd)
    def test_request_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/"request.json").symlink_to("/dev/null")
            fd=os.open(tmp,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with self.assertRaises(OSError):SyntheticJournal(fd,request_sha256="0"*64)
                self.assertFalse((Path(tmp)/JOURNAL_NAME).exists())
            finally:os.close(fd)
    def test_stage_tracker_success_and_failure(self):
        records=[];tracker=StageTracker(records.append)
        with tracker.stage("inference"):tracker.run([sys.executable,"-c","print('ok')"],3)
        self.assertEqual(len(records),2)
        self.assertEqual(records[-1]["outcome"],"succeeded")
        with self.assertRaises(DiagnosticFailure):
            with tracker.stage("encode"):tracker.run([sys.executable,"-c","raise SystemExit(2)"],3)
        self.assertEqual(len(records),4)
        self.assertEqual(records[-1]["outcome"],"nonzero-exit")
        self.assertEqual(records[-1]["exit"],2)
    def test_stage_tracker_validation_exception_preserved(self):
        records=[];tracker=StageTracker(records.append)
        with self.assertRaisesRegex(ValueError,"private-fixture-text"):
            with tracker.stage("cache-validation"):raise ValueError("private-fixture-text")
        self.assertEqual(records[-1]["outcome"],"failed")
        self.assertNotIn("private-fixture-text",json.dumps(records))
    def test_stage_tracker_encode_postprocessing_failure(self):
        records=[];tracker=StageTracker(records.append)
        with self.assertRaises(OSError):
            with tracker.stage("encode"):
                tracker.run([sys.executable,"-c","print('ok')"],3)
                raise OSError("private-fixture-text")
        self.assertEqual(records[-1]["outcome"],"failed")
        self.assertEqual(records[-1]["exit"],0)
        self.assertNotIn("private-fixture-text",json.dumps(records))
    def test_stage_tracker_rejects_missing_or_out_of_stage_child(self):
        records=[];tracker=StageTracker(records.append)
        with self.assertRaises(DiagnosticFailure):tracker.run([sys.executable,"-c","print('ok')"],3)
        self.assertEqual(records,[])
        with self.assertRaises(DiagnosticFailure):
            with tracker.stage("inference"):pass
        self.assertEqual(records[-1]["outcome"],"failed")
if __name__=="__main__":unittest.main()
