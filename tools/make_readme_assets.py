"""Generate deterministic example game and animated SVG assets for README.md."""

from __future__ import annotations

import argparse
import html
import json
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
HOLD_SECONDS = 3.0
SQUARE_SIZE = 60
BOARD_X = 44
BOARD_Y = 20
SVG_WIDTH = 548
SVG_HEIGHT = 592

LIGHT_SQUARE = "#f0d9b5"
DARK_SQUARE = "#b58863"
HIGHLIGHT_COLOR = "#f6f669"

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
    """Return original geometric vector shapes for all 12 chess pieces (60x60 box)."""
    w_fill = "#ffffff"
    w_stroke = "#1f2328"
    b_fill = "#24292f"
    b_stroke = "#0d1117"
    b_accent = "#d0d7de"

    def wrap(pid: str, body: str) -> str:
        return f'    <g id="{pid}">\n{body}\n    </g>'

    def pawn_body(fill: str, stroke: str) -> str:
        return (
            f'      <circle cx="30" cy="18" r="7" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="2.2"/>\n'
            f'      <path d="M23 26 C21 34 18 40 16 44 L44 44 C42 40 39 34 37 26 Z" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2.2" stroke-linejoin="round"/>\n'
            f'      <rect x="14" y="44" width="32" height="6" rx="2.5" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2.2"/>'
        )

    def rook_body(fill: str, stroke: str, detail: str) -> str:
        return (
            f'      <polygon points="16,13 21,13 21,18 27,18 27,13 33,13 33,18 39,18 39,13 44,13 '
            f'44,23 39,26 39,42 44,45 44,50 16,50 16,45 21,42 21,26 16,23" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2.2" stroke-linejoin="round"/>\n'
            f'      <line x1="21" y1="26" x2="39" y2="26" stroke="{detail}" stroke-width="1.8"/>\n'
            f'      <line x1="21" y1="42" x2="39" y2="42" stroke="{detail}" stroke-width="1.8"/>'
        )

    def knight_body(fill: str, stroke: str, detail: str) -> str:
        return (
            f'      <path d="M18 45 L44 45 L42 36 C42 24 38 14 27 12 L24 8 L20 13 '
            f'L14 22 L17 26 L24 23 L26 27 C21 31 18 37 18 45 Z" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2.2" stroke-linejoin="round"/>\n'
            f'      <circle cx="22" cy="18" r="1.7" fill="{detail}"/>\n'
            f'      <rect x="14" y="45" width="32" height="5" rx="2" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2.2"/>'
        )

    def bishop_body(fill: str, stroke: str, detail: str) -> str:
        return (
            f'      <circle cx="30" cy="11" r="3" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="2"/>\n'
            f'      <path d="M30 14 C21 20 19 30 22 41 L38 41 C41 30 39 20 30 14 Z" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2.2" stroke-linejoin="round"/>\n'
            f'      <line x1="25" y1="23" x2="34" y2="32" stroke="{detail}" '
            f'stroke-width="2" stroke-linecap="round"/>\n'
            f'      <line x1="27" y1="30" x2="33" y2="24" stroke="{detail}" '
            f'stroke-width="2" stroke-linecap="round"/>\n'
            f'      <rect x="15" y="42" width="30" height="7" rx="2.5" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2.2"/>'
        )

    def queen_body(fill: str, stroke: str, detail: str) -> str:
        return (
            f'      <circle cx="13" cy="18" r="2.6" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="1.8"/>\n'
            f'      <circle cx="21" cy="13" r="2.6" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="1.8"/>\n'
            f'      <circle cx="30" cy="11" r="2.8" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="1.8"/>\n'
            f'      <circle cx="39" cy="13" r="2.6" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="1.8"/>\n'
            f'      <circle cx="47" cy="18" r="2.6" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="1.8"/>\n'
            f'      <polygon points="14,21 21,34 21,16 28,33 30,14 '
            f'32,33 39,16 39,34 46,21 42,43 18,43" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2.2" stroke-linejoin="round"/>\n'
            f'      <rect x="15" y="43" width="30" height="7" rx="2.5" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2.2"/>\n'
            f'      <line x1="19" y1="40" x2="41" y2="40" stroke="{detail}" stroke-width="1.6"/>'
        )

    def king_body(fill: str, stroke: str, detail: str) -> str:
        return (
            f'      <rect x="28" y="8" width="4" height="11" rx="1" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="1.6"/>\n'
            f'      <rect x="24" y="11" width="12" height="4" rx="1" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="1.6"/>\n'
            f'      <path d="M18 43 L42 43 C46 31 44 21 36 21 C32 21 30 25 30 25 '
            f'C30 25 28 21 24 21 C16 21 14 31 18 43 Z" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2.2" stroke-linejoin="round"/>\n'
            f'      <rect x="15" y="43" width="30" height="7" rx="2.5" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2.2"/>\n'
            f'      <line x1="19" y1="39" x2="41" y2="39" stroke="{detail}" stroke-width="1.6"/>'
        )

    defs = [
        wrap("wP", pawn_body(w_fill, w_stroke)),
        wrap("bP", pawn_body(b_fill, b_stroke)),
        wrap("wR", rook_body(w_fill, w_stroke, w_stroke)),
        wrap("bR", rook_body(b_fill, b_stroke, b_accent)),
        wrap("wN", knight_body(w_fill, w_stroke, w_stroke)),
        wrap("bN", knight_body(b_fill, b_stroke, b_accent)),
        wrap("wB", bishop_body(w_fill, w_stroke, w_stroke)),
        wrap("bB", bishop_body(b_fill, b_stroke, b_accent)),
        wrap("wQ", queen_body(w_fill, w_stroke, w_stroke)),
        wrap("bQ", queen_body(b_fill, b_stroke, b_accent)),
        wrap("wK", king_body(w_fill, w_stroke, w_stroke)),
        wrap("bK", king_body(b_fill, b_stroke, b_accent)),
    ]
    return "  <defs>\n" + "\n".join(defs) + "\n  </defs>"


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

    with UCIClient(v4_engine, timeout=30.0) as white, UCIClient(v0_engine, timeout=30.0) as black:
        for eng in (white, black):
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
            moves_out.append({"ply": ply, "uci": go_res.bestmove, "san": san})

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


def _build_piece_timeline(
    start_fen: str, moves: list[dict[str, Any]]
) -> tuple[list[PieceTrack], list[tuple[int, chess.Square, chess.Square, str]]]:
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

    highlights: list[tuple[int, chess.Square, chess.Square, str]] = []
    for idx, entry in enumerate(moves, start=1):
        uci = entry["uci"]
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError(f"Illegal move in replay data at ply {idx}: {uci}")

        san = entry.get("san") or board.san(move)
        highlights.append((idx, move.from_square, move.to_square, san))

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

    return list(tracks.values()), highlights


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


def _format_caption(ply: int, san: str, total_plies: int, result: str) -> str:
    move_no = (ply + 1) // 2
    prefix = f"{move_no}." if ply % 2 == 1 else f"{move_no}..."
    text = f"Move {ply}/{total_plies}: {prefix} {san}"
    if ply == total_plies and result != "*":
        text += f"  ({result})"
    return text


def generate_replay_svg(game_data: dict[str, Any]) -> str:
    """Render an animated pure-CSS SVG replay from a game JSON payload."""
    settings = game_data.get("settings", {})
    start_fen = settings.get("start_fen", chess.STARTING_FEN)
    moves = game_data.get("moves", [])
    result = game_data.get("result", "*")
    white_name = game_data.get("white", "ChessEngine v4")
    black_name = game_data.get("black", "ChessEngine v0")

    tracks, highlights = _build_piece_timeline(start_fen, moves)
    n_plies = len(highlights)
    total = max(n_plies, 1) * PLY_SECONDS + HOLD_SECONDS

    css_lines: list[str] = [
        "    .board-label { font-family: system-ui, sans-serif; font-size: 12px; "
        "font-weight: 600; fill: #9ba3b0; }",
        "    .caption-title { font-family: system-ui, sans-serif; font-size: 13px; "
        "font-weight: 600; fill: #e6edf3; }",
        "    .caption-move { font-family: system-ui, sans-serif; font-size: 13px; "
        "font-weight: 700; fill: #7ee787; }",
    ]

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

    for idx, _fsq, _tsq, _san in highlights:
        t_start = (idx - 1) * PLY_SECONDS
        t_end = None if idx == n_plies else idx * PLY_SECONDS
        css_lines.append("    " + _window_keyframes(f"hl_{idx}", t_start, t_end, total))
        css_lines.append(
            f"    .hl_{idx} {{ opacity: 0; animation: hl_{idx} {total:.2f}s linear infinite; }}"
        )

        css_lines.append("    " + _window_keyframes(f"cap_{idx}", t_start, t_end, total))
        css_lines.append(
            f"    .cap_{idx} {{ opacity: 0; animation: cap_{idx} {total:.2f}s linear infinite; }}"
        )

    if n_plies > 0:
        css_lines.append("    @keyframes cap_0 { 0%, 100% { opacity: 0; } }")
        css_lines.append(
            f"    .cap_0 {{ opacity: 1; animation: cap_0 {total:.2f}s linear infinite; }}"
        )
    else:
        css_lines.append("    .cap_0 { opacity: 1; }")

    css_lines.append(
        "    @media (prefers-reduced-motion: reduce) { * { animation: none !important; } }"
    )

    squares_svg: list[str] = []
    for r_idx in range(7, -1, -1):
        for f_idx in range(8):
            x = BOARD_X + f_idx * SQUARE_SIZE
            y = BOARD_Y + (7 - r_idx) * SQUARE_SIZE
            color = LIGHT_SQUARE if (f_idx + r_idx) % 2 == 1 else DARK_SQUARE
            squares_svg.append(
                f'    <rect x="{x}" y="{y}" width="{SQUARE_SIZE}" '
                f'height="{SQUARE_SIZE}" fill="{color}"/>'
            )

    coords_svg: list[str] = []
    for f_idx, ch in enumerate("abcdefgh"):
        cx = BOARD_X + f_idx * SQUARE_SIZE + SQUARE_SIZE // 2
        coords_svg.append(
            f'    <text x="{cx}" y="{BOARD_Y + 498}" '
            f'text-anchor="middle" class="board-label">{ch}</text>'
        )
    for r_idx in range(8):
        cy = BOARD_Y + (7 - r_idx) * SQUARE_SIZE + 35
        coords_svg.append(
            f'    <text x="{BOARD_X - 16}" y="{cy}" '
            f'text-anchor="middle" class="board-label">{r_idx + 1}</text>'
        )

    hl_svg: list[str] = []
    for idx, fsq, tsq, _san in highlights:
        fx, fy = _square_xy(fsq)
        tx, ty = _square_xy(tsq)
        hl_svg.append(
            f'    <g class="hl_{idx}">'
            f'<rect x="{fx}" y="{fy}" width="{SQUARE_SIZE}" height="{SQUARE_SIZE}" '
            f'fill="{HIGHLIGHT_COLOR}" fill-opacity="0.45"/>'
            f'<rect x="{tx}" y="{ty}" width="{SQUARE_SIZE}" height="{SQUARE_SIZE}" '
            f'fill="{HIGHLIGHT_COLOR}" fill-opacity="0.55"/>'
            f"</g>"
        )

    pieces_svg: list[str] = []
    for tr in tracks:
        pieces_svg.append(f'    <g class="{tr.pid}"><use href="#{tr.symbol}"/></g>')

    cap_y = BOARD_Y + 544
    captions_svg: list[str] = [
        f'    <rect x="{BOARD_X}" y="{BOARD_Y + 514}" width="480" height="44" '
        f'rx="8" fill="#161b22" stroke="#30363d"/>',
        f'    <text x="{BOARD_X + 14}" y="{cap_y}" class="caption-title">'
        f"{html.escape(white_name)} vs {html.escape(black_name)}</text>",
        f'    <text x="{BOARD_X + 466}" y="{cap_y}" text-anchor="end" '
        f'class="caption-move cap_0">Start position</text>',
    ]
    for idx, _fsq, _tsq, san in highlights:
        label = _format_caption(idx, san, n_plies, result)
        captions_svg.append(
            f'    <text x="{BOARD_X + 466}" y="{cap_y}" text-anchor="end" '
            f'class="caption-move cap_{idx}">{html.escape(label)}</text>'
        )

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SVG_WIDTH} {SVG_HEIGHT}" '
        f'width="{SVG_WIDTH}" height="{SVG_HEIGHT}" role="img" '
        f'aria-label="Animated chess game replay">',
        "  <style>",
        *css_lines,
        "  </style>",
        _piece_defs_svg(),
        f'  <rect x="0" y="0" width="{SVG_WIDTH}" height="{SVG_HEIGHT}" '
        f'rx="14" fill="#0d1117" stroke="#30363d" stroke-width="2"/>',
        "  <g>",
        *squares_svg,
        "  </g>",
        "  <g>",
        *hl_svg,
        "  </g>",
        "  <g>",
        *coords_svg,
        "  </g>",
        "  <g>",
        *pieces_svg,
        "  </g>",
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
