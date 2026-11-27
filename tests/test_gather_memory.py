import tempfile
import unittest
from pathlib import Path

from aion.gather_memory import NodeMemory


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


class NodeMemoryTest(unittest.TestCase):
    def test_remember_rest_and_nearest(self):
        clock = Clock()
        m = NodeMemory(clock=clock)
        m.remember('map1', 'Gema', (0, 0, 0))
        m.remember('map1', 'Gema', (5000, 0, 0))
        m.remember('map1', 'Odyle', (100, 0, 0))
        self.assertEqual(m.count('map1'), 3)
        d, key, e = m.nearest_ready('map1', (0, 0, 0), names={'Gema'})
        self.assertEqual(e['pos'], [0, 0, 0])
        m.rest('map1', 'Gema', (10, 10, 0), 300)          # mesmo nó (agrupado a ~2 m)
        d, key, e = m.nearest_ready('map1', (0, 0, 0), names={'Gema'})
        self.assertEqual(e['pos'], [5000, 0, 0])
        clock.now += 301
        d, key, e = m.nearest_ready('map1', (0, 0, 0), names={'Gema'})
        self.assertEqual(e['pos'], [0, 0, 0])

    def test_radius_and_other_map(self):
        m = NodeMemory(clock=Clock())
        m.remember('map1', 'Gema', (90000, 0, 0))
        self.assertIsNone(m.nearest_ready('map1', (0, 0, 0), anchor=(0, 0, 0), radius=1000))
        self.assertIsNone(m.nearest_ready('map2', (0, 0, 0)))

    def test_persistence(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'nodes.json'
            m = NodeMemory(path, clock=Clock())
            m.remember('map1', 'Gema', (1, 2, 3))
            m.save(force=True)
            self.assertEqual(NodeMemory(path).count('map1'), 1)


if __name__ == '__main__':
    unittest.main()
