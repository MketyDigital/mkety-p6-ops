import json
import sys
import unittest
from step94_diagnostic import DiagnosticFailure,run_bounded,TAIL_LIMIT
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
if __name__=="__main__":unittest.main()
