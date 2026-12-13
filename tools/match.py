"""Run a multi-game UCI match between two engines with Elo estimation and PGN output."""

from __future__ import annotations

import argparse
import math
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

try:
    from .uci_client import UCIClient
except ImportError:
    from uci_client import UCIClient

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = ROOT_DIR / "engine" / "build" / "engine"

OPENING_FENS: list[str] = [
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
    "rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
    "rnbqkbnr/ppp1pppp/8/3p4/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2",
    "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3",
    "rnbqkbnr/pppp1ppp/4p3/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
    "rnbqkbnr/pp1ppppp/2p5/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
    "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3",
    "rnbqkb1r/pppppp1p/5np1/8/2PP4/8/PP2PPPP/RNBQKBNR w KQkq - 0 3",
    "rnbqkbnr/pppppppp/8/8/2P5/8/PP1PPPPP/RNBQKBNR b KQkq - 0 1",
    "rnbqkbnr/pp2pppp/2p5/3p4/2PP4/8/PP2PPPP/RNBQKBNR w KQkq - 0 3",
    "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
]

SPIN_OPTION_RE = re.compile(
    r"^option\s+name\s+(.+?)\s+type\s+spin\b.*?\bmin\s+(-?\d+)\s+max\s+(-?\d+)\b"
)


@dataclass
class PGNRecord:
    headers: dict[str, str] = field(default_factory=dict)
    movetext: str = ""

    def format(self) -> str:
        lines = [f'[{k} "{v}"]' for k, v in self.headers.items()]
        lines.append("")
        lines.append(self.movetext)
        return "\n".join(lines)


@dataclass
class MatchSummary:
    wins: int = 0
    draws: int = 0
    losses: int = 0
    elo: float = 0.0
    error_margin: float = 0.0

    @property
    def games(self) -> int:
        return self.wins + self.draws + self.losses

    @property
    def score_pct(self) -> float:
        if self.games == 0:
            return 0.0
        return 100.0 * (self.wins + 0.5 * self.draws) / self.games


def parse_uci_spin_ranges(uci_lines: list[str]) -> dict[str, tuple[int, int]]:
    ranges: dict[str, tuple[int, int]] = {}
    for line in uci_lines:
        match = SPIN_OPTION_RE.match(line.strip())
        if match:
            name = match.group(1).strip()
            min_v = int(match.group(2))
            max_v = int(match.group(3))
            ranges[name.lower()] = (min_v, max_v)
    return ranges


def clamp_option_value(
    name: str,
    value: object,
    spin_ranges: dict[str, tuple[int, int]],
) -> object:
    key = name.strip().lower()
    if key not in spin_ranges:
        return value
    min_v, max_v = spin_ranges[key]
    try:
        num = int(str(value).strip())
    except ValueError:
        return value
    return max(min_v, min(max_v, num))


def parse_option_args(items: list[str]) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"Invalid option '{item}': expected Name=Value")
        name, value = item.split("=", 1)
        name = name.strip()
        value = value.strip()
        if not name:
            raise ValueError(f"Invalid option '{item}': empty option name")
        parsed[name] = value
    return parsed


def score_to_elo(score: float) -> float:
    clamped = min(max(score, 1e-4), 1.0 - 1e-4)
    return -400.0 * math.log10(1.0 / clamped - 1.0)


def elo_and_margin(wins: int, draws: int, losses: int) -> tuple[float, float]:
    total = wins + draws + losses
    if total == 0:
        return 0.0, 0.0
    score = (wins + 0.5 * draws) / total
    elo = score_to_elo(score)
    variance = (
        wins * (1.0 - score) ** 2 + draws * (0.5 - score) ** 2 + losses * (0.0 - score) ** 2
    ) / total
    se = math.sqrt(variance / total) if variance > 0 else 0.5 / total
    lo = score_to_elo(score - 1.96 * se)
    hi = score_to_elo(score + 1.96 * se)
    return elo, 0.5 * (hi - lo)


def _format_movetext(start_board: object, san_moves: list[str], result: str) -> str:
    import chess  # type: ignore[import-not-found]

    assert isinstance(start_board, chess.Board)
    parts: list[str] = []
    move_num = start_board.fullmove_number
    turn = start_board.turn

    for idx, san in enumerate(san_moves):
        if turn == chess.WHITE:
            parts.append(f"{move_num}. {san}")
        else:
            if idx == 0:
                parts.append(f"{move_num}... {san}")
            else:
                parts.append(san)
            move_num += 1
        turn = not turn
    parts.append(result)
    return " ".join(parts)


def play_single_game(
    white_client: UCIClient,
    black_client: UCIClient,
    opening_fen: str,
    *,
    movetime_ms: int | None = 100,
    depth: int | None = None,
    max_plies: int = 200,
) -> tuple[float, str, PGNRecord]:
    import chess  # type: ignore[import-not-found]

    start_board = chess.Board(opening_fen)
    board = start_board.copy()
    moves_uci: list[str] = []
    san_moves: list[str] = []

    white_client.ucinewgame()
    black_client.ucinewgame()

    termination = "max_plies"
    white_score = 0.5

    for _ in range(max_plies):
        if board.is_game_over(claim_draw=True):
            break

        client = white_client if board.turn == chess.WHITE else black_client
        client.position(opening_fen, moves_uci)
        if depth is not None:
            res = client.go(depth=depth, timeout=60.0)
        else:
            res = client.go(movetime=movetime_ms or 100, timeout=30.0)

        move = chess.Move.from_uci(res.bestmove)
        if move not in board.legal_moves:
            if board.turn == chess.WHITE:
                white_score = 0.0
                termination = f"illegal_move_white:{res.bestmove}"
            else:
                white_score = 1.0
                termination = f"illegal_move_black:{res.bestmove}"
            break

        san_moves.append(board.san(move))
        board.push(move)
        moves_uci.append(res.bestmove)

        if board.is_checkmate():
            white_score = 1.0 if board.turn == chess.BLACK else 0.0
            termination = "checkmate"
            break
        if (
            board.is_stalemate()
            or board.is_insufficient_material()
            or board.is_fifty_moves()
            or board.is_repetition(3)
        ):
            white_score = 0.5
            termination = "draw"
            break

    result_str = "1-0" if white_score == 1.0 else ("0-1" if white_score == 0.0 else "1/2-1/2")
    headers = {
        "Event": "ChessEngine Match",
        "Site": "Local",
        "FEN": opening_fen,
        "SetUp": "1",
        "Result": result_str,
        "Termination": termination,
    }
    pgn = PGNRecord(headers=headers, movetext=_format_movetext(start_board, san_moves, result_str))
    return white_score, termination, pgn


def _apply_options(
    client: UCIClient,
    options: dict[str, object] | None,
    spin_ranges: dict[str, tuple[int, int]],
) -> None:
    if not options:
        return
    for name, val in options.items():
        clamped = clamp_option_value(name, val, spin_ranges)
        client.setoption(name, clamped)


def run_match(
    engine1_path: Path,
    engine2_path: Path,
    games: int = 20,
    *,
    movetime_ms: int | None = 100,
    depth: int | None = None,
    max_plies: int = 200,
    pgn_path: Path | None = None,
    options1: dict[str, object] | None = None,
    options2: dict[str, object] | None = None,
    verbose: bool = False,
) -> MatchSummary:
    wins = 0
    draws = 0
    losses = 0
    pgn_games: list[PGNRecord] = []

    with UCIClient(engine1_path) as c1, UCIClient(engine2_path) as c2:
        spin_ranges1 = parse_uci_spin_ranges(c1.uci())
        spin_ranges2 = parse_uci_spin_ranges(c2.uci())

        for g in range(games):
            _apply_options(c1, options1, spin_ranges1)
            _apply_options(c2, options2, spin_ranges2)
            c1.isready()
            c2.isready()

            fen = OPENING_FENS[(g // 2) % len(OPENING_FENS)]
            e1_white = g % 2 == 0
            if e1_white:
                w_score, term, pgn = play_single_game(
                    c1, c2, fen, movetime_ms=movetime_ms, depth=depth, max_plies=max_plies
                )
                e1_score = w_score
                pgn.headers["White"] = str(engine1_path.name)
                pgn.headers["Black"] = str(engine2_path.name)
            else:
                w_score, term, pgn = play_single_game(
                    c2, c1, fen, movetime_ms=movetime_ms, depth=depth, max_plies=max_plies
                )
                e1_score = 1.0 - w_score
                pgn.headers["White"] = str(engine2_path.name)
                pgn.headers["Black"] = str(engine1_path.name)

            if e1_score == 1.0:
                wins += 1
            elif e1_score == 0.0:
                losses += 1
            else:
                draws += 1
            pgn_games.append(pgn)

            if verbose:
                color_str = "W" if e1_white else "B"
                print(
                    f"Game {g + 1}/{games} ({color_str}): {e1_score:.1f} ({term}) "
                    f"[+{wins} ={draws} -{losses}]",
                    flush=True,
                )

    if pgn_path is not None:
        pgn_path.parent.mkdir(parents=True, exist_ok=True)
        with pgn_path.open("w", encoding="utf-8") as fh:
            for pgn in pgn_games:
                fh.write(pgn.format() + "\n\n")

    elo, margin = elo_and_margin(wins, draws, losses)
    return MatchSummary(wins=wins, draws=draws, losses=losses, elo=elo, error_margin=margin)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a UCI match between two engines")
    parser.add_argument(
        "--engine1",
        type=Path,
        default=Path(os.environ.get("CHESS_ENGINE", str(DEFAULT_ENGINE))),
    )
    parser.add_argument("--engine2", type=Path, required=True)
    parser.add_argument("--games", type=int, default=20)
    parser.add_argument("--movetime", type=int, default=100)
    parser.add_argument("--depth", type=int, default=None)
    parser.add_argument("--max-plies", type=int, default=200)
    parser.add_argument("--pgn", type=Path, default=None)
    parser.add_argument(
        "--my-option",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="UCI option to send to engine1 before each game (repeatable)",
    )
    parser.add_argument(
        "--opp-option",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="UCI option to send to engine2 before each game (repeatable)",
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress per-game progress output")
    args = parser.parse_args(argv)

    options1 = parse_option_args(args.my_option)
    options2 = parse_option_args(args.opp_option)

    summary = run_match(
        args.engine1,
        args.engine2,
        games=args.games,
        movetime_ms=None if args.depth is not None else args.movetime,
        depth=args.depth,
        max_plies=args.max_plies,
        pgn_path=args.pgn,
        options1=options1 or None,
        options2=options2 or None,
        verbose=not args.quiet,
    )
    print(
        f"Games: {summary.games} | W/D/L: {summary.wins}/{summary.draws}/{summary.losses} | "
        f"Score: {summary.score_pct:.1f}% | "
        f"Elo: {summary.elo:+.1f} +/- {summary.error_margin:.1f}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
