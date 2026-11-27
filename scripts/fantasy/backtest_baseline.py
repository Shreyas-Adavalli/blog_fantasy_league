#!/usr/bin/env python3
"""Leakage-safe walk-forward benchmarks for IPL player-point projections."""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path


def read_rows(path):
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row["total_points"] = float(row["total_points"])
        row["match_date"] = str(row["match_date"])
        row["season"] = str(row["season"])
    return rows


def average(values):
    return sum(values) / len(values) if values else 0.0


def build_predictions(rows, min_history=3, recent_weight=0.30):
    by_date = defaultdict(list)
    for row in rows:
        by_date[row["match_date"]].append(row)
    history, predictions = defaultdict(list), []
    for match_date in sorted(by_date):
        day_rows = by_date[match_date]
        # Do not add any result from this date until all same-day predictions exist.
        for row in day_rows:
            previous = history[row["player_id"]]
            if len(previous) < min_history:
                continue
            career = average(previous)
            last5 = average(previous[-5:])
            weighted = (1 - recent_weight) * career + recent_weight * last5
            predictions.append({
                "match_id": row["match_id"], "match_date": match_date,
                "season": row["season"], "player_id": row["player_id"],
                "player_name": row["player_name"], "actual_points": row["total_points"],
                "prior_matches": len(previous),
                "career_average_prediction": round(career, 3),
                "last5_average_prediction": round(last5, 3),
                "weighted_prediction": round(weighted, 3),
                "career_error": round(career - row["total_points"], 3),
                "last5_error": round(last5 - row["total_points"], 3),
                "weighted_error": round(weighted - row["total_points"], 3)
            })
        for row in day_rows:
            history[row["player_id"]].append(row["total_points"])
    return predictions


def calculate_metrics(predictions):
    slices = [("ALL", "ALL", predictions)]
    for season in sorted({row["season"] for row in predictions}):
        slices.append(("SEASON", season, [row for row in predictions if row["season"] == season]))
    metrics = []
    for scope, label, subset in slices:
        for model, error_key in (
            ("career_average", "career_error"),
            ("last5_average", "last5_error"),
            ("weighted_career_last5", "weighted_error")
        ):
            errors = [float(row[error_key]) for row in subset]
            if not errors:
                continue
            metrics.append({
                "scope": scope, "season": label, "model": model,
                "predictions": len(errors),
                "mae": round(average([abs(error) for error in errors]), 3),
                "rmse": round(math.sqrt(average([error * error for error in errors])), 3),
                "mean_error_prediction_minus_actual": round(average(errors), 3)
            })
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/fantasy/generated/player_match_points.csv"))
    parser.add_argument("--output", type=Path, default=Path("data/fantasy/backtest"))
    parser.add_argument("--min-history", type=int, default=3)
    parser.add_argument("--recent-weight", type=float, default=0.30)
    args = parser.parse_args()
    if not 0 <= args.recent_weight <= 1:
        parser.error("--recent-weight must be between 0 and 1")
    if not args.input.exists():
        parser.error(f"Input file not found: {args.input}")

    predictions = build_predictions(read_rows(args.input), args.min_history, args.recent_weight)
    metrics = calculate_metrics(predictions)
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "player_predictions.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        fields = list(predictions[0].keys()) if predictions else ["match_id", "match_date"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(predictions)
    metric_fields = ["scope", "season", "model", "predictions", "mae", "rmse", "mean_error_prediction_minus_actual"]
    with (args.output / "metrics.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=metric_fields)
        writer.writeheader()
        writer.writerows(metrics)
    overall = [row for row in metrics if row["scope"] == "ALL"]
    summary = {
        "input": str(args.input), "predictions": len(predictions),
        "min_history": args.min_history, "recent_weight": args.recent_weight,
        "methodology": "Predictions for a calendar date use only player records from strictly earlier dates. Same-day results are added after all predictions for that date are generated.",
        "scope_warning": "This evaluates player points conditional on being listed in Cricsheet's match player list. It is not yet a legal-squad, budget, transfer or captaincy backtest. Inspect the data quality report because some appearance bonuses and duck penalties may be unresolved.",
        "best_overall_by_mae": min(overall, key=lambda row: row["mae"]) if overall else None
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Generated {len(predictions):,} historical player predictions.")
    print(f"Wrote metrics to {(args.output / 'metrics.csv').resolve()}")
    if summary["best_overall_by_mae"]:
        best = summary["best_overall_by_mae"]
        print(f"Best simple benchmark by overall MAE: {best['model']} (MAE {best['mae']}).")
    print("Read summary.json and the source quality report before interpreting results.")


if __name__ == "__main__":
    main()
