# Difficulty Model & Calibration Results

- **Date**: 2026-12-19
- **CPU**: Apple M4
- **Engine**: `engine/build/engine` (`Threads=1`, `Hash=16`)
- **Time control**: fixed `100 ms` per move, `concurrency=4`
- **Openings**: `data/openings.epd` (colour-swapped pairs, distinct `SkillSeed` per game)

## Skill Model (`Skill Level` 0–20, `SkillSeed`)

At `Skill Level 20` (default) and `UCI_LimitStrength false`, no handicap runs and search
behaviour is identical to baseline `v4`. Below `20`, parameters are linearly interpolated
between five anchor rows (`0, 5, 10, 15, 20`) to cap depth, optional nodes, and per-move
time while selecting among top `K` root candidates (via multi-PV root re-search) within
a centipawn margin using softmax weights at `temperature_cp` driven by `SkillSeed`:

| Anchor Skill | Max Depth | Optional Node Cap | Time Cap (ms) | Root Candidates (K) | Margin (cp) | Temperature (cp) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 1 | 0 (none) | 15 | 6 | 600 | 300 |
| 5 | 2 | 0 (none) | 30 | 5 | 260 | 130 |
| 10 | 4 | 8,000 | 55 | 4 | 120 | 60 |
| 15 | 6 | 25,000 | 95 | 3 | 55 | 28 |
| 20 (interp endpoint) | 8 | 70,000 | 160 | 2 | 22 | 11 |
| 20 (active default) | unlimited (64) | unlimited (0) | unlimited (0) | 1 (bestmove) | 0 | 0 |

Note on human-likeness: a depth-, node-, and softmax-handicapped engine still plays like
a tactical search engine within its shallow horizon, punctuated by occasional odd mistakes
when suboptimal root candidates are sampled. It does not mirror human intuition or
human blunder distributions.

## Monotonic Self-Play Verification (100 games per pair @ 100 ms/move)

| Pair | Skills | Seed | Games | W / D / L | Score | Elo +/- Margin | Status |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: | :--- |
| Level 2 vs 1 | 4 vs 0 | 5100 | 100 | 95 / 1 / 4 | 95.5% | +530.7 +/- 243.3 | PASS (>=55%) |
| Level 3 vs 2 | 7 vs 4 | 5110 | 100 | 92 / 5 / 3 | 94.5% | +494.0 +/- 160.6 | PASS (>=55%) |
| Level 4 vs 3 | 10 vs 7 | 5120 | 100 | 84 / 9 / 7 | 88.5% | +354.5 +/- 101.7 | PASS (>=55%) |
| Level 5 vs 4 | 13 vs 10 | 5130 | 100 | 84 / 4 / 12 | 86.0% | +315.3 +/- 100.7 | PASS (>=55%) |
| Level 6 vs 5 | 16 vs 13 | 5140 | 100 | 77 / 8 / 15 | 81.0% | +251.9 +/- 84.4 | PASS (>=55%) |
| Level 7 vs 6 | 19 vs 16 | 5150 | 100 | 69 / 17 / 14 | 77.5% | +214.8 +/- 72.9 | PASS (>=55%) |
| Level 8 vs 7 | 20 vs 19 | 5160 | 100 | 85 / 7 / 8 | 88.5% | +354.5 +/- 105.4 | PASS (>=55%) |

## Stockfish Anchor Ladder (Stockfish 19, `UCI_LimitStrength=true`, range `1320..3190`)

Played 20 games per `UCI_Elo` step at fixed `100 ms/move`, stopping once a level
scored below `25%` for two consecutive steps. **With only 20 games per step, error
margins are wide** (typically +/-100 to +/-600+ Elo).

> **Important:** Any `UCI_Elo` estimate below is only a **rough indicator measured at
> 100 ms per move against Stockfish 19**, **NOT** a FIDE, USCF, Lichess, or universal rating.
> `UCI_LimitStrength` is calibrated at much longer time controls.

| Level | Name | Skill | Interpolated 50% `UCI_Elo` | Step Results (`UCI_Elo`: W/D/L, Score%, Elo +/- Margin) |
| ---: | :--- | ---: | :--- | :--- |
| 1 | Beginner | 0 | below 1320, not measured | **1320**: 1/0/19 (5.0%, -511.5 +/- 646.2); **1500**: 0/0/20 (0.0%, -1600.0 +/- 542.4) |
| 2 | Casual | 4 | below 1320, not measured | **1320**: 8/3/9 (47.5%, -17.4 +/- 149.1); **1500**: 2/3/15 (17.5%, -269.4 +/- 230.8); **1700**: 0/0/20 (0.0%, -1600.0 +/- 542.4) |
| 3 | Improver | 7 | 1421 | **1320**: 14/1/5 (72.5%, +168.4 +/- 193.4); **1500**: 4/5/11 (32.5%, -127.0 +/- 149.2); **1700**: 3/2/15 (20.0%, -240.8 +/- 228.8); **1900**: 2/1/17 (12.5%, -338.0 +/- 709.8) |
| 4 | Club | 10 | 1486 | **1320**: 16/0/4 (80.0%, +240.8 +/- 275.1); **1500**: 8/3/9 (47.5%, -17.4 +/- 149.1); **1700**: 10/1/9 (52.5%, +17.4 +/- 158.9); **1900**: 4/7/9 (37.5%, -88.7 +/- 131.6); **2100**: 3/4/13 (25.0%, -190.8 +/- 172.9); **2300**: 3/3/14 (22.5%, -214.8 +/- 194.8); **2500**: 3/3/14 (22.5%, -214.8 +/- 194.8) |
| 5 | Strong club | 13 | 2000 | **1320**: 20/0/0 (100.0%, +1600.0 +/- 542.4); **1500**: 18/1/1 (92.5%, +436.4 +/- 668.0); **1700**: 12/1/7 (62.5%, +88.7 +/- 167.2); **1900**: 13/5/2 (77.5%, +214.8 +/- 168.4); **2100**: 3/3/14 (22.5%, -214.8 +/- 194.8); **2300**: 6/5/9 (42.5%, -52.5 +/- 140.6); **2500**: 4/3/13 (27.5%, -168.4 +/- 175.2); **2700**: 1/3/16 (12.5%, -338.0 +/- 325.4) |
| 6 | Advanced | 16 | 2060 | **1320**: 20/0/0 (100.0%, +1600.0 +/- 542.4); **1500**: 17/2/1 (90.0%, +381.7 +/- 685.8); **1700**: 17/3/0 (92.5%, +436.4 +/- 651.5); **1900**: 12/4/4 (70.0%, +147.2 +/- 160.7); **2100**: 7/4/9 (45.0%, -34.9 +/- 144.8); **2300**: 8/5/7 (52.5%, +17.4 +/- 139.0); **2500**: 8/4/8 (50.0%, -0.0 +/- 143.9); **2700**: 4/6/10 (35.0%, -107.5 +/- 139.7) |
| 7 | Expert | 19 | 2518 | **1320**: 20/0/0 (100.0%, +1600.0 +/- 542.4); **1500**: 19/0/1 (95.0%, +511.5 +/- 646.2); **1700**: 19/1/0 (97.5%, +636.4 +/- 578.9); **1900**: 13/1/6 (67.5%, +127.0 +/- 177.0); **2100**: 13/4/3 (75.0%, +190.8 +/- 172.9); **2300**: 10/7/3 (67.5%, +127.0 +/- 134.8); **2500**: 8/5/7 (52.5%, +17.4 +/- 139.0); **2700**: 3/4/13 (25.0%, -190.8 +/- 172.9) |
| 8 | Maximum | 20 | above 2700, not measured | **1320**: 20/0/0 (100.0%, +1600.0 +/- 542.4); **1500**: 20/0/0 (100.0%, +1600.0 +/- 542.4); **1700**: 19/1/0 (97.5%, +636.4 +/- 578.9); **1900**: 17/1/2 (87.5%, +338.0 +/- 709.8); **2100**: 17/2/1 (90.0%, +381.7 +/- 685.8); **2300**: 16/1/3 (82.5%, +269.4 +/- 298.8); **2500**: 9/7/4 (62.5%, +88.7 +/- 131.6); **2700**: 6/9/5 (52.5%, +17.4 +/- 117.2) |

## Precedence (`UCI_LimitStrength` vs `Skill Level`)

- When `UCI_LimitStrength` is `true`, `UCI_Elo` (range `1421..2518`, interpolated across
  measured points `(1421, 7), (1486, 10), (2000, 13), (2060, 16), (2518, 19)`) sets the
  effective skill level.
- When `UCI_LimitStrength` is `false` (default), `Skill Level` (`0..20`, default `20`)
  controls play.

## Reproduction Commands

```bash
.venv/bin/python tools/calibrate_levels.py --mode monotonic --skills 0,4,7,10,13,16,19,20 --monotonic-games 100 --movetime 100 --concurrency 4 --seed 5100
.venv/bin/python tools/calibrate_levels.py --mode anchors --skills 0,4,7,10,13,16,19,20 --anchor-games 20 --movetime 100 --concurrency 4 --seed 6100
.venv/bin/python tools/calibrate_levels.py --mode doc
```
