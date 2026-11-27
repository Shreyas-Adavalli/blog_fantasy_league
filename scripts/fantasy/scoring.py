"""Provisional IPL fantasy scoring for Cricsheet JSON match files.

Missing player roles and ambiguous playing-XI membership are deliberately not guessed.
"""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

CREDITED_WICKET_KINDS = {"bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket"}


def normalise_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower())


def load_rules(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_roles(path: str | Path | None) -> tuple[dict[str, str], dict[str, str]]:
    by_id: dict[str, str] = {}
    by_name: dict[str, str] = {}
    if not path or not Path(path).exists():
        return by_id, by_name
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            role = (row.get("role") or "").strip().upper()
            if role not in {"BAT", "BOWL", "AR", "WK"}:
                continue
            pid = (row.get("person_id") or "").strip()
            name = (row.get("player_name") or "").strip()
            if pid:
                by_id[pid] = role
            if name:
                by_name[normalise_name(name)] = role
    return by_id, by_name


def _person_id(registry: dict[str, str], name: str) -> str:
    return registry.get(name) or f"name:{normalise_name(name)}"


def _ensure_player(players, name, registry, team=""):
    pid = _person_id(registry, name)
    if pid not in players:
        players[pid] = {
            "player_id": pid, "player_name": name, "aliases": set(), "team": team,
            "batting_runs": 0, "balls_faced": 0, "fours": 0, "sixes": 0,
            "dismissed": False, "dismissal_kind": "", "wickets": 0,
            "lbw_bowled_wickets": 0, "legal_balls_bowled": 0, "runs_conceded": 0,
            "maidens": 0, "catches": 0, "stumpings": 0, "role": "UNKNOWN"
        }
    player = players[pid]
    player["aliases"].add(name)
    if not player["team"] and team:
        player["team"] = team
    return player


def _economy_points(economy, legal_balls, bowling_rules):
    if legal_balls < int(bowling_rules.get("economy_min_legal_balls", 12)):
        return 0, None
    rounded = float(Decimal(str(economy)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    for band in bowling_rules.get("economy_bands", []):
        low, high = band.get("min"), band.get("max")
        low_ok = low is None or (rounded >= low if band.get("min_inclusive", True) else rounded > low)
        high_ok = high is None or (rounded <= high if band.get("max_inclusive", True) else rounded < high)
        if low_ok and high_ok:
            return int(band["points"]), rounded
    return 0, rounded


def calculate_batting_points(runs, fours, sixes, dismissed, dismissal_kind, role, batting_rules):
    points = {
        "runs": runs * int(batting_rules["run"]),
        "fours": fours * int(batting_rules["four_bonus"]),
        "sixes": sixes * int(batting_rules["six_bonus"])
    }
    for milestone in batting_rules.get("milestones", []):
        if runs >= int(milestone["runs"]):
            points[f"milestone_{milestone['runs']}"] = int(milestone["points"])
    if runs == 0 and dismissed and dismissal_kind != "retired hurt" and role in batting_rules.get("duck_penalty_roles", []):
        points["duck"] = int(batting_rules["duck_penalty"])
    return points


def calculate_bowling_points(wickets, lbw_bowled_wickets, maidens, runs_conceded, legal_balls, bowling_rules):
    overs = legal_balls / 6
    economy = runs_conceded / overs if overs else None
    economy_pts, rounded_economy = _economy_points(economy, legal_balls, bowling_rules) if economy is not None else (0, None)
    points = {
        "wickets": wickets * int(bowling_rules["wicket"]),
        "lbw_bowled": lbw_bowled_wickets * int(bowling_rules["lbw_or_bowled_bonus"]),
        "maidens": maidens * int(bowling_rules["maiden_over"]),
        "economy": economy_pts
    }
    for milestone in bowling_rules.get("wicket_haul_milestones", []):
        if wickets >= int(milestone["wickets"]):
            points[f"haul_{milestone['wickets']}"] = int(milestone["points"])
    return points, economy, rounded_economy


def calculate_fielding_points(catches, stumpings, fielding_rules):
    points = {
        "catches": catches * int(fielding_rules["catch"]),
        "stumpings": stumpings * int(fielding_rules["stumping"])
    }
    if catches >= 3:
        points["three_catch_bonus"] = int(fielding_rules["three_catches_bonus"])
    return points


def score_match(match, roles_by_id=None, roles_by_name=None, rules=None, match_id=""):
    """Score one Cricsheet match and return player rows plus data-quality metadata."""
    roles_by_id, roles_by_name = roles_by_id or {}, roles_by_name or {}
    if rules is None:
        rules = load_rules(Path(__file__).resolve().parents[2] / "config/fantasy/ipl-provisional-rules.json")
    info = match.get("info", {})
    registry = info.get("registry", {}).get("people", {}) or {}
    dates = info.get("dates", [])
    match_date = str(dates[0]) if dates else ""
    season = str(info.get("season", match_date[:4] if match_date else ""))
    venue, teams = info.get("venue", ""), info.get("teams", [])
    match_number = (info.get("event") or {}).get("match_number", "")
    players, lineup_counts, lineup_resolved = {}, {}, {}
    appearance_points = int(rules["points"].get("playing_xi", 2))

    for team, names in (info.get("players", {}) or {}).items():
        lineup_counts[team] = len(names)
        lineup_resolved[team] = len(names) == 11
        for name in names:
            player = _ensure_player(players, name, registry, team)
            role = roles_by_id.get(player["player_id"]) or roles_by_name.get(normalise_name(name))
            if role:
                player["role"] = role

    over_totals = defaultdict(lambda: {"legal": 0, "conceded": 0})
    for innings_index, innings in enumerate(match.get("innings", [])):
        batting_team = innings.get("team", "")
        bowling_team = next((team for team in teams if team != batting_team), "")
        for over in innings.get("overs", []):
            over_number = int(over.get("over", 0))
            for delivery in over.get("deliveries", []):
                batter_name, bowler_name = delivery.get("batter", ""), delivery.get("bowler", "")
                batter = _ensure_player(players, batter_name, registry, batting_team)
                bowler = _ensure_player(players, bowler_name, registry, bowling_team)
                for player, name in ((batter, batter_name), (bowler, bowler_name)):
                    role = roles_by_id.get(player["player_id"]) or roles_by_name.get(normalise_name(name))
                    if role:
                        player["role"] = role

                runs, extras = delivery.get("runs", {}) or {}, delivery.get("extras", {}) or {}
                batter_runs = int(runs.get("batter", 0) or 0)
                batter["batting_runs"] += batter_runs
                if not extras.get("wides"):
                    batter["balls_faced"] += 1
                if batter_runs == 4:
                    batter["fours"] += 1
                elif batter_runs == 6:
                    batter["sixes"] += 1

                illegal = bool(extras.get("wides") or extras.get("noballs"))
                conceded = batter_runs + int(extras.get("wides", 0) or 0) + int(extras.get("noballs", 0) or 0)
                bowler["runs_conceded"] += conceded
                over_key = (innings_index, over_number, bowler["player_id"])
                over_totals[over_key]["conceded"] += conceded
                if not illegal:
                    bowler["legal_balls_bowled"] += 1
                    over_totals[over_key]["legal"] += 1

                for wicket in delivery.get("wickets", []) or []:
                    kind = str(wicket.get("kind", "")).lower()
                    out_name = wicket.get("player_out", "")
                    if out_name:
                        out_player = _ensure_player(players, out_name, registry, batting_team)
                        out_player["dismissed"], out_player["dismissal_kind"] = True, kind
                    credited = set(rules["points"]["bowling"].get("credited_wicket_kinds", CREDITED_WICKET_KINDS))
                    if kind in credited:
                        bowler["wickets"] += 1
                        if kind in {"lbw", "bowled"}:
                            bowler["lbw_bowled_wickets"] += 1
                    if kind == "caught":
                        for fielder in wicket.get("fielders", []) or []:
                            fielder_name = fielder.get("name", "") if isinstance(fielder, dict) else str(fielder)
                            if fielder_name:
                                _ensure_player(players, fielder_name, registry, bowling_team)["catches"] += 1
                    elif kind == "caught and bowled":
                        bowler["catches"] += 1
                    elif kind == "stumped":
                        for fielder in wicket.get("fielders", []) or []:
                            fielder_name = fielder.get("name", "") if isinstance(fielder, dict) else str(fielder)
                            if fielder_name:
                                _ensure_player(players, fielder_name, registry, bowling_team)["stumpings"] += 1
                    # Run-out scores and assists are intentionally ignored.

    for (_, _, bowler_id), totals in over_totals.items():
        if totals["legal"] == 6 and totals["conceded"] == 0:
            players[bowler_id]["maidens"] += 1

    batting_rules = rules["points"]["batting"]
    bowling_rules = rules["points"]["bowling"]
    fielding_rules = rules["points"]["fielding"]
    rows, missing_role_ducks = [], []
    unresolved_teams = [team for team, count in lineup_counts.items() if count != 11]

    for player in players.values():
        role = player["role"]
        xi_resolved = lineup_resolved.get(player["team"], False)
        xi_points = appearance_points if xi_resolved else 0
        batting = calculate_batting_points(
            player["batting_runs"], player["fours"], player["sixes"],
            player["dismissed"], player["dismissal_kind"], role, batting_rules
        )
        if player["batting_runs"] == 0 and player["dismissed"] and player["dismissal_kind"] != "retired hurt" and role == "UNKNOWN":
            missing_role_ducks.append(player["player_id"])
        legal_balls = player["legal_balls_bowled"]
        bowling, economy, rounded_economy = calculate_bowling_points(
            player["wickets"], player["lbw_bowled_wickets"], player["maidens"],
            player["runs_conceded"], legal_balls, bowling_rules
        )
        fielding = calculate_fielding_points(player["catches"], player["stumpings"], fielding_rules)
        batting_total, bowling_total, fielding_total = sum(batting.values()), sum(bowling.values()), sum(fielding.values())
        total = xi_points + batting_total + bowling_total + fielding_total
        warnings = []
        if not xi_resolved:
            warnings.append("playing_xi_bonus_unresolved")
        if player["player_id"] in missing_role_ducks:
            warnings.append("duck_role_unmapped")
        rows.append({
            "match_id": match_id, "match_date": match_date, "season": season,
            "match_number": match_number, "venue": venue, "team": player["team"],
            "opposition": next((team for team in teams if team != player["team"]), ""),
            "player_id": player["player_id"], "player_name": player["player_name"],
            "aliases_json": json.dumps(sorted(player["aliases"]), ensure_ascii=False),
            "role": role, "role_known": role != "UNKNOWN",
            "playing_xi_points": xi_points, "appearance_bonus_resolved": xi_resolved,
            "batting_runs": player["batting_runs"], "balls_faced": player["balls_faced"],
            "fours": player["fours"], "sixes": player["sixes"],
            "dismissed": player["dismissed"], "dismissal_kind": player["dismissal_kind"],
            "wickets": player["wickets"], "lbw_bowled_wickets": player["lbw_bowled_wickets"],
            "legal_balls_bowled": legal_balls, "overs_bowled": round(legal_balls / 6, 3),
            "runs_conceded": player["runs_conceded"],
            "economy_rate": round(economy, 2) if economy is not None else "",
            "economy_rate_rounded_for_scoring": rounded_economy if rounded_economy is not None else "",
            "maidens": player["maidens"], "catches": player["catches"], "stumpings": player["stumpings"],
            "batting_points": batting_total, "bowling_points": bowling_total,
            "fielding_points": fielding_total, "total_points": total,
            "points_breakdown_json": json.dumps({
                "playing_xi": xi_points, "batting": batting, "bowling": bowling,
                "fielding": fielding, "total": total
            }, ensure_ascii=False, sort_keys=True),
            "data_warnings_json": json.dumps(warnings)
        })

    return rows, {
        "match_id": match_id, "match_date": match_date, "season": season, "venue": venue,
        "team_player_counts": lineup_counts, "unresolved_playing_xi_teams": unresolved_teams,
        "players_with_unmapped_duck_roles": missing_role_ducks
    }
