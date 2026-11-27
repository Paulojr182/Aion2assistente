import unittest
from aion.navigation3d import requires_flight


class FlightDecisionTests(unittest.TestCase):
    def test_food_on_slope_walks(self):
        # "food" contains "od": must never be treated as an aerial Od source.
        self.assertFalse(requires_flight('Food',(0,0,0),(1500,0,200),130))

    def test_within_vertical_reach_walks(self):
        self.assertFalse(requires_flight('Od',(0,0,0),(800,0,100),130))

    def test_od_out_of_reach_flies(self):
        self.assertTrue(requires_flight('Od',(0,0,0),(2000,0,200),130))

    def test_cliff_resource_flies(self):
        self.assertTrue(requires_flight('Gems',(0,0,0),(300,0,400),130))
        self.assertTrue(requires_flight('Gems',(0,0,0),(5000,0,600),130))


if __name__=='__main__':unittest.main()
