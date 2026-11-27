import unittest

from aion.map_marker import project


class ProjectTest(unittest.TestCase):
    def test_matches_old_verteron_landmarks(self):
        # Landmarks antigos: (-78080,-132656)->(784,470) e (84820,-114556)->(1684,570) em 2560x1440.
        # Com o personagem no primeiro, o segundo deve cair 900 px à direita e 100 px abaixo.
        player = (-78080, -132656, 0)
        x, y, clamped = project((84820, -114556, 0), player, (2560, 1440), 181, margin=0)
        self.assertEqual((x - 1280, y - 720), (900, 100))
        self.assertFalse(clamped)

    def test_far_goal_is_clamped_toward_edge(self):
        x, y, clamped = project((10 ** 6, 0, 0), (0, 0, 0), (1920, 1080), 241, margin=150)
        self.assertTrue(clamped)
        self.assertEqual((x, y), (1920 - 150, 540))

    def test_scale_by_height(self):
        x, y, _ = project((2410, 0, 0), (0, 0, 0), (1920, 1080), 181 * 1440 / 1080, margin=0)
        self.assertEqual(x - 960, 10)


if __name__ == '__main__':
    unittest.main()
