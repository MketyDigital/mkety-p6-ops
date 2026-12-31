import os,stat,types,unittest
import step109_mount_guard as g
def row(path,mode="ro"):
    return "30 20 0:42 / "+path+" "+mode+" - cifs fixture ro"
class GuardTests(unittest.TestCase):
    def check(self,rows=(),paths=(),mode=stat.S_IFDIR,flags=os.ST_RDONLY):
        return g.validate(rows,lambda p:p in paths,lambda p:types.SimpleNamespace(st_mode=mode),lambda p:flags)
    def test_absent(self):self.assertEqual(self.check(),"absent")
    def test_ro_model(self):self.assertEqual(self.check([row("/models")],["/models"]),"inherited-readonly")
    def test_rw_model(self):
        with self.assertRaises(RuntimeError):self.check([row("/models","rw")],["/models"])
    def test_statvfs_rw(self):
        with self.assertRaises(RuntimeError):self.check([row("/models")],["/models"],flags=0)
    def test_attempt(self):
        with self.assertRaises(RuntimeError):self.check([row("/models")],["/models","/work"])
    def test_nested(self):
        with self.assertRaises(RuntimeError):self.check([row("/models"),row("/models/other")],["/models"])
    def test_symlink(self):
        with self.assertRaises(RuntimeError):self.check([row("/models")],["/models"],mode=stat.S_IFLNK)
    def test_unmounted_path(self):
        with self.assertRaises(RuntimeError):self.check([],["/models"])
    def test_duplicate(self):
        with self.assertRaises(RuntimeError):self.check([row("/models"),row("/models")],["/models"])
    def test_escaped_nested(self):
        with self.assertRaises(RuntimeError):self.check([row("/models"),row(r"/models/a\040b")],["/models"])
if __name__=="__main__":unittest.main()
