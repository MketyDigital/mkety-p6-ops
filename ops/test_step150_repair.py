import unittest
from types import SimpleNamespace
from importlib.metadata import PackageNotFoundError
from packaging.specifiers import SpecifierSet
import step149_requests_repair as r
import step150_repair_inventory as i
class Tests(unittest.TestCase):
    def test_compatible_closure(self):
        versions={"charset-normalizer":"3.4.2","idna":"3.10","urllib3":"2.5.0","certifi":"2025.8.3"}
        rules={k:SpecifierSet(v) for k,v in r.EXPECTED.items()}
        self.assertEqual(set(r.closure(rules,lambda k:SimpleNamespace(version=versions[k])).values()),{"compatible"})
    def test_incompatible_and_missing(self):
        def dist(name):
            if name=="urllib3":return SimpleNamespace(version="3.0.0")
            raise PackageNotFoundError(name)
        self.assertEqual(r.closure({"urllib3":SpecifierSet("<3"),"idna":SpecifierSet("<4")},dist),{"idna":"missing","urllib3":"incompatible"})
    def test_inventory_delta(self):
        i.verify({"torch":"2.13.0"},{"torch":"2.13.0","requests":r.VERSION})
    def test_upgrade_blocked(self):
        with self.assertRaises(ValueError):i.verify({"torch":"2.13.0"},{"torch":"2.14.0","requests":r.VERSION})
    def test_extra_package_blocked(self):
        with self.assertRaises(ValueError):i.verify({},{"requests":r.VERSION,"other":"1"})
    def test_existing_requests_blocked(self):
        with self.assertRaises(ValueError):i.verify({"requests":"1"},{"requests":r.VERSION})
    def test_removal_blocked(self):
        with self.assertRaises(ValueError):i.verify({"idna":"3.10"},{"requests":r.VERSION})
    def test_duplicate_inventory_blocked(self):
        d=SimpleNamespace(metadata={"Name":"fixture"},version="1")
        with self.assertRaises(ValueError):i.inventory(lambda:[d,d])
if __name__=="__main__":unittest.main()
