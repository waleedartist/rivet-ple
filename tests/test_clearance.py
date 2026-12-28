import json
import unittest
from clearance import check_route


class ClearanceTest(unittest.TestCase):
    def run_check(self, path, boxes, r=1, gap=1):
        return json.loads(check_route(json.dumps(path), json.dumps(boxes), r, gap))

    def test_crosses_interior_though_endpoints_clear(self):
        result = self.run_check([[10,0,0],[-10,0,0]], [[[-1,-1,-1],[1,1,1]]])
        self.assertEqual(result["min_margin_mm"], -2)
        self.assertEqual(result["violations"], 1)

    def test_corner_and_touching(self):
        result = self.run_check([[0,0,0],[10,0,0]], [[[3,3,4],[5,7,8]]], 3, 2)
        self.assertEqual(result["min_margin_mm"], 0)
        self.assertTrue(result["meets_requested_clearance"])

    def test_bend_and_box_index(self):
        result = self.run_check([[0,0,0],[0,6,0],[0,6,9]],
                                [[[10,1,2],[11,3,5]], [[1,6,8],[2,7,9]]])
        self.assertEqual((result["segment_1based"],result["obstacle_1based"]),(2,2))
        self.assertEqual(result["length_mm"],15)
        self.assertEqual(result["min_margin_mm"],-1)

    def test_invalid_shapes(self):
        boxes = [[[2,2,2],[3,3,3]]]
        for path in ([[0,0,0],[1,1,0]], [[0,0,0],[0,0,0]], [[0,0,0],[0,float("nan"),0]]):
            with self.assertRaises(ValueError):
                self.run_check(path,boxes)
        for obstacles in ([], [[[3,2,2],[2,3,3]]]):
            with self.assertRaises(ValueError):
                self.run_check([[0,0,0],[0,1,0]],obstacles)
