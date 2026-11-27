# IPL fantasy data and scoring tools

This is the first historical-data milestone. It builds reproducible player-match records from a Cricsheet IPL JSON ZIP and runs simple, leakage-safe player projection benchmarks.

## Requirements

Python 3.10 or newer. The scripts use only the Python standard library; no package installation is required.

## Build the historical dataset

From the repository root, run:

    python scripts/fantasy/build_dataset.py --zip /path/to/ipl_json.zip

Optional role mapping:

    python scripts/fantasy/build_dataset.py --zip /path/to/ipl_json.zip --roles data/fantasy/player_roles.csv

The role CSV must contain:

    person_id,player_name,role,source,confidence

Allowed roles are BAT, BOWL, AR and WK. A Cricsheet person_id is preferred because display names can vary between matches. Unknown roles are not guessed, and a duck penalty is omitted until a role is mapped.

Output is written to data/fantasy/generated/:

- players.csv: consolidated Cricsheet identities and historical team names.
- matches.csv: match dates, seasons, venues and lineup-quality metadata.
- player_match_points.csv: per-player match statistics, provisional points and itemised point breakdowns.
- player_season_summary.csv: player totals by Cricsheet season.
- quality_report.json: record counts, attribution and known limitations.

Generated data is ignored by Git. Keep the original Cricsheet ZIP outside the repository. Attribute Cricsheet when using its data: https://cricsheet.org/. The supplied archive includes the ODC-By licence.

## Run the baseline backtest

After building the dataset:

    python scripts/fantasy/backtest_baseline.py

Optional settings:

    python scripts/fantasy/backtest_baseline.py --input data/fantasy/generated/player_match_points.csv --min-history 3 --recent-weight 0.30

Predictions for a calendar date use only matches from strictly earlier dates. Outcomes from every match on a date are added to player history only after all predictions for that date have been generated. This avoids same-day leakage when two IPL matches occur on the same date.

The first backtest evaluates player points conditional on being listed in Cricsheet's match player records. It is not yet a legal-squad, budget, captaincy or transfer backtest. Inspect quality_report.json before interpreting results.

## Provisional scoring decisions

The rules file reflects the project owner's supplied scoring system, not a verified BCCI rules document:

- Playing XI: +2. It is applied where Cricsheet lists exactly 11 players for a team. Where it lists 12 or 13 players, the bonus is omitted for that team and flagged; we do not guess which names were in the starting XI.
- Batting milestones stack: 30, 50 and 100-run bonuses are cumulative.
- Wicket-haul bonuses stack: 3-, 4- and 5-wicket bonuses are cumulative.
- Duck penalty applies only to known BAT, WK and AR roles. Missing roles are not guessed.
- Economy is based on legal balls. Wides and no-balls are excluded from legal-ball counts; batter runs, wides and no-balls are charged to the bowler, while byes and leg-byes are not.
- Economy rates are rounded to two decimal places before scoring. The 7.01-9.99 range receives no points.
- Bowler-credit dismissals are bowled, caught, caught and bowled, lbw, stumped and hit wicket. Run-outs, retired hurt/out and obstructing the field are not bowler wickets.
- Run-out points and run-out assists are ignored. Stumpings and catches are counted.
- The three-catch bonus is applied once when a player takes at least three catches.

Cricsheet does not provide fantasy roles, player credit prices, or a reliable starting-XI marker for Impact Player-era matches. Those require separate, source-labelled reference data. Third-party fantasy site credits must not be treated as official IPL Fantasy prices.
