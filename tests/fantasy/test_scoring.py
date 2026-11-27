import sys
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[2] / "scripts/fantasy"
sys.path.insert(0, str(SCRIPT_DIR))
from scoring import (  # noqa: E402
    calculate_batting_points, calculate_bowling_points,
    calculate_fielding_points, load_rules, score_match
)

ROOT = Path(__file__).resolve().parents[2]
RULES = load_rules(ROOT / "config/fantasy/ipl-provisional-rules.json")


class FantasyScoringTests(unittest.TestCase):
    def test_batting_milestones_stack_and_boundaries_score(self):
        points = calculate_batting_points(100, 8, 6, False, "", "BAT", RULES["points"]["batting"])
        self.assertEqual(sum(points.values()), 148)
        self.assertEqual(points["milestone_30"], 4)
        self.assertEqual(points["milestone_50"], 8)
        self.assertEqual(points["milestone_100"], 16)

    def test_duck_penalty_only_for_bat_wk_ar(self):
        batting = RULES["points"]["batting"]
        for role in ("BAT", "WK", "AR"):
            self.assertEqual(calculate_batting_points(0, 0, 0, True, "bowled", role, batting)["duck"], -2)
        self.assertNotIn("duck", calculate_batting_points(0, 0, 0, True, "bowled", "BOWL", batting))
        self.assertNotIn("duck", calculate_batting_points(0, 0, 0, True, "bowled", "UNKNOWN", batting))
        self.assertNotIn("duck", calculate_batting_points(0, 0, 0, False, "", "BAT", batting))

    def test_wicket_haul_bonuses_stack(self):
        points, _, _ = calculate_bowling_points(5, 2, 0, 30, 18, RULES["points"]["bowling"])
        self.assertEqual(points["wickets"], 125)
        self.assertEqual(points["lbw_bowled"], 16)
        self.assertEqual(points["haul_3"] + points["haul_4"] + points["haul_5"], 28)

    def test_economy_bands_and_minimum_overs(self):
        bowling = RULES["points"]["bowling"]
        cases = [
            (4.99, 12, 6), (5.00, 12, 4), (5.99, 12, 4),
            (6.00, 12, 2), (7.00, 12, 2), (7.01, 12, 0),
            (9.99, 12, 0), (10.00, 12, -2), (11.00, 12, -2),
            (11.01, 12, -4), (12.00, 12, -4), (12.01, 12, -6),
            (4.00, 6, 0)
        ]
        for rate, balls, expected in cases:
            with self.subTest(rate=rate, balls=balls):
                points, _, _ = calculate_bowling_points(0, 0, 0, rate * balls / 6, balls, bowling)
                self.assertEqual(points["economy"], expected)

    def test_three_catch_bonus_and_stumping(self):
        points = calculate_fielding_points(3, 1, RULES["points"]["fielding"])
        self.assertEqual(sum(points.values()), 8 * 3 + 4 + 12)

    def test_playing_xi_bonus_only_when_exactly_eleven_listed(self):
        for count, expected_bonus in ((11, 2), (12, 0)):
            players_a = [f"A{i}" for i in range(count)]
            players_b = [f"B{i}" for i in range(11)]
            people = {name: f"id{index:02d}" for index, name in enumerate(players_a + players_b)}
            match = {
                "info": {
                    "dates": ["2025-04-01"], "season": "2025", "venue": "Test Ground",
                    "teams": ["Team A", "Team B"],
                    "players": {"Team A": players_a, "Team B": players_b},
                    "registry": {"people": people}
                },
                "innings": []
            }
            rows, quality = score_match(match, {}, {}, RULES, "test-match")
            a_rows = [row for row in rows if row["team"] == "Team A"]
            self.assertTrue(all(row["playing_xi_points"] == expected_bonus for row in a_rows))
            self.assertEqual(bool(quality["unresolved_playing_xi_teams"]), count != 11)

    def test_match_scores_and_ignores_runout_points(self):
        players_a, players_b = [f"A{i}" for i in range(11)], [f"B{i}" for i in range(11)]
        people = {name: f"id{index:02d}" for index, name in enumerate(players_a + players_b)}
        match = {
            "info": {
                "dates": ["2025-04-01"], "season": "2025", "venue": "Test Ground",
                "teams": ["Team A", "Team B"],
                "players": {"Team A": players_a, "Team B": players_b},
                "registry": {"people": people}
            },
            "innings": [{
                "team": "Team A",
                "overs": [{"over": 0, "deliveries": [
                    {"batter": "A0", "bowler": "B0", "runs": {"batter": 4, "extras": 0, "total": 4}},
                    {"batter": "A0", "bowler": "B0", "runs": {"batter": 6, "extras": 0, "total": 6}},
                    {"batter": "A0", "bowler": "B0", "runs": {"batter": 0, "extras": 0, "total": 0},
                     "wickets": [{"kind": "caught", "player_out": "A0", "fielders": [{"name": "B1"}]}]},
                    {"batter": "A1", "bowler": "B0", "runs": {"batter": 0, "extras": 0, "total": 0},
                     "wickets": [{"kind": "bowled", "player_out": "A1"}]},
                    {"batter": "A2", "bowler": "B0", "runs": {"batter": 0, "extras": 0, "total": 0},
                     "wickets": [{"kind": "run out", "player_out": "A2", "fielders": [{"name": "B2"}]}]},
                    {"batter": "A3", "bowler": "B0", "runs": {"batter": 0, "extras": 0, "total": 0},
                     "wickets": [{"kind": "stumped", "player_out": "A3", "fielders": [{"name": "B3"}]}]}
                ]}]
            }]
        }
        roles = {
            people["A0"]: "BAT", people["A1"]: "BAT", people["A2"]: "BAT",
            people["B0"]: "BOWL", people["B1"]: "WK", people["B2"]: "WK", people["B3"]: "WK"
        }
        rows, _ = score_match(match, roles, {}, RULES, "scoring-test")
        by_name = {row["player_name"]: row for row in rows}
        self.assertEqual(by_name["A0"]["total_points"], 15)
        self.assertEqual(by_name["A1"]["total_points"], 0)
        self.assertEqual(by_name["A2"]["total_points"], 0)
        self.assertEqual(by_name["B0"]["wickets"], 3)
        self.assertEqual(by_name["B0"]["lbw_bowled_wickets"], 1)
        self.assertEqual(by_name["B1"]["fielding_points"], 8)
        self.assertEqual(by_name["B2"]["fielding_points"], 0)
        self.assertEqual(by_name["B3"]["fielding_points"], 12)


if __name__ == "__main__":
    unittest.main()
