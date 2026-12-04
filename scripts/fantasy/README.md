# IPL fantasy data, scoring and optimisation tools

This is the historical-data and first budget-optimisation milestone. Python 3.10+ is required.

## Install the optimiser dependency

The team selector uses SciPy's HiGHS mixed-integer optimiser. From the repository root:

    python -m pip install -r requirements.txt

The historical importer and scoring scripts otherwise use the Python standard library.

## 1. Build the historical dataset

    python scripts/fantasy/build_dataset.py --zip /path/to/ipl_json.zip

Optional role mapping:

    python scripts/fantasy/build_dataset.py --zip /path/to/ipl_json.zip --roles data/fantasy/player_roles.csv

The role CSV format is \`person_id,player_name,role,source,confidence\`; allowed roles are BAT, BOWL, AR and WK. Unknown roles are not guessed.

Outputs are written to \`data/fantasy/generated/\`: players.csv, matches.csv, player_match_points.csv, player_season_summary.csv and quality_report.json. Generated data is ignored by Git. Keep the Cricsheet ZIP outside the repository and attribute Cricsheet: https://cricsheet.org/ (ODC-By).

## 2. 2025 official credit prices

\`data/fantasy/player_credits_2025.csv\` contains 228 player names and credits from the project owner's supplied 2025 IPL Fantasy CSV. It is a historical reference, not a 2027 price list.

To create a first player pool by joining those prices to 2025 Cricsheet results:

    python scripts/fantasy/make_player_pool.py

This writes \`data/fantasy/player_pool_2025.csv\`. It exact-matches normalised player names, adds the raw average 2025 fantasy points per Cricsheet player-list appearance, and carries across a historical team where available. It does not invent missing roles. Players with no exact historical match or no role/team must be reviewed and completed before optimisation.

Important: this initial average is a rough baseline, not a forecast. Cricsheet player lists can include Impact Player substitutes and do not always identify the confirmed starting XI. Check \`historical_matches\` and \`data_note\` in the generated pool. The average should later be replaced by our context-aware expected-points model.

## 3. Run the budget optimiser

The player pool needs these columns:

    player_name,credits,role,team,expected_points

Allowed roles: BAT, BOWL, AR, WK. Expected points must be numeric. The first squad structure is configurable in \`config/fantasy/squad_constraints.json\`:

- Squad size: 11
- Budget: 100 credits (provisional default)
- Minimum: 3 BAT, 3 BOWL, 2 AR, 1 WK
- Maximum: 7 players from one franchise (provisional; verify official rule)

Run:

    python scripts/fantasy/optimise_team.py --pool data/fantasy/player_pool_2025.csv

Override the budget if needed:

    python scripts/fantasy/optimise_team.py --pool data/fantasy/player_pool_2025.csv --budget 100 --top 5

The optimiser uses a mixed-integer linear program to find the maximum-total-expected-points squad subject to budget, role and franchise constraints. It also reports each player's points per credit and ranks value picks. Points per credit is a useful value metric, but maximising the sum of individual ratios is not the same as maximising total team points.

Outputs: \`data/fantasy/optimiser/best_team.csv\`, \`player_value_rankings.csv\` and \`summary.json\`. The summary records whether the solver proved the result globally optimal.

## 4. Baseline backtest

    python scripts/fantasy/backtest_baseline.py

Predictions for a calendar date use only matches from strictly earlier dates. Same-day outcomes are added after predictions for that date are generated.

This initial backtest evaluates points conditional on appearing in Cricsheet's match player list. It is not yet a legal-squad, budget, transfer or captaincy backtest.

## 5. Provisional scoring interpretations

The rules file reflects the owner's supplied system, not verified official BCCI rules:

- Batting milestones stack (30, 50, 100).
- Wicket-haul bonuses stack (3, 4, 5).
- Duck deduction applies only to known BAT, WK and AR roles.
- Economy requires at least 12 legal balls; 7.01-9.99 receives no points.
- Run-out points and assists are ignored; stumpings and catches count.
- The +2 playing-XI bonus is omitted where Cricsheet lists other than exactly 11 players for a team, because starting XI membership cannot safely be inferred.

## Known limitations and next improvements

- 2025 prices are historical and should not be treated as current/future prices.
- Fantasy roles need to be mapped from a reliable source; Cricsheet does not provide them.
- Franchise membership must be checked for the relevant season.
- The initial points estimate is a raw historical average and does not yet account for opponent, venue, batting position, expected overs or fixture schedule.
- The 100-credit budget and 7-player franchise cap are provisional until verified against official rules.
- Transfer optimisation (keep/sell/current squad), captaincy and the website interface are later milestones.
