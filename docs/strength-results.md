# Strength Ladder Results vs Stockfish

- **Date**: 2026-12-13
- **Tested Version**: Original baseline (`v0`, commit `7e281b7`); later tuning produced `v4` (see [docs/tuning-log.md](tuning-log.md))
- **Opponent**: Stockfish 19 (`UCI_LimitStrength=true`, `UCI_Elo` range `1320`–`3190`)
- **CPU**: Apple M4 (`sysctl -n machdep.cpu.brand_string`)
- **Engine Build**: `Apple clang version 21.0.0 (clang-2100.4.1.1)`, C++17 `-O3` (`make -C engine`, no git commit)
- **Time Control**: Fixed `100 ms` (`0.1 s`) per move for both engines (`--movetime 100`)
- **Options Used**:
  - ChessEngine: `Threads=1`, `Hash=16`
  - Stockfish 19: `Threads=1`, `Hash=16`, `UCI_LimitStrength=true`, `UCI_Elo=<level>`
- **Openings**: Alternating colors across the 12 opening FENs in `tools/match.py` (20 games = 10 openings played from both sides; 40 games = full rotation with repeated pairs), games run strictly one at a time.

## Commands to Reproduce

```bash
make -C engine
for elo in 1320 1500 1700 1900; do
  python3 tools/match.py \
    --engine1 ./engine/build/engine \
    --engine2 stockfish \
    --games 20 \
    --movetime 100 \
    --my-option Threads=1 --my-option Hash=16 \
    --opp-option Threads=1 --opp-option Hash=16 \
    --opp-option UCI_LimitStrength=true --opp-option UCI_Elo=$elo
done

# 40-game follow-up at the level closest to 50% (UCI_Elo 1900)
python3 tools/match.py \
  --engine1 ./engine/build/engine \
  --engine2 stockfish \
  --games 40 \
  --movetime 100 \
  --my-option Threads=1 --my-option Hash=16 \
  --opp-option Threads=1 --opp-option Hash=16 \
  --opp-option UCI_LimitStrength=true --opp-option UCI_Elo=1900
```

## Results Table

> **Note on sample size**: With 20 to 40 games per level, the 95% confidence Elo error margins are wide (`±192` to `±579` Elo).

| Stockfish `UCI_Elo` | Games | W / D / L | Score % | Elo Diff (±95% Margin) |
| --- | --- | --- | --- | --- |
| 1320 | 20 | 20 / 0 / 0 | 100.0% | +1600.0 ± 542.4 |
| 1500 | 20 | 19 / 1 / 0 | 97.5% | +636.4 ± 578.9 |
| 1700 | 20 | 20 / 0 / 0 | 100.0% | +1600.0 ± 542.4 |
| 1900 | 20 | 14 / 4 / 2 | 80.0% | +240.8 ± 192.1 |
| 1900 (follow-up) | 40 | 35 / 2 / 3 | 90.0% | +381.7 ± 243.2 |

## Conclusion

Based on these matches (scoring 80.0% in 20 games and 90.0% in 40 games at `UCI_Elo 1900`), ChessEngine is **roughly equal to Stockfish at `UCI_Elo` ~2200 at 0.1 s per move** (above the highest tested level of `1900`; levels above `1900` were not measured). Note that Stockfish's `UCI_Elo` is calibrated at much longer time controls, so this is a rough indicator and **not** a formal rating.
