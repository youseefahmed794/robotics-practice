import unittest
from motion_decision import decide_motion


class DistanceTests(unittest.TestCase):
    def test_cases(self):
        for value, expected in [(float('nan'), 'STOP'), (float('inf'), 'STOP'), (float('-inf'), 'STOP'), (-1, 'STOP'), (0, 'STOP'), (0.49, 'STOP'), (0.5, 'SLOW'), (0.99, 'SLOW'), (1, 'GO'), (2, 'GO')]:
            with self.subTest(value=value):
                self.assertEqual(decide_motion(value), expected)


if __name__ == '__main__':
    unittest.main()
