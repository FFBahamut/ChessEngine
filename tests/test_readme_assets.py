"""Fixture-only tests for README SVG generation helpers."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import chess

from tools.make_readme_assets import (
    BOARD_X,
    BOARD_Y,
    SQUARE_SIZE,
    _trim_pv,
    generate_replay_svg,
    generate_terminal_svg,
)

ALLOWED_URLS = {"http://www.w3.org/2000/svg"}


def _assert_svg_safe(svg_text: str) -> ET.Element:
    assert len(svg_text.encode("utf-8")) < 200 * 1024
    lowered = svg_text.lower()
    assert "<script" not in lowered
    assert "<foreignobject" not in lowered
    assert "@import" not in lowered
    urls = set(re.findall(r"https?://[^\s\"'<>)]+", svg_text))
    assert urls <= ALLOWED_URLS, f"Unexpected URLs in SVG: {urls - ALLOWED_URLS}"
    assert "@media (prefers-reduced-motion: reduce)" in svg_text
    assert "animation: none !important" in svg_text
    return ET.fromstring(svg_text)


def _sq_xy(sq: chess.Square) -> tuple[int, int]:
    return (
        BOARD_X + chess.square_file(sq) * SQUARE_SIZE,
        BOARD_Y + (7 - chess.square_rank(sq)) * SQUARE_SIZE,
    )


def test_replay_fixture_game_xml_safety_capture_and_determinism() -> None:
    game_data = {
        "white": "ChessEngine v4",
        "black": "ChessEngine v0",
        "settings": {"start_fen": chess.STARTING_FEN, "depth": 6},
        "result": "*",
        "moves": [
            {"ply": 1, "uci": "e2e4", "san": "e4"},
            {"ply": 2, "uci": "e7e5", "san": "e5"},
            {"ply": 3, "uci": "g1f3", "san": "Nf3"},
            {"ply": 4, "uci": "b8c6", "san": "Nc6"},
            {"ply": 5, "uci": "d2d4", "san": "d4"},
            {"ply": 6, "uci": "e5d4", "san": "exd4"},
            {"ply": 7, "uci": "f3d4", "san": "Nxd4"},
            {"ply": 8, "uci": "g8f6", "san": "Nf6"},
        ],
    }

    svg1 = generate_replay_svg(game_data)
    svg2 = generate_replay_svg(game_data)
    assert svg1 == svg2

    root = _assert_svg_safe(svg1)
    assert root.attrib["width"]
    assert root.attrib["height"]
    assert root.attrib["viewBox"]
    assert "<defs>" in svg1
    assert '<use href="#wP"/>' in svg1
    assert "Move 8/8: 4... Nf6" in svg1

    # d4 white pawn was captured at ply 6 -> must have an opacity fade-out keyframe
    d4_x, d4_y = _sq_xy(chess.D4)
    m_d4 = re.search(rf"\.(p\d+)\s*\{{[^}}]*translate\({d4_x}px,\s*{d4_y}px\)", svg1)
    # Wait: the pawn starts at d2, moves to d4, and is captured
    d2_x, d2_y = _sq_xy(chess.D2)
    m_d2 = re.search(rf"\.(p\d+)\s*\{{[^}}]*translate\({d2_x}px,\s*{d2_y}px\)", svg1)
    assert m_d4 is None
    assert m_d2 is not None
    pawn_pid = m_d2.group(1)
    assert f"@keyframes o_{pawn_pid}" in svg1
    assert f"o_{pawn_pid}" in svg1 and "opacity: 0;" in svg1


def test_replay_castling_animates_rook() -> None:
    game_data = {
        "settings": {
            "start_fen": "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1",
        },
        "result": "*",
        "moves": [
            {"ply": 1, "uci": "e1g1", "san": "O-O"},
        ],
    }
    svg = generate_replay_svg(game_data)
    _assert_svg_safe(svg)

    h1_x, h1_y = _sq_xy(chess.H1)
    f1_x, f1_y = _sq_xy(chess.F1)
    m_rook = re.search(rf"\.(p\d+)\s*\{{[^}}]*translate\({h1_x}px,\s*{h1_y}px\)", svg)
    assert m_rook is not None
    rook_pid = m_rook.group(1)
    assert f"m_{rook_pid}" in svg
    kf_match = re.search(rf"@keyframes m_{rook_pid}\s*\{{([^\n]+)\}}", svg)
    assert kf_match is not None
    assert f"translate({f1_x}px, {f1_y}px)" in kf_match.group(1)


def test_replay_en_passant_removes_captured_pawn() -> None:
    game_data = {
        "settings": {
            "start_fen": "rnbqkbnr/ppp1pppp/8/3pP3/8/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 3",
        },
        "result": "*",
        "moves": [
            {"ply": 1, "uci": "e5d6", "san": "exd6"},
        ],
    }
    svg = generate_replay_svg(game_data)
    _assert_svg_safe(svg)

    d5_x, d5_y = _sq_xy(chess.D5)
    m_d5 = re.search(rf"\.(p\d+)\s*\{{[^}}]*translate\({d5_x}px,\s*{d5_y}px\)", svg)
    assert m_d5 is not None
    ep_pid = m_d5.group(1)
    assert f"@keyframes o_{ep_pid}" in svg
    assert re.search(rf"@keyframes o_{ep_pid}.*opacity:\s*0", svg)


def test_replay_promotion_swaps_piece() -> None:
    game_data = {
        "settings": {
            "start_fen": "4k3/P7/8/8/8/8/8/4K3 w - - 0 1",
        },
        "result": "*",
        "moves": [
            {"ply": 1, "uci": "a7a8q", "san": "a8=Q+"},
        ],
    }
    svg = generate_replay_svg(game_data)
    _assert_svg_safe(svg)

    a7_x, a7_y = _sq_xy(chess.A7)
    a8_x, a8_y = _sq_xy(chess.A8)
    m_pawn = re.search(rf"\.(p\d+)\s*\{{[^}}]*translate\({a7_x}px,\s*{a7_y}px\)", svg)
    assert m_pawn is not None
    pawn_pid = m_pawn.group(1)
    assert f"@keyframes o_{pawn_pid}" in svg

    m_queen = re.search(r'<g class="(p\d+)"><use href="#wQ"/></g>', svg)
    assert m_queen is not None
    queen_pid = m_queen.group(1)
    assert re.search(
        rf"\.{queen_pid}\s*\{{[^}}]*translate\({a8_x}px,\s*{a8_y}px\);\s*opacity:\s*0;",
        svg,
    )
    assert f"@keyframes o_{queen_pid}" in svg
    assert re.search(rf"@keyframes o_{queen_pid}.*opacity:\s*1", svg)


def test_terminal_svg_keeps_lines_and_is_deterministic() -> None:
    sample_lines = [
        '$ printf "uci\\nisready\\nposition startpos\\ngo depth 8\\nquit\\n"'
        " | ./engine/build/engine",
        "id name ChessEngine",
        "uciok",
        "readyok",
        _trim_pv(
            "info depth 8 seldepth 17 score cp 20 nodes 31778 nps 1869294 time 17 "
            "pv e2e4 d7d5 e4e5 e7e6 d2d4 b8c6 g1f3 a7a6",
            max_pv_moves=6,
        ),
        "bestmove e2e4",
    ]

    svg1 = generate_terminal_svg(sample_lines)
    svg2 = generate_terminal_svg(sample_lines)
    assert svg1 == svg2

    root = _assert_svg_safe(svg1)
    texts = [el.text or "" for el in root.iter("{http://www.w3.org/2000/svg}text")]
    for line in sample_lines:
        assert line in texts
    assert "d2d4 b8c6 ..." in svg1
    assert "g1f3" not in svg1
