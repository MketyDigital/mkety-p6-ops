import unittest
import importlib.metadata as md
from types import SimpleNamespace
from unittest.mock import patch
import step144_marking_probe as p
class Tests(unittest.TestCase):
    def run_fixture(self,rows,modules=()):
        def dist(name):
            if name not in rows:raise md.PackageNotFoundError(name)
            version,reqs=rows[name];return SimpleNamespace(version=version,requires=reqs)
        return p.audit(dist,lambda name:object() if name in modules else None)
    def test_known_missing(self):
        r=self.run_fixture({"torch":("2.13.0",["tqdm>=4"])})
        self.assertIn({"parent":"torch","dependency":"tqdm","status":"missing"},r["issues"])
    def test_unknown_redacted(self):
        r=self.run_fixture({"torch":("2.13.0",["private-fixture==1"])})
        self.assertEqual(r["unknownIssueCount"],1);self.assertNotIn("private-fixture",str(r))
    def test_extra_not_required(self):
        r=self.run_fixture({"torch":("2.13.0",["omegaconf; extra == 'test'"])})
        self.assertEqual(r["issues"],[])
    def test_transitive(self):
        r=self.run_fixture({"transformers":("5.14.1",["huggingface-hub>=1"]), "huggingface-hub":("1.33",["filelock>=3"]), "filelock":("2",[])})
        self.assertIn({"parent":"huggingface-hub","dependency":"filelock","status":"version-mismatch"},r["issues"])
    def test_cycles(self):
        r=self.run_fixture({"torch":("2",["numpy"]), "numpy":("2",["torch"])})
        self.assertEqual(r["issues"],[])
    def test_optional_module_presence(self):
        r=self.run_fixture({},("tqdm",))
        self.assertEqual(r["modules"]["tqdm"],"present")
        self.assertEqual(r["modules"]["mps_sdpa"],"absent")
        self.assertEqual(r["issues"],[])
    def test_bounds(self):
        with self.assertRaises(RuntimeError):self.run_fixture({"torch":("2",["tqdm"]*251)})
    def test_exact_marker_symbol(self):
        r=p.probe_one(0,lambda _:SimpleNamespace(AudioSealMarker=object()))
        self.assertTrue(p.valid_record(r,0));self.assertEqual(r["status"],"passed")
    def test_wrapped_missing_module(self):
        def loader(_):
            try:raise ModuleNotFoundError("private path",name="decord")
            except ModuleNotFoundError as exc:raise ImportError("private wrapper") from exc
        r=p.probe_one(1,loader)
        self.assertTrue(p.valid_record(r,1))
        self.assertEqual(r["chain"],[{"kind":"ImportError","dependency":"unknown"},{"kind":"ModuleNotFoundError","dependency":"decord"}])
        self.assertNotIn("private",str(r))
    def test_unknown_root_redacted(self):
        def loader(_):raise ModuleNotFoundError("private fixture",name="private_fixture")
        r=p.probe_one(2,loader)
        self.assertTrue(p.valid_record(r,2));self.assertEqual(r["chain"][0]["dependency"],"unknown")
    def test_invalid_record(self):
        self.assertFalse(p.valid_record({"target":1,"status":"failed","chain":[{"kind":[],"dependency":"decord"}]},1))
        self.assertFalse(p.valid_record({"target":1,"status":"passed","chain":[{"kind":"ImportError","dependency":"unknown"}]},1))
    def test_child_envelope(self):
        r=p.bounded_probe(0,"print('{\"target\":0,\"status\":\"passed\",\"chain\":[]}')")
        self.assertEqual(r,{"target":0,"status":"passed","chain":[]})
    def test_child_overflow(self):
        self.assertEqual(p.bounded_probe(0,"print('x'*4096)")["status"],"invalid")
    def test_child_nonzero(self):
        self.assertEqual(p.bounded_probe(0,"raise SystemExit(1)")["status"],"process-failed")
if __name__=="__main__":unittest.main()

