from decimal import Decimal as D
from unittest import TestCase
from reconcile import ceil_step, depth_takeoff, extension, grade_run, reconcile


class CostChecks(TestCase):
    def test_rounding(self):
        self.assertEqual(ceil_step("3000", 1000), 3000)
        self.assertEqual(ceil_step("3000.01", 1000), 4000)
        self.assertEqual(extension("3.5", 3), 11)

    def test_grade(self):
        self.assertEqual(grade_run("25.5", "24", "0.5"), 300)
        for pair in [(25,0), (27,2)]:
            with self.assertRaises(ValueError):
                grade_run(25, *pair)

    def test_depth_by_structure(self):
        values = depth_takeoff([("a",20,14), ("b","23.6",14)],8)
        self.assertEqual(values["a"][1],0)
        self.assertEqual(values["b"][1],D("1.6"))
        with self.assertRaises(ValueError):
            depth_takeoff([("a",20,14), ("a",20,14)],8)

    def test_replacement_and_addition(self):
        row = reconcile([("old",50,32),("add",0,25)],50,"204.25",[10,30],100)
        self.assertEqual(row["unrounded"],D("251.25"))
        self.assertEqual(row["bond"],300)
        self.assertEqual(row["change"],7)

    def test_reject_duplicate_or_missing_cost(self):
        for rows in [[("a",5,5),("a",5,5)],[("a",5,4)]]:
            with self.assertRaises(ValueError):
                reconcile(rows,10,100,[1],10)
