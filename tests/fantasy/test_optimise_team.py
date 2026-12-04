import importlib.util
import unittest
from pathlib import Path

path = Path(__file__).resolve().parents[2] / "scripts/fantasy/optimise_team.py"
spec = importlib.util.spec_from_file_location("optimise_team", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class OptimiserTests(unittest.TestCase):
    def test_budget_roles_and_total_points_objective(self):
        players = [
            {"player_name":"High BAT","credits":10,"expected_points":80,"role":"BAT","team":"A"},
            {"player_name":"Value BAT","credits":7,"expected_points":65,"role":"BAT","team":"B"},
            {"player_name":"BOWL A","credits":8,"expected_points":50,"role":"BOWL","team":"A"},
            {"player_name":"BOWL B","credits":7,"expected_points":45,"role":"BOWL","team":"B"},
            {"player_name":"AR","credits":8,"expected_points":55,"role":"AR","team":"C"},
            {"player_name":"WK","credits":7,"expected_points":40,"role":"WK","team":"C"}]
        results, runs = module.optimise(players,32,4,{"BAT":1,"BOWL":1,"AR":1,"WK":1},2,3,10)
        self.assertEqual(results[0]["total_points"],220)
        self.assertLessEqual(results[0]["credits_spent"],32)
        self.assertEqual(len(results[0]["players"]),4)
        self.assertTrue(runs[0]["optimality_proven"])

    def test_points_per_credit_reported(self):
        players = [
            {"player_name":"BAT","credits":10,"expected_points":100,"role":"BAT","team":"A"},
            {"player_name":"BAT value","credits":5,"expected_points":60,"role":"BAT","team":"B"},
            {"player_name":"BOWL","credits":5,"expected_points":30,"role":"BOWL","team":"C"}]
        results, _ = module.optimise(players,15,2,{"BAT":1,"BOWL":1,"AR":0,"WK":0},7,2,10)
        self.assertEqual(results[0]["total_points"],130)
        self.assertAlmostEqual(results[0]["points_per_credit"],130/15)

    def test_infeasible_returns_empty(self):
        players=[{"player_name":"Only BAT","credits":7,"expected_points":20,"role":"BAT","team":"A"}]
        results,_=module.optimise(players,100,2,{"BAT":1,"BOWL":1,"AR":0,"WK":0},7,3,10)
        self.assertEqual(results,[])

if __name__ == "__main__":
    unittest.main()
