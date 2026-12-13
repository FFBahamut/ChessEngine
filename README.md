# ChessEngine

A C++17 UCI chess engine written from scratch (no third-party C++ libraries) with a Python tooling suite (`chesstools`) and `pytest` verification suite.

## Building

```bash
make -C engine          # Release binary -> engine/build/engine
make -C engine debug    # Debug binary   -> engine/build-debug/engine
make -C engine asan     # ASan/UBSan     -> engine/build-asan/engine
make -C engine clean    # Remove debug/asan builds and *.o/*.dSYM (keeps release binary)
make -C engine distclean
```

## Subcommands

- `./engine/build/engine perft <depth> [fen]`
- `./engine/build/engine divide <depth> [fen]`
- `./engine/build/engine eval [fen]`
- `./engine/build/engine bench`
- `./engine/build/engine selftest`
- `./engine/build/engine` (UCI mode over stdin/stdout)

## Results

See [docs/strength-results.md](docs/strength-results.md) for the Stockfish strength ladder (measured on the original `v0` baseline; later tuning produced `v4`) and [docs/tuning-log.md](docs/tuning-log.md) for the SPRT ablation and tuning log.

> **Notes**: The `v4` vs `v0` gain (`+200.2 ± 33.3` Elo) comes from `400` self-play games at `50 ms` per move; SPRT early stopping tends to overestimate single-feature Elo gains, and the Stockfish results below are for the original `v0` version before later tuning produced `v4`.

| Metric | Result |
| --- | --- |
| Perft suite (CPW depths 1-6 + 200 random playouts vs python-chess) | PASS (57 fast + 3 slow tests passed; 21/21 ASan fast perft passed) |
| Bench (`python3 tools/bench.py`, 10 positions @ depth 6) | `v0`: 686,874 nodes (9,251,222–9,508,891 nps over 3 runs); `v4`: 77,819 nodes (4,105,496–4,300,075 nps over 3 runs) |
| Cumulative tuning gain (`v4` vs `v0`, 400 self-play games @ 50 ms/move) | 259/90/51 (76.0%, +200.2 ± 33.3 Elo; accepted: ReverseFutility, LatePruning, SEE, Mobility; rejected/inconclusive: KingSafety) |
| Match vs random-move player (`v0`, depth 4, 20 games, 100 plies/side cap) | 20-0 (W/D/L: 20/0/0) |
| `v0` vs Stockfish 19 `UCI_Elo 1320` (100 ms/move, 20 games) | 20/0/0 (100.0%, +1600.0 ± 542.4 Elo) |
| `v0` vs Stockfish 19 `UCI_Elo 1500` (100 ms/move, 20 games) | 19/1/0 (97.5%, +636.4 ± 578.9 Elo) |
| `v0` vs Stockfish 19 `UCI_Elo 1700` (100 ms/move, 20 games) | 20/0/0 (100.0%, +1600.0 ± 542.4 Elo) |
| `v0` vs Stockfish 19 `UCI_Elo 1900` (100 ms/move, 20 games) | 14/4/2 (80.0%, +240.8 ± 192.1 Elo) |
| `v0` vs Stockfish 19 `UCI_Elo 1900` (100 ms/move, 40-game follow-up) | 35/2/3 (90.0%, +381.7 ± 243.2 Elo) |
| `v4` vs Stockfish 19 `UCI_Elo 1900` (100 ms/move, 40 games, control) | 37/3/0 (96.2%, +563.7 ± 585.8 Elo) |
| `v4` vs Stockfish 19 `UCI_Elo 2100` (100 ms/move, 40 games) | 32/6/2 (87.5%, +338.0 ± 155.7 Elo) |
| `v4` vs Stockfish 19 `UCI_Elo 2300` (100 ms/move, 40 games) | 33/4/3 (87.5%, +338.0 ± 175.7 Elo) |
| `v4` vs Stockfish 19 `UCI_Elo 2500` (100 ms/move, 40 games) | 29/5/6 (78.8%, +227.6 ± 129.9 Elo) |
| `v4` vs Stockfish 19 `UCI_Elo 2700` (100 ms/move, 40 games) | 14/11/15 (48.8%, -8.7 ± 93.9 Elo) |
| `v4` vs Stockfish 19 `UCI_Elo 2700` (100 ms/move, 100-game follow-up) | 32/40/28 (52.0%, +13.9 ± 53.2 Elo) |
