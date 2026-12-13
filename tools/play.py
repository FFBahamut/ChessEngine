"""Interactive human-vs-engine terminal chess interface."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

try:
    from .uci_client import UCIClient
except ImportError:
    from uci_client import UCIClient

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = ROOT_DIR / "engine" / "build" / "engine"

UNICODE_PIECES = {
    "P": "♙",
    "N": "♘",
    "B": "♗",
    "R": "♖",
    "Q": "♕",
    "K": "♔",
    "p": "♟",
    "n": "♞",
    "b": "♝",
    "r": "♜",
    "q": "♛",
    "k": "♚",
}


def render_unicode_board(board: object, perspective_white: bool = True) -> str:
    import chess  # type: ignore[import-not-found]

    assert isinstance(board, chess.Board)
    ranks = range(7, -1, -1) if perspective_white else range(8)
    files = range(8) if perspective_white else range(7, -1, -1)

    lines: list[str] = []
    for r in ranks:
        row = [f"{r + 1} "]
        for f in files:
            piece = board.piece_at(chess.square(f, r))
            row.append(UNICODE_PIECES[piece.symbol()] if piece else "·")
        lines.append(" ".join(row))
    file_labels = "a b c d e f g h" if perspective_white else "h g f e d c b a"
    lines.append("   " + file_labels)
    return "\n".join(lines)


def parse_user_move(board: object, text: str) -> object | None:
    import chess  # type: ignore[import-not-found]

    assert isinstance(board, chess.Board)
    try:
        move = board.parse_san(text)
        if move in board.legal_moves:
            return move
    except ValueError:
        pass
    try:
        move = chess.Move.from_uci(text.lower())
        if move in board.legal_moves:
            return move
    except ValueError:
        pass
    return None


def main(argv: list[str] | None = None) -> int:
    import chess  # type: ignore[import-not-found]

    parser = argparse.ArgumentParser(description="Play chess against ChessEngine in the terminal")
    parser.add_argument(
        "--engine",
        type=Path,
        default=Path(os.environ.get("CHESS_ENGINE", str(DEFAULT_ENGINE))),
    )
    parser.add_argument("--color", choices=["white", "black"], default="white")
    parser.add_argument("--movetime", type=int, default=500, help="Engine time per move (ms)")
    args = parser.parse_args(argv)

    human_color = chess.WHITE if args.color == "white" else chess.BLACK
    board = chess.Board()

    with UCIClient(args.engine) as client:
        client.uci()
        client.ucinewgame()

        while not board.is_game_over(claim_draw=True):
            print()
            print(render_unicode_board(board, perspective_white=(human_color == chess.WHITE)))

            if board.turn == human_color:
                raw = input("\nYour move (SAN/UCI, 'undo', 'quit'): ").strip()
                if raw.lower() in {"quit", "exit"}:
                    break
                if raw.lower() == "undo":
                    pops = min(2, len(board.move_stack))
                    for _ in range(pops):
                        board.pop()
                    if pops == 0:
                        print("Nothing to undo.")
                    continue
                move = parse_user_move(board, raw)
                if move is None:
                    print(f"Illegal or unrecognized move: {raw}")
                    continue
                board.push(move)
            else:
                moves_uci = [m.uci() for m in board.move_stack]
                client.position("startpos", moves_uci)
                res = client.go(movetime=args.movetime, timeout=30.0)
                move = chess.Move.from_uci(res.bestmove)
                san = board.san(move)
                board.push(move)
                print(f"\nEngine plays: {san} ({res.bestmove})")

        print()
        print(render_unicode_board(board, perspective_white=(human_color == chess.WHITE)))
        if board.is_game_over(claim_draw=True):
            print(f"\nGame over: {board.result(claim_draw=True)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
