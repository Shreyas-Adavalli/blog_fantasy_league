#!/usr/bin/env python3
"""Build structured player-match fantasy records from a Cricsheet IPL JSON ZIP."""
from __future__ import annotations

import argparse
import csv
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
sys.path.insert(0, str(SCRIPT_DIR))
from scoring import load_roles, load_rules, score_match  # noqa: E402

RULES = ROOT / "config/fantasy/ipl-provisional-rules.json"
ROLES = ROOT / "data/fantasy/player_roles_template.csv"
OUTPUT = ROOT / "data/fantasy/generated"


def read_matches(zip_path: Path):
    matches = []
    with zipfile.ZipFile(zip_path) as archive:
        for name in (n for n in archive.namelist() if n.lower().endswith(".json")):
            match = json.loads(archive.read(name))
            info = match.get("info", {})
            event_name = str((info.get("event") or {}).get("name", ""))
            if "indian premier league" not in event_name.lower():
                continue
            dates = info.get("dates", [])
            matches.append((str(dates[0]) if dates else "", name, match))
    return sorted(matches, key=lambda item: (item[0], item[1]))


def write_csv(path: Path, rows: list[dict[str, Any]]):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys()) if rows else []
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", required=True, type=Path, help="Cricsheet IPL JSON ZIP archive")
    parser.add_argument("--rules", type=Path, default=RULES)
    parser.add_argument("--roles", type=Path, default=ROLES)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if not args.zip.exists():
        parser.error(f"ZIP file does not exist: {args.zip}")

    rules = load_rules(args.rules)
    roles_by_id, roles_by_name = load_roles(args.roles)
    matches = read_matches(args.zip)
    if not matches:
        raise SystemExit("No IPL matches found in the supplied archive.")

    match_rows, player_rows, player_index = [], [], {}
    missing_roles, unresolved_lineups = set(), []
    for _, archive_name, match in matches:
        match_id = Path(archive_name).stem
        rows, quality = score_match(match, roles_by_id, roles_by_name, rules, match_id)
        player_rows.extend(rows)
        if quality["unresolved_playing_xi_teams"]:
            unresolved_lineups.append({
                "match_id": match_id, "date": quality["match_date"],
                "teams": quality["unresolved_playing_xi_teams"],
                "counts": quality["team_player_counts"]
            })
        for row in rows:
            if not row["role_known"]:
                missing_roles.add(row["player_id"])
            profile = player_index.setdefault(row["player_id"], {
                "player_id": row["player_id"], "player_name": row["player_name"],
                "aliases": set(), "teams": set(),
                "first_date": row["match_date"], "last_date": row["match_date"]
            })
            profile["aliases"].update(json.loads(row["aliases_json"]))
            if row["team"]:
                profile["teams"].add(row["team"])
            if row["match_date"] < profile["first_date"]:
                profile["first_date"] = row["match_date"]
            if row["match_date"] > profile["last_date"]:
                profile["last_date"] = row["match_date"]
        match_rows.append({
            "match_id": match_id, "match_date": quality["match_date"],
            "season": quality["season"], "venue": quality["venue"],
            "unresolved_playing_xi_teams_json": json.dumps(quality["unresolved_playing_xi_teams"]),
            "team_player_counts_json": json.dumps(quality["team_player_counts"], ensure_ascii=False)
        })

    profiles = [{
        "player_id": p["player_id"], "player_name": p["player_name"],
        "aliases_json": json.dumps(sorted(p["aliases"]), ensure_ascii=False),
        "teams_json": json.dumps(sorted(p["teams"]), ensure_ascii=False),
        "first_date": p["first_date"], "last_date": p["last_date"]
    } for p in player_index.values()]
    profiles.sort(key=lambda row: row["player_name"].lower())

    season_totals = {}
    for row in player_rows:
        key = (row["player_id"], row["season"])
        agg = season_totals.setdefault(key, {
            "player_id": row["player_id"], "player_name": row["player_name"],
            "season": row["season"], "matches_in_cricsheet_list": 0,
            "fantasy_points": 0, "runs": 0, "wickets": 0, "catches": 0,
            "stumpings": 0, "known_role": row["role"] if row["role_known"] else "UNKNOWN"
        })
        agg["matches_in_cricsheet_list"] += 1
        for field, source in (("fantasy_points", "total_points"), ("runs", "batting_runs"),
                              ("wickets", "wickets"), ("catches", "catches"), ("stumpings", "stumpings")):
            agg[field] += int(row[source])
        if row["role_known"]:
            agg["known_role"] = row["role"]
    season_rows = list(season_totals.values())
    season_rows.sort(key=lambda row: (row["season"], row["player_name"].lower()))

    args.output.mkdir(parents=True, exist_ok=True)
    write_csv(args.output / "player_match_points.csv", player_rows)
    write_csv(args.output / "players.csv", profiles)
    write_csv(args.output / "matches.csv", match_rows)
    write_csv(args.output / "player_season_summary.csv", season_rows)
    report = {
        "source_archive": args.zip.name,
        "source_attribution": "Cricsheet (https://cricsheet.org/), Open Data Commons Attribution License (ODC-By).",
        "ruleset_id": rules.get("ruleset_id"),
        "matches_processed": len(matches), "player_match_rows": len(player_rows),
        "unique_players": len(profiles),
        "role_mappings_loaded": len(roles_by_id) + len(roles_by_name),
        "unique_players_without_role_mapping": len(missing_roles),
        "unresolved_playing_xi_match_team_entries": len(unresolved_lineups),
        "unresolved_playing_xi_examples": unresolved_lineups[:25],
        "warnings": [
            "Scores are provisional and use the supplied rules JSON, not verified BCCI rules.",
            "Duck deductions are omitted when a player's role is unknown.",
            "The +2 playing-XI bonus is omitted when Cricsheet lists other than exactly 11 players for a team.",
            "Run-out points and run-out assists are ignored as requested.",
            "Cricsheet match player lists can include Impact Player-era substitutes."
        ]
    }
    (args.output / "quality_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Processed {len(matches):,} IPL matches.")
    print(f"Wrote {len(player_rows):,} player-match rows for {len(profiles):,} unique players.")
    print(f"Players without a role mapping: {len(missing_roles):,}.")
    print(f"Team-match entries with unresolved playing-XI bonus: {len(unresolved_lineups):,}.")
    print(f"Output: {args.output.resolve()}")
    print("Review quality_report.json before using the scores for modelling.")


if __name__ == "__main__":
    main()
