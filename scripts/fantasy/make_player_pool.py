#!/usr/bin/env python3
"""Join the 2025 price list to historical Cricsheet fantasy points."""
import argparse, csv, re
from collections import defaultdict
from pathlib import Path

def key(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())

def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credits", type=Path, default=Path("data/fantasy/player_credits_2025.csv"))
    parser.add_argument("--history", type=Path, default=Path("data/fantasy/generated/player_match_points.csv"))
    parser.add_argument("--output", type=Path, default=Path("data/fantasy/player_pool_2025.csv"))
    args = parser.parse_args()
    if not args.credits.exists() or not args.history.exists():
        parser.error("Need both the 2025 credits CSV and generated player_match_points.csv.")
    totals = defaultdict(lambda: {"points": 0, "matches": 0, "teams": defaultdict(int), "roles": defaultdict(int)})
    for row in read(args.history):
        if str(row.get("season")) != "2025":
            continue
        item = totals[key(row.get("player_name"))]
        item["points"] += float(row.get("total_points") or 0); item["matches"] += 1
        if row.get("team"): item["teams"][row["team"]] += 1
        role = (row.get("role") or "").upper()
        if role in ROLES: item["roles"][role] += 1
    output = []
    for price in read(args.credits):
        name = price["player_name"].strip(); item = totals.get(key(name))
        if not item or not item["matches"]:
            output.append({"player_name": name, "credits": price["credits"], "role": "", "team": "",
                "expected_points": "", "points_per_credit": "", "historical_matches": 0,
                "credit_season": 2025, "points_season": 2025,
                "data_note": "No exact-name match in 2025 Cricsheet records; check alias manually."})
            continue
        average = item["points"] / item["matches"]; credits = float(price["credits"])
        output.append({"player_name": name, "credits": price["credits"],
            "role": max(item["roles"], key=item["roles"].get) if item["roles"] else "",
            "team": max(item["teams"], key=item["teams"].get) if item["teams"] else "",
            "expected_points": round(average, 3), "points_per_credit": round(average / credits, 3),
            "historical_matches": item["matches"], "credit_season": 2025, "points_season": 2025,
            "data_note": "Raw points per Cricsheet player-list appearance; not a context-adjusted forecast."})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(output[0])); writer.writeheader(); writer.writerows(output)
    print(f"Created pool for {len(output)} priced players; {sum(bool(x['historical_matches']) for x in output)} matched to 2025 history.")
    print("Review blank roles/teams and data_note before optimisation.")

ROLES = {"BAT", "BOWL", "AR", "WK"}
if __name__ == "__main__":
    main()
