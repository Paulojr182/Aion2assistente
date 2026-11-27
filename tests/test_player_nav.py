import unittest
from aion.player_nav import lookahead_point, project, wrap


class PurePursuitTests(unittest.TestCase):
    PATH = [(0, 0, 0), (1000, 0, 0), (1000, 1000, 0)]

    def test_carrot_stays_on_route_line(self):
        carrot, seg, lateral = lookahead_point(self.PATH, (500, 50, 0), 300)
        self.assertEqual((round(carrot[0]), round(carrot[1])), (800, 0))
        self.assertEqual(lateral, 50)

    def test_carrot_goes_around_corner_instead_of_overshooting(self):
        carrot, _, _ = lookahead_point(self.PATH, (900, 0, 0), 300)
        self.assertEqual((round(carrot[0]), round(carrot[1])), (1000, 200))

    def test_carrot_clamped_to_last_point(self):
        carrot, _, _ = lookahead_point(self.PATH, (1000, 900, 0), 500, 1)
        self.assertEqual((round(carrot[0]), round(carrot[1])), (1000, 1000))

    def test_wrap_and_projection(self):
        self.assertEqual(wrap(190), -170)
        t, point, lateral = project((5, 5), (0, 0), (10, 0))
        self.assertEqual((t, point, lateral), (0.5, (5.0, 0.0), 5.0))


if __name__ == '__main__':
    unittest.main()
