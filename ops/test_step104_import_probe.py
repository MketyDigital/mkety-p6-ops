import json,types,unittest
from unittest.mock import patch
import step104_import_probe as p
class ProbeTests(unittest.TestCase):
    def test_import_success(self):
        self.assertEqual(p.probe(0,lambda _:types.SimpleNamespace())["status"],"passed")
    def test_known_missing_dependency(self):
        def fail(_):raise ModuleNotFoundError("private fixture path and secret",name="torchvision.ops")
        r=p.probe(0,fail);self.assertEqual(r["error"],{"kind":"ModuleNotFoundError","dependency":"torchvision"});self.assertNotIn("secret",json.dumps(r))
    def test_unknown_dependency_not_disclosed(self):
        def fail(_):raise ImportError("private text",name="private_identifier")
        self.assertEqual(p.probe(0,fail)["error"]["dependency"],"unknown")
    def test_lazy_symbol_failure(self):
        idx=next(i for i,(n,s) in enumerate(p.TARGETS) if n=="transformers" and s)
        r=p.probe(idx,lambda _:types.SimpleNamespace());self.assertEqual(r["symbolIndex"],0);self.assertEqual(r["error"]["kind"],"AttributeError")
    def test_invalid_target(self):
        for i in (-1,100,True):
            with self.assertRaises(ValueError):p.probe(i,lambda _:self.fail("loader reached"))
    def test_version_sanitized(self):
        with patch.object(p.md,"version",return_value="sensitive arbitrary text"):
            self.assertTrue(all(v=="unavailable" for v in p.metadata().values()))
    def test_missing_package_metadata(self):
        with patch.object(p.md,"version",side_effect=p.md.PackageNotFoundError):
            self.assertTrue(all(v=="not-found" for v in p.metadata().values()))
    def test_guard_rejects_gpu(self):
        with patch.object(p.os,"geteuid",return_value=10001),patch.dict(p.os.environ,{"CUDA_VISIBLE_DEVICES":"0"}):
            with self.assertRaises(RuntimeError):p.guard()
    def test_guard_rejects_model_path(self):
        with patch.object(p.os,"geteuid",return_value=10001),patch.dict(p.os.environ,{"CUDA_VISIBLE_DEVICES":"","HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1"}),patch.object(p.os.path,"ismount",return_value=True):
            with self.assertRaises(RuntimeError):p.guard()
if __name__=="__main__":unittest.main()
