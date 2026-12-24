import unittest
from pose import local_scale

class TestLocalScale(unittest.TestCase):
    def test_local_scale(self):
        self.assertEqual(local_scale([[1],[1],[1]],0,1), 1)
        self.assertIsNone(local_scale([[1],[],[1,1]],1,1))
        self.assertIsNone(local_scale([[2,2,2]],0,1))
        self.assertIsNone(local_scale([[1,1.2,0.8]],0,1))

if __name__ == '__main__':
    unittest.main()
