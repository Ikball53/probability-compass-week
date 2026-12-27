[![make.fun · predicted-predictions-week-01](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/Ikball53/probability-compass-week/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/Ikball53/probability-compass-week/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)

# Probability Compass

A diversified favorite-carry desk for the predicted.gg prediction-market
race. Binary contracts already priced between 0.90 and 0.98 are usually
markets that have made up their mind; the desk buys those favorites,
spreads capital across 10-15 unrelated events so no single upset can
hurt much, sizes each position at 3-6% of equity, and chunks every
order into pieces. Positions exit if the price falls below 0.82 (the
market knows something we do not) and the desk stops adding risk once
equity has banked +2%. Only binary contracts on venue POLYMARKET with
asset_class prediction are traded, every order is tagged
`mf1.<commit8>.<n>`, and the plan targets at least 10 fills.

## Run

Print the plan offline (no network, no key needed):

```bash
python3 strategy.py --plan
```

Stage and validate the bound race record:

```bash
python3 main.py
```

Live mode reads the API key from `PREDICTED_API_KEY` and the order-tag
commit prefix from `COMMIT8`:

```bash
PREDICTED_API_KEY=... COMMIT8=abcd1234 python3 strategy.py
```

Python 3.13, standard library only.

Built for make.fun's bounty: https://make.fun/bounty/predicted-predictions-week-01
