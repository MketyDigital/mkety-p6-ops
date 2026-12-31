import json,unittest
import step115_import_failure_detail as d
class DetailTests(unittest.TestCase):
    def one(self,s):return d.classify_tail(s.encode())[-1]
    def test_missing(self):
        self.assertEqual(self.one("ModuleNotFoundError: No module named 'ltx_kernels.ops'")["dependency"],"ltx_kernels")
    def test_symbol(self):
        r=self.one("ImportError: cannot import name 'Gemma4UnifiedProcessor' from 'transformers.models.gemma4_unified' (/private/fixture.py)")
        self.assertEqual((r["category"],r["dependency"],r["symbol"]),("missing-symbol","transformers","Gemma4UnifiedProcessor"))
        self.assertNotIn("private",json.dumps(r))
    def test_private_names(self):
        r=self.one("ImportError: cannot import name 'private_fixture' from 'private_module'")
        self.assertEqual((r["dependency"],r["symbol"]),("unknown","unknown"))
    def test_undefined_symbol(self):
        self.assertEqual(self.one("ImportError: /private/lib.so: undefined symbol: _fixture")["category"],"undefined-symbol")
    def test_library(self):
        self.assertEqual(self.one("OSError: /private/lib.so: cannot open shared object file: No such file or directory")["category"],"shared-library")
    def test_abi(self):
        self.assertEqual(self.one("ImportError: /private/lib.so: version GLIBCXX_3.4.29 not found")["category"],"abi-version")
    def test_circular(self):
        self.assertEqual(self.one("ImportError: cannot import name 'DistilledPipeline' from partially initialized module 'ltx_pipelines.distilled'")["category"],"circular-import")
    def test_ignore_prose(self):
        self.assertEqual(d.classify_tail(b"warning: optional ImportError in prior probe\nRuntimeError: unrelated failure"),[])
    def test_bound(self):
        with self.assertRaises(ValueError):d.classify_tail(b"x"*8193)
    def test_chain_dedup(self):
        raw=b"ModuleNotFoundError: No module named 'natten'\nImportError: cannot import name 'private' from 'torch'\nModuleNotFoundError: No module named 'natten'\n"
        self.assertEqual(len(d.classify_tail(raw)),2)
    def test_invalid_record(self):
        with self.assertRaises(ValueError):d.validate({"kind":"ImportError","category":"missing-module","dependency":"private","symbol":"unknown"})
if __name__=="__main__":unittest.main()
