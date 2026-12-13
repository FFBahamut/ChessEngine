# ChessEngine Architecture

## Engine Modules (`engine/src/`)

- `bitboard`: `uint64_t` bitboard primitives, square/file/rank helpers, popcount, bitscan, and shared types (`Color`, `PieceType`, `Piece`, `Square`, `Move`, `UndoInfo`).
- `attacks`: Precomputed pawn, knight, and king attack tables plus magic bitboards for bishops and rooks (magic multipliers discovered at startup via deterministic PRNG search).
- `zobrist`: Deterministic PRNG-generated Zobrist keys for pieces, side to move, castling rights, and en passant file.
- `position`: Board state (piece and occupancy bitboards, mailbox array, castling rights, en passant square, halfmove clock, fullmove number), FEN parsing/export, incremental Zobrist hashing, incremental game phase, `make_move` / `unmake_move` with an undo stack, and draw detection (threefold repetition, fifty-move rule, insufficient material).
- `movegen`: Full legal move generation (pseudo-legal generation + legality verification / pinned-piece and check handling, castling through-check, en passant pinned-pawn edge case, promotions) plus `perft` and `divide`.
- `evaluate`: Tapered evaluation (middlegame/endgame material + piece-square tables, bishop pair, passed/doubled/isolated pawns, rook on open/semi-open file) with exact color-flip symmetry.
- `tt`: Fixed-size power-of-two transposition table storing key, depth, bound, score (with mate-ply adjustment), and best move.
- `search`: Iterative-deepening negamax alpha-beta with aspiration windows, null-move pruning, late move reductions, check extensions, quiescence search, move ordering (TT, MVV-LVA, killers, history), and draw detection.
- `timeman`: Time management for `wtime`/`btime`/`winc`/`binc`/`movetime` and atomic stop support.
- `uci`: UCI protocol loop (`uci`, `isready`, `ucinewgame`, `position`, `go`, `stop`, `quit`, `setoption`).
- `main`: CLI subcommands (`perft`, `divide`, `bench`, `selftest`) and UCI entrypoint.

## Python Tooling (`tools/`, package `chesstools`)

- `uci_client.py`: Context-managed UCI subprocess wrapper with timeouts.
- `perft_check.py`: Compares `divide` and legal moves against `python-chess` on standard perft positions and random playouts.
- `bench.py`: Runs `engine bench` and reports total nodes and NPS.
- `match.py`: Runs N-game alternating-color UCI matches over opening FENs with W/D/L, Elo estimate, and optional PGN output.
- `sprt.py`: Sequential Probability Ratio Test (SPRT) for comparing engine builds.
- `play.py`: Interactive terminal human-vs-engine interface with Unicode board, SAN/coordinate input, and undo.

## Web Architecture (`web/`)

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
+-------------------------------------------------------------------+
```
