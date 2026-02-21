# Decisions

## D-901: Keep account-context memory

Agency and multi-seller workflows require stable account/thread context selection.

## D-902: Bounded simulation only

Forecasts are advisory and must declare uncertainty; no unbounded confidence claims.

## D-903: Evaluation early, depth later

Start with lightweight replay tests early, then expand to richer backtesting once core loop stabilizes.
