# Tuning & Ablation Log

- **Date**: 2026-12-13
- **CPU**: Apple M4 (`10` cores)
- **Compiler**: `Apple clang version 21.0.0 (clang-2100.4.1.1)`, C++17 `-O3`
- **Baseline Git Commit**: `7e281b7` (`v0` snapshot)
- **Openings**: `data/openings.epd` (300 unique 8-ply random legal openings filtered to `|eval| <= 120` cp, seed `42`)
- **Match Settings**: `--movetime 50` (`50 ms` per move), `--concurrency 4`, `Threads=1`, `Hash=16`, `max-plies 400` (200 plies per side draw cap), colour-swapped pairs
- **SPRT Bounds**:
  - Ablations: `[0, 10]` Elo, $\alpha = \beta = 0.05$, `--max-games 2000`
  - New candidates: `[0, 5]` Elo, $\alpha = \beta = 0.05$, `--max-games 2000`

> **Scope Caveat**: All results below come from fixed `50 ms/move` self-play over 8-ply random openings and do **not** transfer directly to longer time controls or external opponents.

## 1. Ablation of Existing Features (`v0` vs `v0`)

| Feature | Decision | Games | W / D / L | Score % | Elo ± 95% Margin | LLR | Wall Time |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `NullMove` (`true` vs `false`) | `ACCEPT` | 434 | 202 / 110 / 122 | 59.2% | +64.8 ± 28.6 | 2.978 | 538.7 s |
| `LMR` (`true` vs `false`) | `ACCEPT` | 602 | 282 / 128 / 192 | 57.5% | +52.3 ± 24.9 | 3.059 | 713.7 s |
| `Aspiration` (`true` vs `false`) | `ACCEPT` | 858 | 354 / 237 / 267 | 55.1% | +35.4 ± 19.9 | 3.011 | 1052.5 s |

## 2. Candidate Improvements (SPRT `[0, 5]`)

*Note: An initial `ReverseFutility` run stopped prematurely at game 1004 (`444/266/294`, `LLR 2.883`, `INCONCLUSIVE`) due to a concurrency SPRT dispatch bug in `tools/match.py` when in-flight pairs pulled LLR back below `2.944`. After fixing `tools/match.py` to resume dispatch when LLR returns to `CONTINUE`, the clean re-run is recorded below.*

| Candidate | Baseline | Outcome | Games | W / D / L | Score % | Elo ± 95% Margin | LLR | Wall Time | Snapshot / Patch |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `ReverseFutility` | `v0` | `ACCEPT` | 810 | 381 / 203 / 226 | 59.6% | +67.3 ± 21.0 | 3.012 | 1016.2 s | `v1` (`experiments/src-v1/`) |
| `ReverseFutility` (confirmation run, no SPRT) | `v0` | `COMPLETE` | 400 | 187 / 110 / 103 | 60.5% | +74.1 ± 29.5 | N/A | 514.2 s | `v1` vs `v0` (`--seed 401`) |
| `LatePruning` | `v1` | `ACCEPT` | 1458 | 606 / 405 / 447 | 55.5% | +38.0 ± 15.2 | 3.009 | 1812.5 s | `v2` (`experiments/src-v2/`) |
| `SEE` | `v2` | `ACCEPT` | 976 | 444 / 249 / 283 | 58.2% | +57.8 ± 19.0 | 3.087 | 1193.4 s | `v3` (`experiments/src-v3/`) |
| `Mobility` | `v3` | `ACCEPT` | 1098 | 505 / 250 / 343 | 57.4% | +51.6 ± 18.2 | 2.955 | 1372.9 s | `v4` (`experiments/src-v4/`) |
| `KingSafety` | `v4` | `INCONCLUSIVE` (not accepted) | 2000 | 736 / 490 / 774 | 49.0% | -6.6 ± 13.2 | -0.999 | 2506.0 s | `experiments/rejected/KingSafety.patch` |

## 3. Cumulative Match & Bench Comparison (`final` = `v4` vs `v0`)

- **400-game match (`v4` vs `v0`, 50 ms/move, no SPRT)**:
  - **Games**: `400`
  - **W / D / L**: `259 / 90 / 51`
  - **Score**: `76.0%`
  - **Elo**: `+200.2 ± 33.3` (`453.6 s` wall time)
- **Bench comparison (10 positions at depth 6)**:
  - `v0` (3 runs): `686,874` nodes, `9,251,222`–`9,508,891` nps
  - `final` (`v4`, 3 runs): `77,819` nodes, `4,105,496`–`4,300,075` nps (`88.7%` fewer nodes to depth 6)
  - *Bench reliability note*: Because depth-6 bench finishes in only ~72–74 ms (`v0`) and ~18–19 ms (`v4`), runs this short are sensitive to timer resolution and OS scheduling jitter, so single-run NPS is noisy and not a stable standalone throughput benchmark. In addition, `v4` evaluates `Mobility` and `SEE` on fewer pruned nodes (`77,819` vs `686,874`), which lowers NPS while cutting time-to-depth-6 by roughly 4x.

## 4. `v5` (Skill Level 20) vs `v4` Full-Strength Regression Check

- **Date**: 2026-12-19
- **200-game match (`v5` with `Skill Level=20` vs `v4`, 50 ms/move, `concurrency=4`, `seed 8800`, no SPRT)**:
  - **Games**: `200`
  - **W / D / L**: `71 / 48 / 81`
  - **Score**: `47.5%`
  - **Elo**: `-17.4 ± 42.2` (`256.6 s` wall time) — error margin spans zero (`[-59.6, +24.8]`), showing no statistically significant difference at full strength.
- **Bench comparison (10 positions at depth 6)**:
  - `v5` (`engine/build-baselines/v5/engine`): `77,819` nodes @ `4,025,962` nps
  - `v4` (`engine/build-baselines/v4/engine`): `77,819` nodes @ `4,135,596` nps
  - Node counts match identically; single short depth-6 runs (~19 ms) are noisy for throughput comparison.

## 5. Exact Reproduction Commands

```bash
# Generate openings
.venv/bin/python tools/make_openings.py --seed 42

# Ablations (NullMove, LMR, Aspiration)
.venv/bin/python tools/match.py --engine1 ./engine/build-baselines/v0/engine --engine2 ./engine/build-baselines/v0/engine --openings data/openings.epd --concurrency 4 --movetime 50 --max-games 2000 --seed 101 --sprt 0 10 0.05 0.05 --my-option NullMove=true --opp-option NullMove=false
.venv/bin/python tools/match.py --engine1 ./engine/build-baselines/v0/engine --engine2 ./engine/build-baselines/v0/engine --openings data/openings.epd --concurrency 4 --movetime 50 --max-games 2000 --seed 102 --sprt 0 10 0.05 0.05 --my-option LMR=true --opp-option LMR=false
.venv/bin/python tools/match.py --engine1 ./engine/build-baselines/v0/engine --engine2 ./engine/build-baselines/v0/engine --openings data/openings.epd --concurrency 4 --movetime 50 --max-games 2000 --seed 103 --sprt 0 10 0.05 0.05 --my-option Aspiration=true --opp-option Aspiration=false

# Candidates (run after building each candidate against the prior baseline)
.venv/bin/python tools/match.py --engine1 ./engine/build/engine --engine2 ./engine/build-baselines/v0/engine --openings data/openings.epd --concurrency 4 --movetime 50 --max-games 2000 --seed 201 --sprt 0 5 0.05 0.05 --my-option ReverseFutility=true --opp-option ReverseFutility=false
.venv/bin/python tools/match.py --engine1 ./engine/build/engine --engine2 ./engine/build-baselines/v1/engine --openings data/openings.epd --concurrency 4 --movetime 50 --max-games 2000 --seed 202 --sprt 0 5 0.05 0.05 --my-option LatePruning=true --opp-option LatePruning=false
.venv/bin/python tools/match.py --engine1 ./engine/build/engine --engine2 ./engine/build-baselines/v2/engine --openings data/openings.epd --concurrency 4 --movetime 50 --max-games 2000 --seed 203 --sprt 0 5 0.05 0.05 --my-option SEE=true --opp-option SEE=false
.venv/bin/python tools/match.py --engine1 ./engine/build/engine --engine2 ./engine/build-baselines/v3/engine --openings data/openings.epd --concurrency 4 --movetime 50 --max-games 2000 --seed 204 --sprt 0 5 0.05 0.05 --my-option Mobility=true --opp-option Mobility=false
.venv/bin/python tools/match.py --engine1 ./engine/build/engine --engine2 ./engine/build-baselines/v4/engine --openings data/openings.epd --concurrency 4 --movetime 50 --max-games 2000 --seed 205 --sprt 0 5 0.05 0.05 --my-option KingSafety=true --opp-option KingSafety=false

# Confirmation run for ReverseFutility (400 games, no SPRT)
.venv/bin/python tools/match.py --engine1 ./engine/build-baselines/v1/engine --engine2 ./engine/build-baselines/v0/engine --openings data/openings.epd --concurrency 4 --movetime 50 --games 400 --seed 401

# Cumulative 400-game match
.venv/bin/python tools/match.py --engine1 ./engine/build/engine --engine2 ./engine/build-baselines/v0/engine --openings data/openings.epd --concurrency 4 --movetime 50 --games 400 --seed 301

# v5 (Skill Level=20) vs v4 regression check (200 games, no SPRT)
.venv/bin/python tools/match.py --engine1 engine/build-baselines/v5/engine --engine2 engine/build-baselines/v4/engine --my-option "Skill Level=20" --games 200 --movetime 50 --concurrency 4 --openings data/openings.epd --seed 8800 --log-jsonl logs/tuning.jsonl
```
