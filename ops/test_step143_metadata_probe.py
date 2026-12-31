import unittest
import importlib.metadata as md
from types import SimpleNamespace
from unittest.mock import patch
import step143_metadata_probe as p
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
if __name__=="__main__":unittest.main()
