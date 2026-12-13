"""Generate deterministic example game and animated SVG assets for README.md."""

from __future__ import annotations

import argparse
import html
import json
import math
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import chess

try:
    from tools.uci_client import UCIClient
except ImportError:  # pragma: no cover - direct script execution
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from tools.uci_client import UCIClient

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_V4_ENGINE = REPO_ROOT / "engine" / "build" / "engine"
DEFAULT_V0_ENGINE = REPO_ROOT / "engine" / "build-baselines" / "v0" / "engine"
DEFAULT_IMAGES_DIR = REPO_ROOT / "docs" / "images"
DEFAULT_GAME_JSON = DEFAULT_IMAGES_DIR / "example-game.json"
DEFAULT_REPLAY_SVG = DEFAULT_IMAGES_DIR / "replay.svg"
DEFAULT_TERMINAL_TXT = DEFAULT_IMAGES_DIR / "uci-output.txt"
DEFAULT_TERMINAL_SVG = DEFAULT_IMAGES_DIR / "uci-demo.svg"

PLY_SECONDS = 0.9
MOVE_SECONDS = 0.45
EVAL_EASE_SECONDS = 0.18
HOLD_SECONDS = 3.0
SQUARE_SIZE = 60
EVAL_COL_X = 16
EVAL_COL_WIDTH = 34
EVAL_TRACK_X = 24
EVAL_TRACK_Y = 16
EVAL_TRACK_WIDTH = 18
EVAL_TRACK_HEIGHT = 460
BOARD_X = 62
BOARD_Y = 18
SVG_WIDTH = 560
SVG_HEIGHT = 578

SOLID_GLYPHS = {
    "P": "\u265F\uFE0E",
    "N": "\u265E\uFE0E",
    "B": "\u265D\uFE0E",
    "R": "\u265C\uFE0E",
    "Q": "\u265B\uFE0E",
    "K": "\u265A\uFE0E",
}

DEFAULT_GAME_SETTINGS: dict[str, Any] = {
    "depth": 6,
    "threads": 1,
    "hash_mb": 16,
    "max_plies": 120,
    "start_fen": chess.STARTING_FEN,
}


@dataclass
class PieceTrack:
    """Tracks one piece instance across the animated game timeline."""

    pid: str
    symbol: str
    init_sq: chess.Square
    appear_ply: int | None = None
    captured_ply: int | None = None
    promote_out_ply: int | None = None
    moves: list[tuple[int, chess.Square]] = field(default_factory=list)


def _square_xy(sq: chess.Square) -> tuple[int, int]:
    file_idx = chess.square_file(sq)
    rank_idx = chess.square_rank(sq)
    return BOARD_X + file_idx * SQUARE_SIZE, BOARD_Y + (7 - rank_idx) * SQUARE_SIZE


def _piece_defs_svg() -> str:
    """Return <defs> containing filters, eval clipPath, and 12 solid chess glyph templates."""
    pieces: list[str] = []
    for code, glyph in SOLID_GLYPHS.items():
        for side, cls, filt in (
            ("w", "piece-white", "shadow-white"),
            ("b", "piece-black", "shadow-black"),
        ):
            pieces.append(
                f'    <g id="{side}{code}" filter="url(#{filt})">\n'
                f'      <text x="30" y="44" text-anchor="middle" '
                f'class="piece-glyph {cls}">{glyph}</text>\n'
                f"    </g>"
            )

    return (
        "  <defs>\n"
        '    <filter id="shadow-white" x="-20%" y="-20%" width="140%" height="140%">\n'
        '      <feDropShadow dx="0" dy="1" stdDeviation="1.2" '
        'flood-color="#000000" flood-opacity="0.45"/>\n'
        "    </filter>\n"
        '    <filter id="shadow-black" x="-20%" y="-20%" width="140%" height="140%">\n'
        '      <feDropShadow dx="0" dy="1" stdDeviation="1.0" '
        'flood-color="#000000" flood-opacity="0.35"/>\n'
        "    </filter>\n"
        '    <clipPath id="eval-clip">\n'
        f'      <rect x="{EVAL_TRACK_X}" y="{EVAL_TRACK_Y}" '
        f'width="{EVAL_TRACK_WIDTH}" height="{EVAL_TRACK_HEIGHT}" rx="4" ry="4"/>\n'
        "    </clipPath>\n"
        + "\n".join(pieces)
        + "\n  </defs>"
    )


def _castling_rook_squares(
    board: chess.Board, move: chess.Move
) -> tuple[chess.Square, chess.Square]:
    rank = chess.square_rank(move.from_square)
    if chess.square_file(move.to_square) > chess.square_file(move.from_square):
        return chess.square(7, rank), chess.square(5, rank)
    return chess.square(0, rank), chess.square(3, rank)


def _termination_label(board: chess.Board, max_plies: int) -> str:
    if board.is_checkmate():
        return "checkmate"
    if board.is_stalemate():
        return "stalemate"
    if board.is_insufficient_material():
        return "insufficient material"
    if board.can_claim_threefold_repetition():
        return "threefold repetition"
    if board.can_claim_fifty_moves():
        return "fifty-move rule"
    if len(board.move_stack) >= max_plies:
        return "ply limit reached"
    return "game ended"


def _evaluate_ply(
    evaluator: UCIClient,
    board: chess.Board,
    start_fen: str,
    uci_history: list[str],
    depth: int,
) -> dict[str, Any]:
    """Run depth search with evaluator and normalize score to White's POV."""
    fen_arg = None if start_fen == chess.STARTING_FEN else start_fen
    evaluator.position(fen=fen_arg, moves=uci_history if uci_history else None)
    go_res = evaluator.go(depth=depth, timeout=60.0)
    info = go_res.info
    sign = 1 if board.turn == chess.WHITE else -1

    eval_fields: dict[str, Any] = {}
    if info is None:
        return eval_fields
    if info.score_mate is not None:
        eval_fields["score_mate"] = info.score_mate * sign
    elif info.score_cp is not None:
        eval_fields["score_cp"] = info.score_cp * sign
    eval_fields["depth"] = info.depth
    eval_fields["seldepth"] = info.seldepth
    eval_fields["nodes"] = info.nodes
    eval_fields["nps"] = info.nps
    return eval_fields


def evaluate_existing_game(
    engine_path: Path = DEFAULT_V4_ENGINE,
    game_path: Path = DEFAULT_GAME_JSON,
    *,
    depth: int = 6,
) -> dict[str, Any]:
    """Attach White-POV v4 evaluations to every ply in an existing game JSON."""
    payload = json.loads(game_path.read_text(encoding="utf-8"))
    settings = payload.setdefault("settings", {})
    start_fen = settings.get("start_fen", chess.STARTING_FEN)
    moves = payload.get("moves", [])

    board = chess.Board(start_fen)
    uci_history: list[str] = []

    with UCIClient(engine_path, timeout=30.0) as evaluator:
        evaluator.uci()
        evaluator.setoption("Threads", 1)
        evaluator.setoption("Hash", 16)
        evaluator.ucinewgame()

        for entry in moves:
            uci = entry["uci"]
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                raise RuntimeError(f"Illegal move in {game_path}: {uci}")
            board.push(move)
            uci_history.append(uci)

            for old_key in ("score_cp", "score_mate"):
                entry.pop(old_key, None)
            eval_fields = _evaluate_ply(evaluator, board, start_fen, uci_history, depth)
            entry.update(eval_fields)

    settings["eval_pov"] = "white"
    settings["eval_engine"] = f"v4 depth {depth}"
    game_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def generate_example_game(
    v4_engine: Path = DEFAULT_V4_ENGINE,
    v0_engine: Path = DEFAULT_V0_ENGINE,
    output_path: Path = DEFAULT_GAME_JSON,
    *,
    depth: int = 6,
    max_plies: int = 120,
) -> dict[str, Any]:
    """Play one deterministic v4 (White) vs v0 (Black) game at fixed depth."""
    board = chess.Board()
    moves_out: list[dict[str, Any]] = []
    uci_history: list[str] = []

    with (
        UCIClient(v4_engine, timeout=30.0) as white,
        UCIClient(v0_engine, timeout=30.0) as black,
        UCIClient(v4_engine, timeout=30.0) as evaluator,
    ):
        for eng in (white, black, evaluator):
            eng.uci()
            eng.setoption("Threads", 1)
            eng.setoption("Hash", 16)
            eng.ucinewgame()

        for ply in range(1, max_plies + 1):
            if board.is_game_over(claim_draw=True):
                break
            eng = white if board.turn == chess.WHITE else black
            eng.position(moves=uci_history if uci_history else None)
            go_res = eng.go(depth=depth, timeout=60.0)
            move = chess.Move.from_uci(go_res.bestmove)
            if move not in board.legal_moves:
                raise RuntimeError(f"Illegal move from engine at ply {ply}: {go_res.bestmove}")
            san = board.san(move)
            board.push(move)
            uci_history.append(go_res.bestmove)
            eval_fields = _evaluate_ply(evaluator, board, chess.STARTING_FEN, uci_history, depth)
            moves_out.append({"ply": ply, "uci": go_res.bestmove, "san": san, **eval_fields})

    result = board.result(claim_draw=True) if board.is_game_over(claim_draw=True) else "*"
    payload: dict[str, Any] = {
        "label": "one example game, not a measured result",
        "white": "ChessEngine v4",
        "black": "ChessEngine v0",
        "settings": {
            "depth": depth,
            "threads": 1,
            "hash_mb": 16,
            "max_plies": max_plies,
            "start_fen": chess.STARTING_FEN,
            "eval_pov": "white",
            "eval_engine": f"v4 depth {depth}",
        },
        "result": result,
        "termination": _termination_label(board, max_plies),
        "plies": len(moves_out),
        "moves": moves_out,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def _pct(t: float, total: float) -> str:
    val = max(0.0, min(100.0, (t / total) * 100.0))
    return f"{val:.4f}%"


@dataclass
class PlyFrame:
    """Per-ply metadata used to render board highlights, eval bar, and captions."""

    ply: int
    from_sq: chess.Square
    to_sq: chess.Square
    san: str
    check_sq: chess.Square | None
    eval_pct: float
    eval_text: str
    depth: int | None
    seldepth: int | None


def eval_bar_metrics(score_cp: int | None, score_mate: int | None) -> tuple[float, str]:
    """Compute eval bar fill % (bottom-anchored, White POV) and formatted score text."""
    if score_mate is not None:
        pct = 98.0 if score_mate > 0 else 2.0
        text = f"M{score_mate}" if score_mate > 0 else f"-M{abs(score_mate)}"
        return pct, text
    cp = 0 if score_cp is None else score_cp
    pawns = f"{cp / 100:.2f}"
    text = f"+{pawns}" if cp > 0 else pawns
    pct = max(4.0, min(96.0, 50.0 + 46.0 * math.tanh(cp / 400.0)))
    return pct, text


def eval_fill_translate_y(pct: float) -> float:
    """Return vertical translateY offset in px for an eval bar fill percentage."""
    return ((100.0 - pct) / 100.0) * EVAL_TRACK_HEIGHT


def _build_piece_timeline(
    start_fen: str, moves: list[dict[str, Any]]
) -> tuple[list[PieceTrack], list[PlyFrame]]:
    board = chess.Board(start_fen)
    tracks: dict[str, PieceTrack] = {}
    square_to_pid: dict[chess.Square, str] = {}
    counter = 0

    for sq in chess.SQUARES:
        piece = board.piece_at(sq)
        if piece is not None:
            pid = f"p{counter}"
            counter += 1
            sym = ("w" if piece.color == chess.WHITE else "b") + piece.symbol().upper()
            tracks[pid] = PieceTrack(pid=pid, symbol=sym, init_sq=sq)
            square_to_pid[sq] = pid

    frames: list[PlyFrame] = []
    for idx, entry in enumerate(moves, start=1):
        uci = entry["uci"]
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError(f"Illegal move in replay data at ply {idx}: {uci}")

        san = entry.get("san") or board.san(move)

        is_ep = board.is_en_passant(move)
        is_castle = board.is_castling(move)
        cap_sq: chess.Square | None = None
        if is_ep:
            cap_sq = chess.square(
                chess.square_file(move.to_square), chess.square_rank(move.from_square)
            )
        elif board.piece_at(move.to_square) is not None:
            cap_sq = move.to_square

        if cap_sq is not None:
            cap_pid = square_to_pid.pop(cap_sq)
            tracks[cap_pid].captured_ply = idx

        mover_pid = square_to_pid.pop(move.from_square)
        tracks[mover_pid].moves.append((idx, move.to_square))

        if move.promotion is not None:
            tracks[mover_pid].promote_out_ply = idx
            promo_pid = f"p{counter}"
            counter += 1
            promo_sym = ("w" if board.turn == chess.WHITE else "b") + chess.piece_symbol(
                move.promotion
            ).upper()
            tracks[promo_pid] = PieceTrack(
                pid=promo_pid,
                symbol=promo_sym,
                init_sq=move.to_square,
                appear_ply=idx,
            )
            square_to_pid[move.to_square] = promo_pid
        else:
            square_to_pid[move.to_square] = mover_pid

        if is_castle:
            rook_from, rook_to = _castling_rook_squares(board, move)
            rook_pid = square_to_pid.pop(rook_from)
            tracks[rook_pid].moves.append((idx, rook_to))
            square_to_pid[rook_to] = rook_pid

        board.push(move)

        check_sq = board.king(board.turn) if board.is_check() else None
        eval_pct, eval_text = eval_bar_metrics(entry.get("score_cp"), entry.get("score_mate"))
        frames.append(
            PlyFrame(
                ply=idx,
                from_sq=move.from_square,
                to_sq=move.to_square,
                san=san,
                check_sq=check_sq,
                eval_pct=eval_pct,
                eval_text=eval_text,
                depth=entry.get("depth"),
                seldepth=entry.get("seldepth"),
            )
        )

    return list(tracks.values()), frames


def _move_keyframes(track: PieceTrack, total: float) -> str | None:
    if not track.moves:
        return None
    cur_x, cur_y = _square_xy(track.init_sq)
    stops: list[str] = [f"0% {{ transform: translate({cur_x}px, {cur_y}px); }}"]
    for ply, to_sq in track.moves:
        t0 = (ply - 1) * PLY_SECONDS
        t1 = t0 + MOVE_SECONDS
        nx, ny = _square_xy(to_sq)
        if t0 > 0.0:
            stops.append(f"{_pct(t0, total)} {{ transform: translate({cur_x}px, {cur_y}px); }}")
        stops.append(f"{_pct(t1, total)} {{ transform: translate({nx}px, {ny}px); }}")
        cur_x, cur_y = nx, ny
    stops.append(f"100% {{ transform: translate({cur_x}px, {cur_y}px); }}")
    return f"@keyframes m_{track.pid} {{ " + " ".join(stops) + " }"


def _opacity_keyframes(track: PieceTrack, total: float) -> str | None:
    if track.appear_ply is None and track.captured_ply is None and track.promote_out_ply is None:
        return None

    stops: list[str] = []
    if track.appear_ply is not None:
        t_app = (track.appear_ply - 1) * PLY_SECONDS + MOVE_SECONDS
        stops.append("0% { opacity: 0; }")
        if t_app > 0.01:
            stops.append(f"{_pct(t_app - 0.01, total)} {{ opacity: 0; }}")
        stops.append(f"{_pct(t_app, total)} {{ opacity: 1; }}")
        if track.captured_ply is not None:
            t_fade0 = (track.captured_ply - 1) * PLY_SECONDS + 0.15
            t_fade1 = (track.captured_ply - 1) * PLY_SECONDS + MOVE_SECONDS
            stops.append(f"{_pct(t_fade0, total)} {{ opacity: 1; }}")
            stops.append(f"{_pct(t_fade1, total)} {{ opacity: 0; }}")
            stops.append("100% { opacity: 0; }")
        else:
            stops.append("100% { opacity: 1; }")
    elif track.promote_out_ply is not None:
        t_out = (track.promote_out_ply - 1) * PLY_SECONDS + MOVE_SECONDS
        stops.append("0% { opacity: 1; }")
        stops.append(f"{_pct(t_out - 0.01, total)} {{ opacity: 1; }}")
        stops.append(f"{_pct(t_out, total)} {{ opacity: 0; }}")
        stops.append("100% { opacity: 0; }")
    elif track.captured_ply is not None:
        t_fade0 = (track.captured_ply - 1) * PLY_SECONDS + 0.15
        t_fade1 = (track.captured_ply - 1) * PLY_SECONDS + MOVE_SECONDS
        stops.append("0% { opacity: 1; }")
        stops.append(f"{_pct(t_fade0, total)} {{ opacity: 1; }}")
        stops.append(f"{_pct(t_fade1, total)} {{ opacity: 0; }}")
        stops.append("100% { opacity: 0; }")

    return f"@keyframes o_{track.pid} {{ " + " ".join(stops) + " }"


def _window_keyframes(name: str, t_start: float, t_end: float | None, total: float) -> str:
    if t_end is None:
        return (
            f"@keyframes {name} {{ "
            f"0%, {_pct(max(0.0, t_start - 0.005), total)} {{ opacity: 0; }} "
            f"{_pct(t_start, total)}, 100% {{ opacity: 1; }} }}"
        )
    if t_start <= 0.0:
        return (
            f"@keyframes {name} {{ "
            f"0%, {_pct(max(0.0, t_end - 0.005), total)} {{ opacity: 1; }} "
            f"{_pct(t_end, total)}, 100% {{ opacity: 0; }} }}"
        )
    return (
        f"@keyframes {name} {{ "
        f"0%, {_pct(max(0.0, t_start - 0.005), total)} {{ opacity: 0; }} "
        f"{_pct(t_start, total)}, {_pct(max(t_start, t_end - 0.005), total)} {{ opacity: 1; }} "
        f"{_pct(t_end, total)}, 100% {{ opacity: 0; }} }}"
    )


def _format_caption(
    ply: int, san: str, total_plies: int, result: str, termination: str | None = None
) -> str:
    move_no = (ply + 1) // 2
    prefix = f"{move_no}." if ply % 2 == 1 else f"{move_no}..."
    text = f"Move {ply}/{total_plies}: {prefix} {san}"
    if ply == total_plies:
        if result != "*":
            text += f" ({result})"
        else:
            suffix = f"stopped at {total_plies} plies" if termination != "game ended" else result
            text += f" ({suffix})"
    return text


def _eval_keyframes(frames: list[PlyFrame], total: float) -> str | None:
    if not frames:
        return None
    cur_dy = eval_fill_translate_y(50.0)
    stops: list[str] = [f"0% {{ transform: translate(0px, {cur_dy:.2f}px); }}"]
    for fr in frames:
        t0 = (fr.ply - 1) * PLY_SECONDS
        t1 = t0 + EVAL_EASE_SECONDS
        next_dy = eval_fill_translate_y(fr.eval_pct)
        if t0 > 0.0:
            stops.append(f"{_pct(t0, total)} {{ transform: translate(0px, {cur_dy:.2f}px); }}")
        stops.append(f"{_pct(t1, total)} {{ transform: translate(0px, {next_dy:.2f}px); }}")
        cur_dy = next_dy
    stops.append(f"100% {{ transform: translate(0px, {cur_dy:.2f}px); }}")
    return "@keyframes eval_fill_anim { " + " ".join(stops) + " }"


def generate_replay_svg(game_data: dict[str, Any]) -> str:
    """Render an animated pure-CSS SVG replay matching the web app board and eval bar."""
    settings = game_data.get("settings", {})
    start_fen = settings.get("start_fen", chess.STARTING_FEN)
    moves = game_data.get("moves", [])
    result = game_data.get("result", "*")
    termination = game_data.get("termination")
    white_name = game_data.get("white", "ChessEngine v4")
    black_name = game_data.get("black", "ChessEngine v0")

    tracks, frames = _build_piece_timeline(start_fen, moves)
    n_plies = len(frames)
    total = max(n_plies, 1) * PLY_SECONDS + HOLD_SECONDS
    sans_font = 'system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    piece_font = (
        '"Apple Symbols", "Segoe UI Symbol", "DejaVu Sans", "Noto Sans Symbols 2", sans-serif'
    )
    init_dy = eval_fill_translate_y(50.0)

    css_lines: list[str] = [
        "    :root {",
        "      --bg: #f4f5f7;",
        "      --surface: #ffffff;",
        "      --border: #d5d9e0;",
        "      --text: #1b222c;",
        "      --muted: #5a6575;",
        "      --sq-light: #ebecd0;",
        "      --sq-dark: #739552;",
        "      --sq-last: rgba(246, 246, 105, 0.55);",
        "      --sq-check: #e05353;",
        "      --piece-white-fill: #ffffff;",
        "      --piece-white-stroke: #1b2028;",
        "      --piece-black-fill: #14171c;",
        "      --piece-black-stroke: rgba(255, 255, 255, 0.45);",
        "    }",
        "    @media (prefers-color-scheme: dark) {",
        "      :root {",
        "        --bg: #12151a;",
        "        --surface: #1b2028;",
        "        --border: #2c3340;",
        "        --text: #e6ebf2;",
        "        --muted: #98a2b3;",
        "        --sq-light: #b9c0a8;",
        "        --sq-dark: #5e7849;",
        "        --sq-last: rgba(186, 202, 68, 0.5);",
        "        --sq-check: #d94848;",
        "        --piece-white-fill: #f8fafc;",
        "        --piece-white-stroke: #11151c;",
        "        --piece-black-fill: #12151a;",
        "        --piece-black-stroke: rgba(255, 255, 255, 0.55);",
        "      }",
        "    }",
        "    .svg-bg { fill: var(--bg); }",
        "    .board-border { fill: none; stroke: var(--border); stroke-width: 2; }",
        "    .sq-light { fill: var(--sq-light); }",
        "    .sq-dark { fill: var(--sq-dark); }",
        "    .last-move-sq { fill: var(--sq-last); }",
        "    .check-sq { fill: var(--sq-check); }",
        f"    .coord-label {{ font-family: {sans_font}; font-size: 10.5px; "
        "font-weight: 600; fill: rgba(0, 0, 0, 0.55); }",
        f"    .piece-glyph {{ font-family: {piece_font}; font-size: 40px; "
        "paint-order: stroke fill; }",
        "    .piece-white { fill: var(--piece-white-fill); "
        "stroke: var(--piece-white-stroke); stroke-width: 1.2px; }",
        "    .piece-black { fill: var(--piece-black-fill); "
        "stroke: var(--piece-black-stroke); stroke-width: 0.7px; }",
        "    .eval-track { fill: #22262c; }",
        "    .eval-border { fill: none; stroke: var(--border); stroke-width: 1; }",
        f"    .eval-score {{ font-family: {sans_font}; font-size: 11.5px; "
        "font-weight: 600; font-variant-numeric: tabular-nums; fill: var(--muted); }",
        "    .caption-card { fill: var(--surface); stroke: var(--border); stroke-width: 1; }",
        f"    .caption-title {{ font-family: {sans_font}; font-size: 13px; "
        "font-weight: 600; fill: var(--text); }",
        f"    .caption-move {{ font-family: {sans_font}; font-size: 12.5px; "
        "font-weight: 600; fill: var(--text); }",
        f"    .caption-info {{ font-family: {sans_font}; font-size: 11.5px; "
        "font-variant-numeric: tabular-nums; fill: var(--muted); }",
    ]

    eval_kf = _eval_keyframes(frames, total)
    if eval_kf:
        css_lines.append("    " + eval_kf)
        css_lines.append(
            f"    .eval-fill {{ fill: #f2f4f7; transform: translate(0px, {init_dy:.2f}px); "
            f"animation: eval_fill_anim {total:.2f}s ease infinite; }}"
        )
    else:
        css_lines.append(
            f"    .eval-fill {{ fill: #f2f4f7; transform: translate(0px, {init_dy:.2f}px); }}"
        )

    for tr in tracks:
        ix, iy = _square_xy(tr.init_sq)
        base_op = 0 if tr.appear_ply is not None else 1
        mkf = _move_keyframes(tr, total)
        okf = _opacity_keyframes(tr, total)
        anims: list[str] = []
        if mkf:
            css_lines.append("    " + mkf)
            anims.append(f"m_{tr.pid} {total:.2f}s ease-in-out infinite")
        if okf:
            css_lines.append("    " + okf)
            anims.append(f"o_{tr.pid} {total:.2f}s linear infinite")
        anim_rule = f" animation: {', '.join(anims)};" if anims else ""
        css_lines.append(
            f"    .{tr.pid} {{ transform: translate({ix}px, {iy}px); "
            f"opacity: {base_op};{anim_rule} }}"
        )

    for fr in frames:
        t_start = (fr.ply - 1) * PLY_SECONDS
        t_end = None if fr.ply == n_plies else fr.ply * PLY_SECONDS
        css_lines.append("    " + _window_keyframes(f"hl_{fr.ply}", t_start, t_end, total))
        css_lines.append(
            f"    .ply_{fr.ply} {{ opacity: 0; "
            f"animation: hl_{fr.ply} {total:.2f}s linear infinite; }}"
        )

    if n_plies > 0:
        css_lines.append("    @keyframes cap_0 { 0%, 100% { opacity: 0; } }")
        css_lines.append(
            f"    .ply_0 {{ opacity: 1; animation: cap_0 {total:.2f}s linear infinite; }}"
        )
    else:
        css_lines.append("    .ply_0 { opacity: 1; }")

    css_lines.append(
        "    @media (prefers-reduced-motion: reduce) { * { animation: none !important; } }"
    )

    squares_svg: list[str] = []
    for r_idx in range(7, -1, -1):
        for f_idx in range(8):
            x = BOARD_X + f_idx * SQUARE_SIZE
            y = BOARD_Y + (7 - r_idx) * SQUARE_SIZE
            sq_cls = "sq-light" if (f_idx + r_idx) % 2 == 1 else "sq-dark"
            squares_svg.append(
                f'    <rect x="{x}" y="{y}" width="{SQUARE_SIZE}" '
                f'height="{SQUARE_SIZE}" class="{sq_cls}"/>'
            )

    coords_svg: list[str] = []
    for r_idx in range(8):
        y = BOARD_Y + (7 - r_idx) * SQUARE_SIZE + 13
        coords_svg.append(
            f'    <text x="{BOARD_X + 3}" y="{y}" class="coord-label">{r_idx + 1}</text>'
        )
    for f_idx, ch in enumerate("abcdefgh"):
        x = BOARD_X + f_idx * SQUARE_SIZE + SQUARE_SIZE - 4
        y = BOARD_Y + 7 * SQUARE_SIZE + SQUARE_SIZE - 4
        coords_svg.append(
            f'    <text x="{x}" y="{y}" text-anchor="end" class="coord-label">{ch}</text>'
        )

    hl_svg: list[str] = []
    check_svg: list[str] = []
    for fr in frames:
        fx, fy = _square_xy(fr.from_sq)
        tx, ty = _square_xy(fr.to_sq)
        hl_svg.append(
            f'    <g class="ply_{fr.ply}">'
            f'<rect x="{fx}" y="{fy}" width="{SQUARE_SIZE}" height="{SQUARE_SIZE}" '
            'class="last-move-sq"/>'
            f'<rect x="{tx}" y="{ty}" width="{SQUARE_SIZE}" height="{SQUARE_SIZE}" '
            'class="last-move-sq"/>'
            "</g>"
        )
        if fr.check_sq is not None:
            kx, ky = _square_xy(fr.check_sq)
            check_svg.append(
                f'    <rect x="{kx}" y="{ky}" width="{SQUARE_SIZE}" height="{SQUARE_SIZE}" '
                f'class="check-sq ply_{fr.ply}"/>'
            )

    pieces_svg: list[str] = []
    for tr in tracks:
        pieces_svg.append(f'    <g class="{tr.pid}"><use href="#{tr.symbol}"/></g>')

    eval_cx = EVAL_COL_X + EVAL_COL_WIDTH // 2
    eval_score_y = BOARD_Y + 480
    eval_svg: list[str] = [
        f'    <rect x="{EVAL_TRACK_X}" y="{EVAL_TRACK_Y}" width="{EVAL_TRACK_WIDTH}" '
        f'height="{EVAL_TRACK_HEIGHT}" rx="4" ry="4" class="eval-track"/>',
        '    <g clip-path="url(#eval-clip)">',
        f'      <rect x="{EVAL_TRACK_X}" y="{EVAL_TRACK_Y}" width="{EVAL_TRACK_WIDTH}" '
        f'height="{EVAL_TRACK_HEIGHT}" class="eval-fill"/>',
        "    </g>",
        f'    <rect x="{EVAL_TRACK_X}" y="{EVAL_TRACK_Y}" width="{EVAL_TRACK_WIDTH}" '
        f'height="{EVAL_TRACK_HEIGHT}" rx="4" ry="4" class="eval-border"/>',
        f'    <text x="{eval_cx}" y="{eval_score_y}" text-anchor="middle" '
        'class="eval-score ply_0">0.00</text>',
    ]
    for fr in frames:
        eval_svg.append(
            f'    <text x="{eval_cx}" y="{eval_score_y}" text-anchor="middle" '
            f'class="eval-score ply_{fr.ply}">{html.escape(fr.eval_text)}</text>'
        )

    card_x = EVAL_COL_X
    card_y = BOARD_Y + 492
    card_w = SVG_WIDTH - 2 * EVAL_COL_X
    card_right = card_x + card_w - 14
    captions_svg: list[str] = [
        f'    <rect x="{card_x}" y="{card_y}" width="{card_w}" height="52" rx="8" '
        'class="caption-card"/>',
        f'    <text x="{card_x + 14}" y="{card_y + 31}" class="caption-title">'
        f"{html.escape(white_name)} vs {html.escape(black_name)}</text>",
        '    <g class="ply_0">',
        f'      <text x="{card_right}" y="{card_y + 22}" text-anchor="end" '
        'class="caption-move">Start position</text>',
        f'      <text x="{card_right}" y="{card_y + 40}" text-anchor="end" '
        'class="caption-info">Depth - · 0.00</text>',
        "    </g>",
    ]
    for fr in frames:
        label = _format_caption(fr.ply, fr.san, n_plies, result, termination)
        depth_str = f"{fr.depth}/{fr.seldepth or fr.depth}" if fr.depth else "-"
        info_str = f"Depth {depth_str} · {fr.eval_text}"
        captions_svg.append(
            f'    <g class="ply_{fr.ply}">\n'
            f'      <text x="{card_right}" y="{card_y + 22}" text-anchor="end" '
            f'class="caption-move">{html.escape(label)}</text>\n'
            f'      <text x="{card_right}" y="{card_y + 40}" text-anchor="end" '
            f'class="caption-info">{html.escape(info_str)}</text>\n'
            "    </g>"
        )

    aria = (
        "Replay of an example game, ChessEngine v4 (White) vs v0 (Black), "
        "drawn like the web app's board with its eval bar"
    )
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SVG_WIDTH} {SVG_HEIGHT}" '
        f'width="{SVG_WIDTH}" height="{SVG_HEIGHT}" role="img" '
        f'aria-label="{html.escape(aria)}">',
        "  <style>",
        *css_lines,
        "  </style>",
        _piece_defs_svg(),
        f'  <rect x="0" y="0" width="{SVG_WIDTH}" height="{SVG_HEIGHT}" rx="10" class="svg-bg"/>',
        "  <g>",
        *eval_svg,
        "  </g>",
        "  <g>",
        *squares_svg,
        "  </g>",
        "  <g>",
        *hl_svg,
        *check_svg,
        "  </g>",
        "  <g>",
        *coords_svg,
        "  </g>",
        "  <g>",
        *pieces_svg,
        "  </g>",
        f'  <rect x="{BOARD_X - 2}" y="{BOARD_Y - 2}" width="{SQUARE_SIZE * 8 + 4}" '
        f'height="{SQUARE_SIZE * 8 + 4}" rx="6" class="board-border"/>',
        "  <g>",
        *captions_svg,
        "  </g>",
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


def _trim_pv(line: str, max_pv_moves: int = 6) -> str:
    tokens = line.split()
    if "pv" not in tokens:
        return line
    pv_idx = tokens.index("pv")
    moves = tokens[pv_idx + 1 :]
    if len(moves) <= max_pv_moves:
        return line
    kept = tokens[: pv_idx + 1] + moves[:max_pv_moves]
    return " ".join(kept) + " ..."


def capture_uci_lines(
    engine_path: Path = DEFAULT_V4_ENGINE,
    save_path: Path | None = None,
) -> list[str]:
    """Run the UCI depth-8 script against engine_path and return displayable lines."""
    cmd_input = "uci\nisready\nposition startpos\ngo depth 8\nquit\n"
    proc = subprocess.run(
        [str(engine_path)],
        input=cmd_input,
        text=True,
        capture_output=True,
        timeout=30.0,
        check=True,
    )
    out: list[str] = [
        '$ printf "uci\\nisready\\nposition startpos\\ngo depth 8\\nquit\\n"'
        " | ./engine/build/engine"
    ]
    for raw in proc.stdout.splitlines():
        line = raw.strip()
        if not line or line.startswith("option name ") or line.startswith("id author "):
            continue
        out.append(_trim_pv(line, max_pv_moves=6))
    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return out


def load_or_capture_uci_lines(
    engine_path: Path = DEFAULT_V4_ENGINE,
    cache_path: Path = DEFAULT_TERMINAL_TXT,
    *,
    capture: bool = False,
) -> list[str]:
    """Load saved UCI capture lines if present unless capture=True."""
    if not capture and cache_path.exists():
        return [ln for ln in cache_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return capture_uci_lines(engine_path, save_path=cache_path)


def generate_terminal_svg(lines: list[str]) -> str:
    """Render terminal lines as a looping animated SVG with reduced-motion support."""
    line_height = 20
    pad_top = 56
    pad_bottom = 30
    max_chars = max((len(line) for line in lines), default=60)
    width = max(760, max_chars * 8 + 48)
    height = max(200, pad_top + len(lines) * line_height + pad_bottom)

    step_sec = 0.28
    hold_sec = 3.0
    total = max(len(lines), 1) * step_sec + hold_sec

    css_lines: list[str] = [
        "    .term-title { font-family: system-ui, sans-serif; font-size: 12px; "
        "font-weight: 600; fill: #8b949e; }",
        "    .tline { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, "
        "Consolas, monospace; font-size: 12.5px; opacity: 1; }",
        "    .t-cmd { fill: #79c0ff; font-weight: 600; }",
        "    .t-info { fill: #c9d1d9; }",
        "    .t-best { fill: #7ee787; font-weight: 700; }",
        "    .t-ok { fill: #a5d6ff; }",
        "    @keyframes cursor_blink { 0%, 49% { opacity: 1; } 50%, 100% { opacity: 0; } }",
        "    .cursor { fill: #7ee787; opacity: 1; "
        "animation: cursor_blink 1.0s step-end infinite; }",
    ]

    text_nodes: list[str] = []
    for idx, raw in enumerate(lines):
        t_show = idx * step_sec
        fade_end = min(total - 0.5, t_show + 0.16)
        hide_stop = "0%" if t_show <= 0.0 else f"0%, {_pct(max(0.0, t_show - 0.005), total)}"
        css_lines.append(
            f"    @keyframes tl_{idx} {{ "
            f"{hide_stop} {{ opacity: 0; }} "
            f"{_pct(fade_end, total)}, {_pct(total - 0.15, total)} {{ opacity: 1; }} "
            f"100% {{ opacity: 0; }} }}"
        )
        css_lines.append(f"    .tl_{idx} {{ animation: tl_{idx} {total:.2f}s linear infinite; }}")

        if raw.startswith("$ "):
            cls = "t-cmd"
        elif raw.startswith("bestmove"):
            cls = "t-best"
        elif raw in {"uciok", "readyok"} or raw.startswith("id "):
            cls = "t-ok"
        else:
            cls = "t-info"

        y = pad_top + idx * line_height
        text_nodes.append(
            f'    <text x="22" y="{y}" class="tline {cls} tl_{idx}">{html.escape(raw)}</text>'
        )

    css_lines.append(
        "    @media (prefers-reduced-motion: reduce) { * { animation: none !important; } }"
    )

    cursor_y = pad_top + max(len(lines) - 1, 0) * line_height + 10
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-label="UCI engine terminal session">',
        "  <style>",
        *css_lines,
        "  </style>",
        f'  <rect x="0" y="0" width="{width}" height="{height}" '
        f'rx="12" fill="#0d1117" stroke="#30363d" stroke-width="2"/>',
        f'  <path d="M2 12 C2 6 6 2 12 2 L{width - 12} 2 C{width - 6} 2 '
        f'{width - 2} 6 {width - 2} 12 L{width - 2} 34 L2 34 Z" fill="#161b22"/>',
        '  <circle cx="20" cy="18" r="5.5" fill="#ff5f56"/>',
        '  <circle cx="38" cy="18" r="5.5" fill="#ffbd2e"/>',
        '  <circle cx="56" cy="18" r="5.5" fill="#27c93f"/>',
        f'  <text x="{width // 2}" y="22" text-anchor="middle" '
        f'class="term-title">ChessEngine v4 — UCI</text>',
        "  <g>",
        *text_nodes,
        f'    <rect x="22" y="{cursor_y}" width="8" height="14" rx="1" class="cursor"/>',
        "  </g>",
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate README SVG assets and example game.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_game = sub.add_parser("game", help="Play deterministic v4 vs v0 example game at depth 6.")
    p_game.add_argument("--v4", type=Path, default=DEFAULT_V4_ENGINE)
    p_game.add_argument("--v0", type=Path, default=DEFAULT_V0_ENGINE)
    p_game.add_argument("--output", type=Path, default=DEFAULT_GAME_JSON)

    p_evals = sub.add_parser("evals", help="Attach v4 depth-6 evaluations to example-game.json.")
    p_evals.add_argument("--engine", type=Path, default=DEFAULT_V4_ENGINE)
    p_evals.add_argument("--input", type=Path, default=DEFAULT_GAME_JSON)
    p_evals.add_argument("--depth", type=int, default=6)

    p_replay = sub.add_parser("replay", help="Generate docs/images/replay.svg from JSON.")
    p_replay.add_argument("--input", type=Path, default=DEFAULT_GAME_JSON)
    p_replay.add_argument("--output", type=Path, default=DEFAULT_REPLAY_SVG)

    p_term = sub.add_parser("terminal", help="Generate docs/images/uci-demo.svg from UCI output.")
    p_term.add_argument("--engine", type=Path, default=DEFAULT_V4_ENGINE)
    p_term.add_argument("--input", type=Path, default=DEFAULT_TERMINAL_TXT)
    p_term.add_argument(
        "--capture", action="store_true", help="Re-capture live UCI output before rendering."
    )
    p_term.add_argument("--output", type=Path, default=DEFAULT_TERMINAL_SVG)

    p_all = sub.add_parser("all", help="Run game, replay, and terminal generators.")
    p_all.add_argument("--v4", type=Path, default=DEFAULT_V4_ENGINE)
    p_all.add_argument("--v0", type=Path, default=DEFAULT_V0_ENGINE)
    p_all.add_argument("--game-json", type=Path, default=DEFAULT_GAME_JSON)
    p_all.add_argument("--replay-svg", type=Path, default=DEFAULT_REPLAY_SVG)
    p_all.add_argument("--terminal-txt", type=Path, default=DEFAULT_TERMINAL_TXT)
    p_all.add_argument("--terminal-svg", type=Path, default=DEFAULT_TERMINAL_SVG)
    p_all.add_argument(
        "--capture", action="store_true", help="Re-capture live UCI output before rendering."
    )

    args = parser.parse_args(argv)

    if args.command == "game":
        payload = generate_example_game(args.v4, args.v0, args.output)
        print(f"Wrote {args.output} ({payload['plies']} plies, result {payload['result']})")
        return 0

    if args.command == "evals":
        payload = evaluate_existing_game(args.engine, args.input, depth=args.depth)
        print(f"Updated evals in {args.input} ({payload['plies']} plies, depth {args.depth})")
        return 0

    if args.command == "replay":
        data = json.loads(args.input.read_text(encoding="utf-8"))
        svg = generate_replay_svg(data)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(svg, encoding="utf-8")
        print(f"Wrote {args.output} ({len(svg.encode('utf-8'))} bytes)")
        return 0

    if args.command == "terminal":
        lines = load_or_capture_uci_lines(args.engine, args.input, capture=args.capture)
        svg = generate_terminal_svg(lines)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(svg, encoding="utf-8")
        print(f"Wrote {args.output} ({len(svg.encode('utf-8'))} bytes)")
        return 0

    if args.command == "all":
        payload = generate_example_game(args.v4, args.v0, args.game_json)
        replay_svg = generate_replay_svg(payload)
        args.replay_svg.parent.mkdir(parents=True, exist_ok=True)
        args.replay_svg.write_text(replay_svg, encoding="utf-8")

        lines = load_or_capture_uci_lines(args.v4, args.terminal_txt, capture=args.capture)
        term_svg = generate_terminal_svg(lines)
        args.terminal_svg.parent.mkdir(parents=True, exist_ok=True)
        args.terminal_svg.write_text(term_svg, encoding="utf-8")

        print(
            f"Generated {args.game_json} ({payload['plies']} plies), "
            f"{args.replay_svg} ({len(replay_svg.encode('utf-8'))} B), "
            f"{args.terminal_svg} ({len(term_svg.encode('utf-8'))} B)"
        )
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
