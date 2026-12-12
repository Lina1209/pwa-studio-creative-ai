import unittest
from app.services.mem0_adapter import Mem0OssAdapter

class Mem0AdapterRemovalTests(unittest.TestCase):
    def test_direct_adapter_is_hard_disabled(self):
        with self.assertRaisesRegex(RuntimeError, "Direct Mem0 OSS access is disabled"):
            Mem0OssAdapter(object())

if __name__ == "__main__":
    unittest.main()
