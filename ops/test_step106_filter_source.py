import ast,hashlib,unittest
from unittest.mock import patch
import step104_cpu_preview as p
import step90_gpu as g
class SourceTests(unittest.TestCase):
    def gpu(self,source):
        c={"image":g.IMAGE,"command":["python","-u","-c"],"args":[repr(source)]}
        return {"properties":{"template":{"containers":[c]}}},g.payload(c)
    def test_exact_source_bytes(self):
        source="import os\n\ndef restrict_local():\n    # Preserve exact spelling and indentation.\n    assert os.geteuid() == 10001\n    return ( 1 )\n\nprint('fixture')\n"
        gpu,digest=self.gpu(source)
        with patch.object(p,"GPU_SHA",digest),patch.object(p,"FILTER_SOURCE_SHA",hashlib.sha256(source.split("\n\n")[1].encode()).hexdigest()):
            self.assertEqual(p.isolate(gpu),source.split("\n\n")[1])
    def test_changed_payload_rejected(self):
        gpu,digest=self.gpu("def restrict_local():\n    return 1\n")
        other,_=self.gpu("def restrict_local():\n    return 2\n")
        with patch.object(p,"GPU_SHA",digest):
            with self.assertRaises(SystemExit):p.isolate(other)
    def test_duplicate_filter_rejected(self):
        gpu,digest=self.gpu("def restrict_local():\n    return 1\n\ndef restrict_local():\n    return 2\n")
        with patch.object(p,"GPU_SHA",digest):
            with self.assertRaises(SystemExit):p.isolate(gpu)
    def test_unapproved_dependency_rejected(self):
        gpu,digest=self.gpu("def restrict_local():\n    return unexpected_global()\n")
        with patch.object(p,"GPU_SHA",digest),patch.object(p,"FILTER_SOURCE_SHA",hashlib.sha256(b"def restrict_local():\n    return unexpected_global()").hexdigest()):
            with self.assertRaises(SystemExit):p.isolate(gpu)
if __name__=="__main__":unittest.main()
