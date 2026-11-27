import sys
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[2] / "scripts/fantasy"
sys.path.insert(0, str(SCRIPT_DIR))
from backtest_baseline import build_predictions  # noqa: E402


class BacktestLeakageTests(unittest.TestCase):
    def test_prediction_uses_only_strictly_earlier_dates(self):
        rows = [
            {"match_id": "1", "match_date": "2025-04-01", "season": "2025", "player_id": "p1", "player_name": "Player", "total_points": 10},
            {"match_id": "2", "match_date": "2025-04-02", "season": "2025", "player_id": "p1", "player_name": "Player", "total_points": 20},
            {"match_id": "3", "match_date": "2025-04-03", "season": "2025", "player_id": "p1", "player_name": "Player", "total_points": 30},
            {"match_id": "4", "match_date": "2025-04-04", "season": "2025", "player_id": "p1", "player_name": "Player", "total_points": 100}
        ]
        predictions = build_predictions(rows, min_history=3, recent_weight=0.30)
        self.assertEqual(len(predictions), 1)
        self.assertEqual(predictions[0]["career_average_prediction"], 20.0)
        self.assertEqual(predictions[0]["last5_average_prediction"], 20.0)
        self.assertEqual(predictions[0]["weighted_prediction"], 20.0)
        self.assertEqual(predictions[0]["actual_points"], 100.0)

    def test_same_day_results_do_not_leak_into_later_same_day_prediction(self):
        rows = [
            {"match_id": "1", "match_date": "2025-04-01", "season": "2025", "player_id": "p1", "player_name": "Player", "total_points": 10},
            {"match_id": "2", "match_date": "2025-04-02", "season": "2025", "player_id": "p1", "player_name": "Player", "total_points": 100},
            {"match_id": "3", "match_date": "2025-04-02", "season": "2025", "player_id": "p1", "player_name": "Player", "total_points": 200}
        ]
        predictions = build_predictions(rows, min_history=1, recent_weight=0.30)
        same_day = [row for row in predictions if row["match_date"] == "2025-04-02"]
        self.assertEqual(len(same_day), 2)
        self.assertEqual([row["career_average_prediction"] for row in same_day], [10.0, 10.0])


if __name__ == "__main__":
    unittest.main()
