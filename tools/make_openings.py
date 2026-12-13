"""Generate balanced, unique opening positions in EPD/FEN format."""

from __future__ import annotations

import argparse
import os
import random
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = ROOT_DIR / "engine" / "build" / "engine"
DEFAULT_OUTPUT = ROOT_DIR / "data" / "openings.epd"

EVAL_RE = re.compile(r"Eval:\s*(-?\d+)")


def eval_fen_with_engine(engine_path: Path, fen: str) -> int:
    proc = subprocess.run(
        [str(engine_path), "eval", fen],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    match = EVAL_RE.search(proc.stdout)
    if match is None:
        raise RuntimeError(f"Unexpected eval output for '{fen}': {proc.stdout!r}")
    return int(match.group(1))


def generate_openings(
    *,
    count: int = 300,
    plies: int = 8,
    max_abs_eval: int = 120,
    seed: int = 42,
    eval_fn: Callable[[str], int],
) -> list[str]:
    import chess  # type: ignore[import-not-found]

    rng = random.Random(seed)
    seen_epd: set[str] = set()
    openings: list[str] = []

    while len(openings) < count:
        board = chess.Board()
        ok = True
        for _ in range(plies):
            legal = list(board.legal_moves)
            if not legal or board.is_game_over():
                ok = False
                break
            board.push(rng.choice(legal))
        if not ok or board.is_game_over():
            continue

        epd_key = board.epd()
        if epd_key in seen_epd:
            continue

        fen = board.fen()
        score = eval_fn(fen)
        if abs(score) <= max_abs_eval:
            seen_epd.add(epd_key)
            openings.append(fen)

    return openings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate balanced random chess openings")
    parser.add_argument(
        "--engine",
        type=Path,
        default=Path(os.environ.get("CHESS_ENGINE", str(DEFAULT_ENGINE))),
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--plies", type=int, default=8)
    parser.add_argument("--max-eval", type=int, default=120)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)

    openings = generate_openings(
        count=args.count,
        plies=args.plies,
        max_abs_eval=args.max_eval,
        seed=args.seed,
        eval_fn=lambda fen: eval_fen_with_engine(args.engine, fen),
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(openings) + "\n", encoding="utf-8")
    print(f"Wrote {len(openings)} unique openings to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
