#!/usr/bin/env python3
"""Select the highest-scoring legal fantasy XI under budget and squad constraints."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import lil_matrix

ROLES = ("BAT", "BOWL", "AR", "WK")


def read_pool(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    players, errors, seen = [], [], set()
    for line, row in enumerate(rows, 2):
        name = (row.get("player_name") or "").strip()
        if not name:
            continue
        if name.casefold() in seen:
            errors.append(f"Duplicate player name: {name}")
            continue
        seen.add(name.casefold())
        try:
            credits = float(row["credits"])
            points = float(row["expected_points"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"{name}: credits/expected_points missing or non-numeric")
            continue
        role = (row.get("role") or "").strip().upper()
        team = (row.get("team") or "").strip()
        if credits <= 0 or points < 0 or role not in ROLES:
            errors.append(f"{name}: invalid credits, expected points or role")
            continue
        players.append({"player_name": name, "credits": credits, "expected_points": points,
                        "role": role, "team": team, "points_per_credit": points / credits})
    if errors:
        raise ValueError("Player pool needs fixing:\n- " + "\n- ".join(errors[:30]))
    if not players:
        raise ValueError("No valid players in pool.")
    return players


def optimise(players, budget=100, team_size=11, min_roles=None, max_from_team=7, top_n=5, time_limit=60):
    min_roles = min_roles or {"BAT": 3, "BOWL": 3, "AR": 2, "WK": 1}
    if sum(int(min_roles.get(r, 0)) for r in ROLES) > team_size:
        raise ValueError("Minimum role requirements exceed squad size.")
    if max_from_team is not None and any(not p["team"] for p in players):
        raise ValueError("Fill every player's franchise or disable the franchise cap with --max-from-team 0.")
    for p in players:
        if abs(p["credits"] * 2 - round(p["credits"] * 2)) > 1e-8:
            raise ValueError(f"{p['player_name']}: credits must use 0.5 increments.")

    teams = sorted({p["team"] for p in players if p["team"]})
    constraints, lows, highs = [], [], []
    constraints.append([1] * len(players)); lows.append(team_size); highs.append(team_size)
    constraints.append([p["credits"] for p in players]); lows.append(-np.inf); highs.append(budget)
    for role in ROLES:
        minimum = int(min_roles.get(role, 0))
        if minimum:
            constraints.append([int(p["role"] == role) for p in players])
            lows.append(minimum); highs.append(np.inf)
    if max_from_team is not None:
        for team in teams:
            constraints.append([int(p["team"] == team) for p in players])
            lows.append(-np.inf); highs.append(max_from_team)

    excluded, results, solver_runs = [], [], []
    for _ in range(max(1, top_n)):
        rows = list(constraints)
        row_lows, row_highs = list(lows), list(highs)
        for selected in excluded:
            selected_set = set(selected)
            rows.append([int(i in selected_set) for i in range(len(players))])
            row_lows.append(-np.inf); row_highs.append(team_size - 1)
        matrix = lil_matrix((len(rows), len(players)), dtype=float)
        for i, row in enumerate(rows):
            matrix[i, :] = row
        result = milp(
            c=-np.array([p["expected_points"] for p in players]),
            integrality=np.ones(len(players), dtype=int),
            bounds=Bounds(np.zeros(len(players)), np.ones(len(players))),
            constraints=LinearConstraint(matrix.tocsr(), row_lows, row_highs),
            options={"time_limit": time_limit},
        )
        solver_runs.append({"status": int(result.status), "message": str(result.message),
                            "optimality_proven": int(result.status) == 0})
        if result.x is None:
            break
        selected = [i for i, value in enumerate(result.x) if value > 0.5]
        squad = [players[i] for i in selected]
        spent = sum(p["credits"] for p in squad)
        points = sum(p["expected_points"] for p in squad)
        results.append({"indices": selected, "players": squad, "total_points": points,
                        "credits_spent": spent, "credits_remaining": budget - spent,
                        "points_per_credit": points / spent})
        excluded.append(selected)
        if int(result.status) != 0:
            break
    results.sort(key=lambda x: (-x["total_points"], -x["points_per_credit"], x["credits_spent"]))
    return results, solver_runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool", type=Path, default=Path("data/fantasy/player_pool_2025.csv"))
    parser.add_argument("--budget", type=float)
    parser.add_argument("--team-size", type=int)
    parser.add_argument("--max-from-team", type=int, help="0 disables franchise cap")
    parser.add_argument("--top", type=int, default=5)
    parser.add_argument("--time-limit", type=float, default=60)
    parser.add_argument("--output", type=Path, default=Path("data/fantasy/optimiser"))
    args = parser.parse_args()
    if not args.pool.exists():
        parser.error(f"Player pool not found: {args.pool}")
    config_path = Path("config/fantasy/squad_constraints.json")
    config = json.loads(config_path.read_text()) if config_path.exists() else {}
    budget = args.budget if args.budget is not None else float(config.get("budget_credits", 100))
    team_size = args.team_size if args.team_size is not None else int(config.get("team_size", 11))
    max_team_setting = args.max_from_team if args.max_from_team is not None else int(config.get("max_from_one_franchise", 7))
    max_team = max_team_setting if max_team_setting > 0 else None
    min_roles = config.get("minimum_roles", {"BAT": 3, "BOWL": 3, "AR": 2, "WK": 1})
    try:
        players = read_pool(args.pool)
        results, runs = optimise(players, budget, team_size, min_roles, max_team, args.top, args.time_limit)
    except ValueError as exc:
        parser.error(str(exc))
    if not results:
        parser.error("No feasible squad. Check budget, player roles, teams and constraints.")
    args.output.mkdir(parents=True, exist_ok=True)
    best = results[0]
    fields = ["rank", "player_name", "role", "team", "credits", "expected_points", "points_per_credit"]
    with (args.output / "best_team.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields); writer.writeheader()
        for rank, p in enumerate(sorted(best["players"], key=lambda x: (x["role"], -x["expected_points"])), 1):
            writer.writerow({"rank": rank, **p})
    with (args.output / "player_value_rankings.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields[1:]); writer.writeheader()
        for p in sorted(players, key=lambda x: (-x["points_per_credit"], -x["expected_points"])):
            writer.writerow({k: p[k] for k in fields[1:]})
    summary = {
        "budget": budget, "team_size": team_size, "minimum_roles": min_roles, "max_from_team": max_team,
        "objective": "Maximise total expected points subject to constraints. Points per credit is reported as value and used as a tie-breaker, not summed as the objective.",
        "best_team": {"total_expected_points": round(best["total_points"], 3),
                      "credits_spent": round(best["credits_spent"], 2),
                      "credits_remaining": round(best["credits_remaining"], 2),
                      "points_per_credit": round(best["points_per_credit"], 3),
                      "players": best["players"]},
        "alternatives": [{"rank": i, "total_expected_points": round(x["total_points"], 3),
                          "credits_spent": round(x["credits_spent"], 2),
                          "points_per_credit": round(x["points_per_credit"], 3),
                          "players": [p["player_name"] for p in x["players"]]}
                         for i, x in enumerate(results, 1)],
        "solver_runs": runs,
        "optimality_proven_for_best": bool(runs and runs[0]["optimality_proven"]),
        "warning": "The answer depends on the quality of expected_points, role and team data. 2025 credits are historical, not 2027 prices."
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2))
    print(f"Best XI: {best['total_points']:.1f} projected points; {best['credits_spent']:.1f}/{budget:.1f} credits")
    print(f"Value: {best['points_per_credit']:.2f} points/credit; optimum proven: {summary['optimality_proven_for_best']}")


if __name__ == "__main__":
    main()
