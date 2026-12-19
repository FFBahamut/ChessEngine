"""Run a multi-game UCI match between two engines with concurrency, SPRT, and JSONL logging."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import queue
import random
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

try:
    from .sprt import SPRTResult, evaluate_sprt
    from .uci_client import UCIClient
except ImportError:
    from sprt import SPRTResult, evaluate_sprt
    from uci_client import UCIClient

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = ROOT_DIR / "engine" / "build" / "engine"
DEFAULT_LOG_JSONL = ROOT_DIR / "logs" / "tuning.jsonl"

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
    llr: float | None = None
    decision: str = "COMPLETE"
    wall_time_s: float = 0.0

    @property
    def games(self) -> int:
        return self.wins + self.draws + self.losses

    @property
    def score_pct(self) -> float:
        if self.games == 0:
            return 0.0
        return 100.0 * (self.wins + 0.5 * self.draws) / self.games


def load_openings(path: Path | None, seed: int | None = None) -> list[str]:
    if path is None:
        openings = list(OPENING_FENS)
    else:
        openings = []
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            fen_part = line.split(";", 1)[0].strip()
            if fen_part:
                openings.append(fen_part)
        if not openings:
            raise ValueError(f"No openings found in {path}")
    if seed is not None:
        rng = random.Random(seed)
        rng.shuffle(openings)
    return openings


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
    max_plies: int = 400,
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
    options: dict[str, object],
    spin_ranges: dict[str, tuple[int, int]],
) -> None:
    for name, val in options.items():
        clamped = clamp_option_value(name, val, spin_ranges)
        client.setoption(name, clamped)


def _merge_default_options(options: dict[str, object] | None) -> dict[str, object]:
    merged: dict[str, object] = {"Threads": 1, "Hash": 16}
    if options:
        for k, v in options.items():
            merged[k] = v
    return merged


@dataclass
class _WorkerSlot:
    c1: UCIClient
    c2: UCIClient
    ranges1: dict[str, tuple[int, int]]
    ranges2: dict[str, tuple[int, int]]


def _append_jsonl(
    log_path: Path,
    *,
    engine1_path: Path,
    engine2_path: Path,
    opts1: dict[str, object],
    opts2: dict[str, object],
    movetime_ms: int | None,
    depth: int | None,
    concurrency: int,
    max_games: int,
    seed: int | None,
    sprt_params: tuple[float, float, float, float] | None,
    sprt_res: SPRTResult | None,
    summary: MatchSummary,
) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    record: dict[str, object] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "engine1": str(engine1_path),
        "engine2": str(engine2_path),
        "options1": opts1,
        "options2": opts2,
        "movetime_ms": movetime_ms,
        "depth": depth,
        "concurrency": concurrency,
        "max_games": max_games,
        "seed": seed,
        "games": summary.games,
        "wins": summary.wins,
        "draws": summary.draws,
        "losses": summary.losses,
        "score_pct": round(summary.score_pct, 2),
        "elo": round(summary.elo, 2),
        "error_margin": round(summary.error_margin, 2),
        "llr": round(summary.llr, 4) if summary.llr is not None else None,
        "decision": summary.decision,
        "wall_time_s": round(summary.wall_time_s, 3),
    }
    if sprt_params is not None and sprt_res is not None:
        record["sprt"] = {
            "elo0": sprt_params[0],
            "elo1": sprt_params[1],
            "alpha": sprt_params[2],
            "beta": sprt_params[3],
            "lower_bound": round(sprt_res.lower_bound, 4),
            "upper_bound": round(sprt_res.upper_bound, 4),
        }
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def run_match(
    engine1_path: Path,
    engine2_path: Path,
    games: int = 20,
    *,
    movetime_ms: int | None = 100,
    depth: int | None = None,
    max_plies: int = 400,
    pgn_path: Path | None = None,
    options1: dict[str, object] | None = None,
    options2: dict[str, object] | None = None,
    openings_path: Path | None = None,
    concurrency: int = 1,
    seed: int | None = None,
    sprt_params: tuple[float, float, float, float] | None = None,
    log_jsonl_path: Path | None = None,
    verbose: bool = False,
    vary_skill_seed: bool = False,
) -> MatchSummary:
    start_time = time.monotonic()
    workers_count = min(max(1, concurrency), 4)
    openings = load_openings(openings_path, seed=seed)
    opts1 = _merge_default_options(options1)
    opts2 = _merge_default_options(options2)

    slots: list[_WorkerSlot] = []
    slot_queue: queue.Queue[_WorkerSlot] = queue.Queue()

    wins = 0
    draws = 0
    losses = 0
    pgn_games: list[tuple[int, PGNRecord]] = []
    sprt_res: SPRTResult | None = None
    decision = "COMPLETE"

    try:
        for _ in range(workers_count):
            c1 = UCIClient(engine1_path)
            c2 = UCIClient(engine2_path)
            ranges1 = parse_uci_spin_ranges(c1.uci())
            ranges2 = parse_uci_spin_ranges(c2.uci())
            slot = _WorkerSlot(c1=c1, c2=c2, ranges1=ranges1, ranges2=ranges2)
            slots.append(slot)
            slot_queue.put(slot)

        def run_pair(
            pair_idx: int, fen: str, games_in_pair: int
        ) -> list[tuple[int, float, str, bool, PGNRecord]]:
            slot = slot_queue.get()
            results: list[tuple[int, float, str, bool, PGNRecord]] = []
            try:
                for offset in range(games_in_pair):
                    game_idx = pair_idx * 2 + offset
                    e1_white = offset == 0
                    eff_opts1 = dict(opts1)
                    eff_opts2 = dict(opts2)
                    if vary_skill_seed:
                        base_seed = (seed or 1) * 10000
                        if "skillseed" in slot.ranges1:
                            eff_opts1["SkillSeed"] = base_seed + game_idx * 2 + 1
                        if "skillseed" in slot.ranges2:
                            eff_opts2["SkillSeed"] = base_seed + game_idx * 2 + 2
                    _apply_options(slot.c1, eff_opts1, slot.ranges1)
                    _apply_options(slot.c2, eff_opts2, slot.ranges2)
                    slot.c1.isready()
                    slot.c2.isready()

                    if e1_white:
                        w_score, term, pgn = play_single_game(
                            slot.c1,
                            slot.c2,
                            fen,
                            movetime_ms=movetime_ms,
                            depth=depth,
                            max_plies=max_plies,
                        )
                        e1_score = w_score
                        pgn.headers["White"] = str(engine1_path.name)
                        pgn.headers["Black"] = str(engine2_path.name)
                    else:
                        w_score, term, pgn = play_single_game(
                            slot.c2,
                            slot.c1,
                            fen,
                            movetime_ms=movetime_ms,
                            depth=depth,
                            max_plies=max_plies,
                        )
                        e1_score = 1.0 - w_score
                        pgn.headers["White"] = str(engine2_path.name)
                        pgn.headers["Black"] = str(engine1_path.name)

                    results.append((game_idx, e1_score, term, e1_white, pgn))
            finally:
                slot_queue.put(slot)
            return results

        dispatched_games = 0
        pair_idx = 0
        in_flight: set[concurrent.futures.Future[list[tuple[int, float, str, bool, PGNRecord]]]] = (
            set()
        )
        stop_dispatch = False

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers_count) as pool:
            while dispatched_games < games and len(in_flight) < workers_count:
                g_count = min(2, games - dispatched_games)
                fen = openings[pair_idx % len(openings)]
                in_flight.add(pool.submit(run_pair, pair_idx, fen, g_count))
                dispatched_games += g_count
                pair_idx += 1

            while in_flight:
                done, in_flight = concurrent.futures.wait(
                    in_flight, return_when=concurrent.futures.FIRST_COMPLETED
                )
                for fut in done:
                    pair_results = fut.result()
                    for game_idx, e1_score, term, e1_white, pgn in pair_results:
                        if e1_score == 1.0:
                            wins += 1
                        elif e1_score == 0.0:
                            losses += 1
                        else:
                            draws += 1
                        pgn_games.append((game_idx, pgn))

                        if verbose:
                            played = wins + draws + losses
                            color_str = "W" if e1_white else "B"
                            print(
                                f"Game {played}/{games} ({color_str}): {e1_score:.1f} ({term}) "
                                f"[+{wins} ={draws} -{losses}]",
                                flush=True,
                            )

                    if sprt_params is not None:
                        elo0, elo1, alpha, beta = sprt_params
                        sprt_res = evaluate_sprt(
                            wins, draws, losses, elo0=elo0, elo1=elo1, alpha=alpha, beta=beta
                        )
                        if sprt_res.decision in ("ACCEPT", "REJECT"):
                            decision = sprt_res.decision
                            stop_dispatch = True
                        else:
                            stop_dispatch = False

                while (
                    not stop_dispatch
                    and dispatched_games < games
                    and len(in_flight) < workers_count
                ):
                    g_count = min(2, games - dispatched_games)
                    fen = openings[pair_idx % len(openings)]
                    in_flight.add(pool.submit(run_pair, pair_idx, fen, g_count))
                    dispatched_games += g_count
                    pair_idx += 1
    finally:
        for slot in slots:
            slot.c1.close()
            slot.c2.close()

    if sprt_params is not None:
        elo0, elo1, alpha, beta = sprt_params
        sprt_res = evaluate_sprt(
            wins, draws, losses, elo0=elo0, elo1=elo1, alpha=alpha, beta=beta
        )
        decision = sprt_res.decision if sprt_res.decision != "CONTINUE" else "INCONCLUSIVE"

    if pgn_path is not None:
        pgn_path.parent.mkdir(parents=True, exist_ok=True)
        pgn_games.sort(key=lambda item: item[0])
        with pgn_path.open("w", encoding="utf-8") as fh:
            for _, pgn in pgn_games:
                fh.write(pgn.format() + "\n\n")

    elo, margin = elo_and_margin(wins, draws, losses)
    wall_time_s = time.monotonic() - start_time
    summary = MatchSummary(
        wins=wins,
        draws=draws,
        losses=losses,
        elo=elo,
        error_margin=margin,
        llr=sprt_res.llr if sprt_res is not None else None,
        decision=decision,
        wall_time_s=wall_time_s,
    )

    if log_jsonl_path is not None:
        _append_jsonl(
            log_jsonl_path,
            engine1_path=engine1_path,
            engine2_path=engine2_path,
            opts1=opts1,
            opts2=opts2,
            movetime_ms=None if depth is not None else movetime_ms,
            depth=depth,
            concurrency=workers_count,
            max_games=games,
            seed=seed,
            sprt_params=sprt_params,
            sprt_res=sprt_res,
            summary=summary,
        )

    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a UCI match between two engines")
    parser.add_argument(
        "--engine1",
        type=Path,
        default=Path(os.environ.get("CHESS_ENGINE", str(DEFAULT_ENGINE))),
    )
    parser.add_argument("--engine2", type=Path, required=True)
    parser.add_argument("--games", type=int, default=20)
    parser.add_argument(
        "--max-games",
        type=int,
        default=None,
        help="Maximum games to play (overrides --games when provided)",
    )
    parser.add_argument("--movetime", type=int, default=100)
    parser.add_argument("--depth", type=int, default=None)
    parser.add_argument("--max-plies", type=int, default=400)
    parser.add_argument("--pgn", type=Path, default=None)
    parser.add_argument("--openings", type=Path, default=None, help="EPD/FEN openings file")
    parser.add_argument("--concurrency", type=int, default=1, help="Worker count (1..4)")
    parser.add_argument("--seed", type=int, default=None, help="Seed for opening order shuffle")
    parser.add_argument(
        "--sprt",
        nargs=4,
        type=float,
        default=None,
        metavar=("ELO0", "ELO1", "ALPHA", "BETA"),
        help="Enable SPRT early stopping: ELO0 ELO1 ALPHA BETA",
    )
    parser.add_argument(
        "--log-jsonl",
        type=Path,
        default=DEFAULT_LOG_JSONL,
        help="JSONL path to append run summary",
    )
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
    parser.add_argument(
        "--vary-skill-seed",
        action="store_true",
        help="Vary SkillSeed per game deterministically from --seed",
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress per-game progress output")
    args = parser.parse_args(argv)

    options1 = parse_option_args(args.my_option)
    options2 = parse_option_args(args.opp_option)
    max_games = args.max_games if args.max_games is not None else args.games
    sprt_params = tuple(args.sprt) if args.sprt is not None else None

    summary = run_match(
        args.engine1,
        args.engine2,
        games=max_games,
        movetime_ms=None if args.depth is not None else args.movetime,
        depth=args.depth,
        max_plies=args.max_plies,
        pgn_path=args.pgn,
        options1=options1 or None,
        options2=options2 or None,
        openings_path=args.openings,
        concurrency=args.concurrency,
        seed=args.seed,
        sprt_params=sprt_params,  # type: ignore[arg-type]
        log_jsonl_path=args.log_jsonl,
        verbose=not args.quiet,
        vary_skill_seed=args.vary_skill_seed,
    )
    llr_str = f"{summary.llr:.3f}" if summary.llr is not None else "N/A"
    print(
        f"Games: {summary.games} | W/D/L: {summary.wins}/{summary.draws}/{summary.losses} | "
        f"Score: {summary.score_pct:.1f}% | "
        f"Elo: {summary.elo:+.1f} +/- {summary.error_margin:.1f} | "
        f"LLR: {llr_str} | Decision: {summary.decision} | Time: {summary.wall_time_s:.1f}s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
