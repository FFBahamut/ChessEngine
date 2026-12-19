<p align="center">
  <img src="docs/images/logo.svg" width="128" height="128" alt="ChessEngine logo">
</p>

<h1 align="center">ChessEngine</h1>

<p align="center">
  <strong>A UCI chess engine in C++17 with a Python test lab and a local web board.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/C%2B%2B-17-00599C?style=flat-square&logo=cplusplus" alt="C++17">
  <img src="https://img.shields.io/badge/Python-3.12%2B%20(tested%20on%203.14)-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+ (tested on 3.14)">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-green?style=flat-square" alt="License: MIT"></a>
</p>

## ♔ What it is

ChessEngine is a standalone UCI chess engine written from scratch in C++17 with zero third-party dependencies. Alongside the engine binary (`v4`), the repository includes a Python tooling suite (`tools/`) for perft verification, automated matches, and SPRT testing, plus a local browser interface (`web/`) for playing and analysing positions. `python-chess` is used strictly as a dev-tool test oracle and as the rules layer inside `web/`; the C++ engine has no external dependencies.

## ♕ Highlights

- **Verified move generation**: Perft matches Chess Programming Wiki counts through start-position depth 6 (`119,060,324` nodes) and cross-checks `divide` output against `python-chess`.
- **Magic bitboards from scratch**: Bishop and rook magics are discovered at startup via a deterministic fixed-seed PRNG search rather than copied tables.
- **Alpha-beta search & tapered eval**: Iterative deepening, transposition table, aspiration windows, null-move pruning, late move reductions, reverse futility pruning, late-move pruning, static exchange evaluation (SEE), check extensions, quiescence search, and symmetric tapered evaluation with mobility.
- **SPRT-validated tuning**: Four accepted improvements (`v0` to `v4`) gained `+200.2 ± 33.3` Elo over 400 self-play games at 50 ms per move.
- **Sanitizer-clean**: Builds with `-Wall -Wextra -Werror` and passes AddressSanitizer/UBSanitizer runs without findings.

## ♖ See it in action

<p align="center">
  <img src="docs/images/replay.svg" width="560" alt="Replay of an example game, ChessEngine v4 (White) vs v0 (Black), drawn like the web app's board with its eval bar">
</p>

<p align="center">
  <em>One example game of ChessEngine v4 (White) vs v0 (Black) at fixed depth 6, stopped at 120 plies. Eval bar: v4 at depth 6. Not a measured result.</em>
</p>

<p align="center">
  <img src="docs/images/uci-demo.svg" alt="Animated UCI depth 8 terminal session">
</p>

**How these animations are made:** Pure-CSS vector SVGs drawn with the web app's own board colours, glyphs, and eval-bar formula from [docs/images/example-game.json](docs/images/example-game.json) (scored per ply via `evals`) and one captured engine run via `.venv/bin/python tools/make_readme_assets.py all` and `.venv/bin/python tools/make_readme_assets.py evals` (no `<script>`, external fonts, or remote assets).

<details>
<summary>Expand copy-pasteable text captures (UCI depth 8 and perft 5)</summary>

Real terminal captures from `./engine/build/engine` (UCI preamble/depths 1–3 trimmed):

```text
$ printf "uci\nisready\nposition startpos\ngo depth 8\nquit\n" | ./engine/build/engine
id name ChessEngine
...
option name Hash type spin default 16 min 1 max 1024
option name Threads type spin default 1 min 1 max 1
option name NullMove type check default true
option name LMR type check default true
option name Aspiration type check default true
option name ReverseFutility type check default true
option name LatePruning type check default true
option name SEE type check default true
option name Mobility type check default true
option name KingSafety type check default false
uciok
readyok
info depth 4 seldepth 7 score cp 21 nodes 1153 nps 1153 time 0 pv g1f3 e7e6 d2d4 b8c6
info depth 5 seldepth 9 score cp 47 nodes 2530 nps 2530000 time 1 pv g1f3 g8f6 d2d4 d7d5 b1c3
info depth 6 seldepth 11 score cp 7 nodes 7943 nps 1985750 time 4 pv e2e4 d7d5 e4d5 g8f6 b1c3 f6d5
info depth 7 seldepth 18 score cp 50 nodes 16281 nps 2035125 time 8 pv g1f3 g8f6 d2d4 d7d5 b1c3 b8c6 ...
info depth 8 seldepth 17 score cp 20 nodes 31778 nps 1986125 time 16 pv e2e4 d7d5 e4e5 e7e6 d2d4 b8c6 ...
bestmove e2e4
```

```text
$ ./engine/build/engine perft 5
Nodes: 4865609 (29.74 ms)
```

</details>

## ♗ Screenshots

> **Screenshot pending:** run `.venv/bin/python -m web`, play a move and save a screenshot to `docs/images/web.png`.

## ♘ Quick start

```bash
git clone https://github.com/FFBahamut/ChessEngine.git
cd ChessEngine
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt -r requirements-web.txt
make -C engine
```

| You want | Command |
| :--- | :--- |
| Play in the browser | `.venv/bin/python -m web` then open `http://127.0.0.1:8000` |
| Play in the terminal | `.venv/bin/python tools/play.py --movetime 1000` |
| Use in a chess GUI | Point your UCI GUI at `engine/build/engine` *(GUI integration not tested here; only scripted UCI tests and the Python match runner were)* |
| Run the tests | `.venv/bin/python -m pytest tests/ -q -W error` |
| Run a match | `.venv/bin/python tools/match.py --engine1 engine/build/engine --engine2 <path> --games 20 --movetime 100` |
| Run perft | `./engine/build/engine perft 5` |
| Run bench | `.venv/bin/python tools/bench.py` |

## ♙ How strong is it

In self-play over 400 games at 50 ms per move (`data/openings.epd`, `seed 42`), **v4** scored `259W / 90D / 51L` (**76.0%**, `+200.2 ± 33.3` Elo) against **v0**.

Against Stockfish 19 (`UCI_LimitStrength=true`) at fixed **100 ms per move** (`Threads=1`, `Hash=16`, colour-swapped pairs over `data/openings.epd`), **v4** performed as follows (see [docs/strength-results.md](docs/strength-results.md) for the earlier **v0** baseline, where `v0` scored `35W / 2D / 3L`, `90.0%`, `+381.7 ± 243.2` over 40 games at `UCI_Elo 1900`):

| Stockfish `UCI_Elo` | Games | W / D / L | Score | Elo diff vs SF |
| :--- | ---: | :--- | ---: | ---: |
| 1900 (control) | 40 | 37 / 3 / 0 | 96.2% | +563.7 ± 585.8 |
| 2100 | 40 | 32 / 6 / 2 | 87.5% | +338.0 ± 155.7 |
| 2300 | 40 | 33 / 4 / 3 | 87.5% | +338.0 ± 175.7 |
| 2500 | 40 | 29 / 5 / 6 | 78.8% | +227.6 ± 129.9 |
| 2700 | 40 | 14 / 11 / 15 | 48.8% | -8.7 ± 93.9 |
| 2700 (follow-up) | 100 | 32 / 40 / 28 | 52.0% | +13.9 ± 53.2 |

Roughly equal to Stockfish at `UCI_Elo ~2700` at 0.1 s per move.

> [!NOTE]
> `UCI_Elo` is calibrated by Stockfish at much longer time controls, so this is only a rough 0.1 s/move indicator and **not** a FIDE, USCF, or Lichess rating. Small game counts yield wide error margins, SPRT early stopping tends to overestimate single-feature gains, and `v0` vs `v4` control runs used different opening setups and seeds. On 3 runs of `tools/bench.py` (10 positions at depth 6), `v4` visited `77,819` nodes (`4,105,496–4,300,075` nps) vs `v0`'s `686,874` nodes (`9,251,222–9,508,891` nps) because tighter pruning reduces the depth-6 tree to ~80 ms per bench run.

## ♟ How it was tested

- **Perft & move generation**: Exact node counts verified on Chess Programming Wiki positions (including start position depth 6 = `119,060,324`, Kiwipete, and positions 3–5), plus `tools/perft_check.py` comparing `divide` and legal moves against `python-chess` on standard positions and 200 random playouts.
- **State & symmetry**: `engine selftest` verifies incremental Zobrist hashing against from-scratch hashing across random make/unmake sequences; pytest checks FEN round-trips, castling/en passant/promotion/pin rules, forced mates, and evaluation colour-flip symmetry.
- **Sanitizers & gameplay**: ASan + UBSan builds (`make -C engine asan`) run the perft suite with zero findings; `v0` defeated a random-move opponent `20–0` at depth 4; every search/eval patch ran SPRT self-play at 50 ms per move.

## ♔ Tuning journey

Ablations used SPRT `[0, 10]` and new candidates used SPRT `[0, 5]` at 50 ms/move (`Threads=1`, `Hash=16`). `KingSafety` finished `INCONCLUSIVE` and was left disabled (`default false`). Full details and commands are in [docs/tuning-log.md](docs/tuning-log.md).

| Experiment | Kind | Decision | Games | W / D / L | Score | Elo +/- margin |
| :--- | :--- | :--- | ---: | :--- | ---: | ---: |
| `NullMove` | Ablation | ACCEPT | 434 | 202 / 110 / 122 | 59.2% | +64.8 ± 28.6 |
| `LMR` | Ablation | ACCEPT | 602 | 282 / 128 / 192 | 57.5% | +52.3 ± 24.9 |
| `Aspiration` | Ablation | ACCEPT | 858 | 354 / 237 / 267 | 55.1% | +35.4 ± 19.9 |
| `ReverseFutility` (`v0 -> v1`) | Candidate | ACCEPT | 810 | 381 / 203 / 226 | 59.6% | +67.3 ± 21.0 |
| `ReverseFutility` (confirm, no SPRT) | Confirmation | COMPLETE | 400 | 187 / 110 / 103 | 60.5% | +74.1 ± 29.5 |
| `LatePruning` (`v1 -> v2`) | Candidate | ACCEPT | 1458 | 606 / 405 / 447 | 55.5% | +38.0 ± 15.2 |
| `SEE` (`v2 -> v3`) | Candidate | ACCEPT | 976 | 444 / 249 / 283 | 58.2% | +57.8 ± 19.0 |
| `Mobility` (`v3 -> v4`) | Candidate | ACCEPT | 1098 | 505 / 250 / 343 | 57.4% | +51.6 ± 18.2 |
| `KingSafety` (`v4`) | Candidate | INCONCLUSIVE | 2000 | 736 / 490 / 774 | 49.0% | -6.6 ± 13.2 |

## ♕ Architecture

<details>
<summary>Expand web architecture diagram and repository layout</summary>

```text
+-------------------------------------------------------------------+
| Browser (Vanilla HTML/CSS/JS, Unicode glyphs, no CDN/build step)  |
|  - Click / drag-and-drop board, SAN/UCI box, eval bar, analysis   |
+-------------------------------+-----------------------------------+
                                | HTTP JSON + WS /ws/analyze
                                | (127.0.0.1:8000, Origin & CSP)
+-------------------------------v-----------------------------------+
| FastAPI App (web/app.py)                                          |
|  - Security middleware (Origin check, 64KB cap, CSP/nosniff)      |
|  - GameStore (web/games.py): python-chess rules, 20 games, 1h TTL |
+-------------------------------+-----------------------------------+
                                | async UCI stdio (asyncio Semaphore(2))
+-------------------------------v-----------------------------------+
| UCIEngineBridge (web/engine_bridge.py)                            |
|  - <=2 pooled C++ subprocesses (engine/build/engine)               |
|  - Hard caps, timeout stop/kill, legal-move check, 1x restart     |
+-------------------------------+-----------------------------------+
```

```text
ChessEngine/
├── data/
│   └── openings.epd
├── docs/
│   ├── ARCHITECTURE.md
│   ├── strength-results.md
│   ├── tuning-log.md
│   └── images/
│       └── logo.svg
├── engine/
│   ├── Makefile
│   └── src/                 # attacks, bitboard, evaluate, main, movegen,
│                            # position, search, timeman, tt, uci, zobrist
├── tests/
│   ├── test_eval_and_search.py
│   ├── test_perft.py
│   ├── test_position.py
│   ├── test_tools.py
│   ├── test_web_api.py
│   ├── test_web_integration.py
│   └── test_web_ws.py
├── tools/
│   ├── bench.py
│   ├── make_openings.py
│   ├── match.py
│   ├── perft_check.py
│   ├── play.py
│   ├── sprt.py
│   └── uci_client.py
├── web/
│   ├── __main__.py
│   ├── app.py
│   ├── engine_bridge.py
│   ├── games.py
│   ├── models.py
│   └── static/              # index.html, app.js, style.css
├── pyproject.toml
├── requirements-dev.txt
├── requirements-web.txt
└── README.md
```

</details>

## ♖ Web app

The local web interface (`python -m web`) provides a responsive board with click/drag-and-drop, SAN/UCI move input, promotion picker, evaluation bar, depth/nps/PV readout, PGN/FEN export, and a live `/ws/analyze` free-analysis mode. Move and capture sounds are synthesized in the browser (no audio files), with a mute toggle and volume slider. Rules, SAN, and PGN handling stay in `web/` via `python-chess`; engine path is read from `CHESS_ENGINE_PATH` (default `engine/build/engine`).

The web app uses **8 calibrated difficulty levels** (replacing the earlier 1–5 scale; default is **4 — Club**). Below level 8 (**Maximum**), the evaluation bar and engine depth/NPS readout stay hidden unless **Show engine info** is enabled.

| Level | Name | `Skill Level` | Search cap | Stockfish 19 0.1 s/move indicator |
| :--- | :--- | ---: | :--- | :--- |
| 1 | Beginner | 0 | `movetime 100` ms (engine depth 1, 15 ms cap) | below 1320, not measured |
| 2 | Casual | 4 | `movetime 100` ms (engine ~depth 2, 27 ms cap) | below 1320, not measured |
| 3 | Improver | 7 | `movetime 100` ms (engine ~depth 3, 40 ms cap) | ~1421 `UCI_Elo` (wide margin) |
| 4 | Club *(default)* | 10 | `movetime 100` ms (engine depth 4, 55 ms cap) | ~1486 `UCI_Elo` (wide margin) |
| 5 | Strong club | 13 | `movetime 100` ms (engine ~depth 5, 79 ms cap) | ~2000 `UCI_Elo` (wide margin) |
| 6 | Advanced | 16 | `movetime 100` ms (engine ~depth 6, 108 ms cap) | ~2060 `UCI_Elo` (wide margin) |
| 7 | Expert | 19 | `movetime 100` ms (engine ~depth 8, 147 ms cap) | ~2518 `UCI_Elo` (wide margin) |
| 8 | Maximum | 20 | `movetime 2000` ms (unhandicapped) | above 2700, not measured |

**UCI strength options:** `Skill Level` (`0..20`, default `20` = full unhandicapped strength) interpolates depth/node/time caps and root candidate sampling across anchors; `SkillSeed` (`0..2147483647`, default `0` = clock-based) makes root sampling deterministic when non-zero; `UCI_LimitStrength` (`check`, default `false`) and `UCI_Elo` (`spin`, default `2000`, `min 1421`, `max 2518`, calibrated at 100 ms/move against Stockfish 19) map target Elo to `Skill Level` and take precedence over `Skill Level` when `UCI_LimitStrength` is `true`. See [docs/difficulty.md](docs/difficulty.md) for the full parameter table and calibration methodology.

**Warning: this web app is local-only and must NOT be exposed to the internet.** Every move or analysis request spawns CPU work on the engine. It binds strictly to `127.0.0.1` (default port `8000`, optional `--port`), enforces `Origin` checks, strict CSP/security headers, a 64 KB body cap, at most 2 engine processes / 2 concurrent searches (`movetime <= 5000` ms, `depth <= 20`, analysis `<= 60` s), and makes zero outbound network calls at runtime. Public hosting would require rate limiting, authentication, and container isolation.

## ♗ Commands

<details>
<summary>Expand Makefile targets, engine CLI, Python tools, and test commands</summary>

| Component | Command | Purpose |
| :--- | :--- | :--- |
| Build release | `make -C engine` | Builds `engine/build/engine` (`-O3`) |
| Build debug | `make -C engine debug` | Builds `engine/build-debug/engine` (`-O0 -g`) |
| Build sanitizers | `make -C engine asan` | Builds `engine/build-asan/engine` (ASan + UBSan) |
| Clean objects | `make -C engine clean` | Removes debug/asan builds, `*.o`, `*.dSYM` (keeps release & baselines) |
| Distclean | `make -C engine distclean` | Removes all engine build outputs and baselines |
| Engine perft | `./engine/build/engine perft <depth> [fen]` | Counts leaf nodes to depth |
| Engine divide | `./engine/build/engine divide <depth> [fen]` | Per-move leaf counts |
| Engine bench | `./engine/build/engine bench` | Searches 10 fixed positions at depth 6 |
| Engine selftest | `./engine/build/engine selftest` | Verifies incremental vs fresh Zobrist hashes |
| Perft oracle | `.venv/bin/python tools/perft_check.py [--playouts N]` | Cross-checks `divide` against `python-chess` |
| Bench runner | `.venv/bin/python tools/bench.py [--engine PATH]` | Prints bench total nodes and NPS |
| Match runner | `.venv/bin/python tools/match.py --engine1 A --engine2 B ...` | Alternating-colour matches, Elo, SPRT, JSONL/PGN |
| SPRT runner | `.venv/bin/python tools/sprt.py --engine2 PATH ...` | Standalone SPRT test wrapper |
| Opening generator | `.venv/bin/python tools/make_openings.py` | Generates `data/openings.epd` |
| Terminal play | `.venv/bin/python tools/play.py [--color {white,black}] [--movetime MS]` | Human vs engine CLI board |
| Web server | `.venv/bin/python -m web [--port PORT]` | Serves local web UI on `127.0.0.1` |
| Unit & web tests | `.venv/bin/python -m pytest tests/ -q -W error` | Runs default test suite (skips `@pytest.mark.slow`) |
| Slow perft tests | `.venv/bin/python -m pytest tests/ -m slow -q` | Runs depth 5–6 perft suite |
| Linter | `.venv/bin/ruff check .` | Runs Ruff static checks |

</details>

## ♘ Limitations and ideas

- **Not included**: opening book, endgame tablebases, multi-threading (`Threads` fixed at `1`), and pondering.
- **Pending tuning**: `KingSafety` tested `INCONCLUSIVE` and remains off by default; absolute rating outside fast 0.1 s/move self-play and Stockfish ladders is not measured.

## ♙ Privacy

Neither the C++ engine nor the local web app uses accounts, telemetry, analytics, CDNs, external fonts, or outbound network requests.

## ♟ Credits

- **Chess Programming Wiki** for the standard perft test positions and expected node counts.
- **python-chess** for serving as the Python dev-tool test oracle and the rules/PGN layer in `web/`.
- **Stockfish** as an external reference opponent for the strength ladder (not included or bundled).

## ♔ License

MIT License — see [LICENSE](LICENSE).

## ♕ More

- [Architecture notes](docs/ARCHITECTURE.md)
- [Tuning log](docs/tuning-log.md)
- [Strength ladder results](docs/strength-results.md)
- [Difficulty & calibration model](docs/difficulty.md)
