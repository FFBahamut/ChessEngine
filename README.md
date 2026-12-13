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

See [docs/strength-results.md](docs/strength-results.md) for the full Stockfish strength ladder, commands, and caveats.

| Metric | Result |
| --- | --- |
| Perft suite (CPW depths 1-6 + 200 random playouts vs python-chess) | PASS (53 fast + 3 slow tests passed; 21/21 ASan fast perft passed) |
| Bench (`python3 tools/bench.py`, 10 positions @ depth 6) | 686,874 nodes, 4,371,697 nps |
| Match vs random-move player (depth 4, 20 games, 100 plies/side cap) | 20-0 (W/D/L: 20/0/0) |
| vs Stockfish 19 `UCI_Elo 1320` (100 ms/move, 20 games) | 20/0/0 (100.0%, +1600.0 ± 542.4 Elo) |
| vs Stockfish 19 `UCI_Elo 1500` (100 ms/move, 20 games) | 19/1/0 (97.5%, +636.4 ± 578.9 Elo) |
| vs Stockfish 19 `UCI_Elo 1700` (100 ms/move, 20 games) | 20/0/0 (100.0%, +1600.0 ± 542.4 Elo) |
| vs Stockfish 19 `UCI_Elo 1900` (100 ms/move, 20 games) | 14/4/2 (80.0%, +240.8 ± 192.1 Elo) |
| vs Stockfish 19 `UCI_Elo 1900` (100 ms/move, 40-game follow-up) | 35/2/3 (90.0%, +381.7 ± 243.2 Elo) |
