"""Compare engine divide output and legal moves against python-chess."""

from __future__ import annotations

import argparse
import os
import random
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = ROOT_DIR / "engine" / "build" / "engine"

PERFT_POSITIONS: list[tuple[str, str, int]] = [
    ("startpos", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", 3),
    ("kiwipete", "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq -", 3),
    ("pos3", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - -", 3),
    ("pos4", "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", 3),
    ("pos5", "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", 3),
]


def run_engine_divide(engine_path: Path, fen: str, depth: int) -> dict[str, int]:
    proc = subprocess.run(
        [str(engine_path), "divide", str(depth), fen],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    divide_map: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line or line.startswith("Nodes searched:"):
            continue
        if ":" in line:
            move_str, count_str = line.split(":", 1)
            divide_map[move_str.strip()] = int(count_str.strip())
    return divide_map


def python_chess_perft(board: object, depth: int) -> int:
    if depth <= 0:
        return 1
    if depth == 1:
        return len(list(board.legal_moves))  # type: ignore[attr-defined]
    total = 0
    for move in board.legal_moves:  # type: ignore[attr-defined]
        board.push(move)  # type: ignore[attr-defined]
        total += python_chess_perft(board, depth - 1)
        board.pop()  # type: ignore[attr-defined]
    return total


def python_chess_divide(board: object, depth: int) -> dict[str, int]:
    result: dict[str, int] = {}
    for move in board.legal_moves:  # type: ignore[attr-defined]
        board.push(move)  # type: ignore[attr-defined]
        nodes = 1 if depth <= 1 else python_chess_perft(board, depth - 1)
        board.pop()  # type: ignore[attr-defined]
        result[move.uci()] = nodes
    return result


def check_against_python_chess(
    engine_path: Path,
    playouts: int = 200,
    seed: int = 42,
) -> tuple[bool, str]:
    try:
        import chess  # type: ignore[import-not-found]
    except ImportError as exc:
        return True, f"SKIPPED: python-chess is not installed ({exc})"

    for name, fen, depth in PERFT_POSITIONS:
        board = chess.Board(fen)
        eng_div = run_engine_divide(engine_path, fen, depth)
        ref_div = python_chess_divide(board, depth)
        if eng_div != ref_div:
            return False, (
                f"Divide mismatch on {name} at depth {depth}:\n"
                f"  engine-only={set(eng_div) - set(ref_div)}\n"
                f"  ref-only={set(ref_div) - set(eng_div)}\n"
                f"  diffs={{m: (eng_div.get(m), ref_div.get(m)) "
                f"for m in set(eng_div) & set(ref_div) if eng_div[m] != ref_div[m]}}"
            )

    rng = random.Random(seed)
    checked = 0
    while checked < playouts:
        board = chess.Board()
        plies = rng.randint(1, 60)
        for _ in range(plies):
            legal = list(board.legal_moves)
            if not legal or board.is_game_over():
                break
            board.push(rng.choice(legal))
            if checked >= playouts:
                break
            fen = board.fen(en_passant="fen")
            eng_div = run_engine_divide(engine_path, fen, 1)
            ref_moves = {m.uci(): 1 for m in board.legal_moves}
            if eng_div != ref_moves:
                return False, (
                    f"Legal move mismatch on random playout FEN '{fen}':\n"
                    f"  engine-only={set(eng_div) - set(ref_moves)}\n"
                    f"  ref-only={set(ref_moves) - set(eng_div)}"
                )
            checked += 1

    return (
        True,
        f"OK: verified {len(PERFT_POSITIONS)} divide positions and {checked} random positions",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify engine perft/movegen against python-chess")
    parser.add_argument(
        "--engine",
        type=Path,
        default=Path(os.environ.get("CHESS_ENGINE", str(DEFAULT_ENGINE))),
        help="Path to engine binary",
    )
    parser.add_argument("--playouts", type=int, default=200, help="Number of random positions")
    parser.add_argument("--seed", type=int, default=42, help="PRNG seed for playouts")
    args = parser.parse_args(argv)

    ok, msg = check_against_python_chess(args.engine, playouts=args.playouts, seed=args.seed)
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
