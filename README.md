[![make.fun · predicted-predictions-week-01](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/Ikball53/probability-compass-week/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/Ikball53/probability-compass-week/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)

# Probability Compass — predicted-predictions-week-01

Favorite-carry desk for predicted.gg: carry binary POLYMARKET favorites
priced 0.90–0.98 across 10–15 unrelated events, sized 3–6% of equity
each and entered in chunks. Bank a position at +2%, cut it under 0.82,
and keep at least 10 fills working so one upset cannot sink the week.

## Run

```bash
python3 main.py            # validate PREDICTED.json, copy to /output
python3 strategy.py --plan # offline plan, no network
PREDICTED_API_KEY=... COMMIT8=<commit8> python3 strategy.py
```

Orders are tagged `mf1.<commit8>.<n>`; the API key is read from the
`PREDICTED_API_KEY` environment variable. Pure Python stdlib.

Bounty: https://make.fun/bounty/predicted-predictions-week-01
