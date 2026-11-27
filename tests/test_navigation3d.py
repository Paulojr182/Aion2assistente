import copy
import math
import unittest
from aion.navigation3d import approach_3d,plan_gather_approach


class ApproachTests(unittest.TestCase):
    def test_vertical_approach_stops_in_sphere_with_bounded_segments(self):
        route=approach_3d((0,0,0),(0,0,1000),130)
        self.assertTrue(route.requires_vertical_control)
        self.assertEqual(route.direction,(0,0,1))
        self.assertAlmostEqual(math.dist(route.waypoints[-1],(0,0,1000)),104)
        points=((0,0,0),)+route.waypoints
        self.assertTrue(all(math.dist(a,b)<=200.000001 for a,b in zip(points,points[1:])))
        self.assertFalse(route.executable)
        self.assertFalse(route.obstacle_clearance_verified)

    def test_already_in_range_including_same_position_does_not_move(self):
        for target in ((0,0,0),(130,0,0),(0,0,129)):
            self.assertEqual(approach_3d((0,0,0),target,130).waypoints,())

    def test_diagonal_direction_uses_all_three_dimensions(self):
        route=approach_3d((10,20,30),(1010,1020,1030),130)
        self.assertAlmostEqual(math.hypot(*route.direction),1)
        self.assertAlmostEqual(math.dist(route.waypoints[-1],(1010,1020,1030)),104)

    def test_invalid_geometry_and_unbounded_routes_are_rejected(self):
        for start,target,radius in (((True,0,0),(1,2,3),130),
            ((0,0,0),(float('nan'),0,0),130),((0,0,0),(100001,0,0),130),
            ((0,0,0),(1,2,3),0),((0,0,0),(1,2,3),True)):
            with self.subTest(target=target),self.assertRaises(ValueError):approach_3d(start,target,radius)


class SavedReportTests(unittest.TestCase):
    def setUp(self):
        def position(x):return {'position_observed':True,'units':'engine_units',
            'position':[x,0,0],'world':{'address':100,'index':2,'serial':3}}
        self.report={'session':'old','player_present':True,'player_position':position(0),
            'targets':[{'identity':[4,5],'mastery_requirement_met':True,
                        'position':position(500),'interaction_range_engine_units':130}]}

    def test_report_geometry_is_recomputed(self):
        self.report['targets'][0]['distance_engine_units']=1
        identity,route=plan_gather_approach(self.report)
        self.assertEqual(identity,(4,5));self.assertEqual(route.distance,500)

    def test_world_mismatch_unknown_mastery_and_duplicates_are_rejected(self):
        for kind in ('world','mastery','duplicate'):
            report=copy.deepcopy(self.report);target=report['targets'][0]
            if kind=='world':target['position']['world']['serial']=99
            elif kind=='mastery':target['mastery_requirement_met']=None
            else:report['targets'].append(copy.deepcopy(target))
            with self.subTest(kind=kind),self.assertRaises(ValueError):plan_gather_approach(report)
