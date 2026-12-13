from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = ROOT_DIR / "engine" / "build" / "engine"


def get_engine_path() -> Path:
    return Path(os.environ.get("CHESS_ENGINE", str(DEFAULT_ENGINE)))


def engine_divide(fen: str, depth: int = 1) -> dict[str, int]:
    proc = subprocess.run(
        [str(get_engine_path()), "divide", str(depth), fen],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    out: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line or line.startswith("Nodes searched:"):
            continue
        move_str, cnt = line.split(":", 1)
        out[move_str.strip()] = int(cnt.strip())
    return out


def test_selftest_zobrist_and_unmake() -> None:
    proc = subprocess.run(
        [str(get_engine_path()), "selftest"],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert "selftest passed" in proc.stdout


@pytest.mark.parametrize(
    "fen",
    [
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
        "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
        "rnbqkb1r/pppppppp/5n2/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 1 2",
        "rnbqkbnr/ppp1pppp/8/3pP3/8/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 3",
    ],
)
def test_fen_roundtrip_via_divide(fen: str) -> None:
    import chess  # type: ignore[import-not-found]

    board = chess.Board(fen)
    eng_moves = set(engine_divide(fen, 1).keys())
    ref_moves = {m.uci() for m in board.legal_moves}
    assert eng_moves == ref_moves


def test_castling_rules() -> None:
    # Both sides castling allowed, queenside b1 attacked is legal, d1/c1 attacked is illegal
    fen_ok = "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"
    moves_ok = engine_divide(fen_ok, 1)
    assert "e1g1" in moves_ok
    assert "e1c1" in moves_ok

    # Black rook on d8 attacks d1 -> queenside castling illegal, kingside legal
    fen_through_check = "3r3k/8/8/8/8/8/8/R3K2R w KQ - 0 1"
    moves_tc = engine_divide(fen_through_check, 1)
    assert "e1g1" in moves_tc
    assert "e1c1" not in moves_tc

    # Black rook on e8 puts White king in check -> no castling either side
    fen_in_check = "4r2k/8/8/8/8/8/8/R3K2R w KQ - 0 1"
    moves_ic = engine_divide(fen_in_check, 1)
    assert "e1g1" not in moves_ic
    assert "e1c1" not in moves_ic

    # Black rook on b8 attacks b1 -> queenside castling STILL legal
    fen_b1_attacked = "1r5k/8/8/8/8/8/8/R3K2R w KQ - 0 1"
    moves_b1 = engine_divide(fen_b1_attacked, 1)
    assert "e1c1" in moves_b1


def test_en_passant_edge_cases() -> None:
    # Horizontal discovered check: white king a5, white pawn d5, black pawn c5, black rook h5.
    fen_ep_pinned = "8/8/8/K1pP3r/8/8/8/6k1 w - c6 0 1"
    moves = engine_divide(fen_ep_pinned, 1)
    assert "d5c6" not in moves

    # En passant capturing a checking pawn: black pawn c5 checks king b4, white pawn d5 captures ep.
    fen_ep_evades_check = "8/8/8/2pP4/1K6/8/8/6k1 w - c6 0 1"
    moves_evade = engine_divide(fen_ep_evades_check, 1)
    assert "d5c6" in moves_evade


def test_promotions_and_pins() -> None:
    # White pawn on a7 can push-promote (4) or capture-promote on b8 (4)
    fen_promo = "1n2k3/P7/8/8/8/8/8/4K3 w - - 0 1"
    moves = engine_divide(fen_promo, 1)
    for promo in ("a7a8q", "a7a8r", "a7a8b", "a7a8n", "a7b8q", "a7b8r", "a7b8b", "a7b8n"):
        assert promo in moves

    # Double check: only king moves are legal
    fen_double_check = "4k3/8/8/8/1b6/8/4r3/4K2R w - - 0 1"
    # King on e1 checked by b4 bishop? b4->c3->d2->e1 AND e2 rook! Double check!
    dc_moves = engine_divide(fen_double_check, 1)
    assert all(m.startswith("e1") for m in dc_moves)


def test_checkmate_and_stalemate_movegen() -> None:
    from tools.uci_client import UCIClient

    mate_fen = "6k1/5ppp/8/8/8/8/8/4R1K1 w - - 0 1"
    with UCIClient(get_engine_path()) as client:
        client.uci()
        # After e1e8 it's checkmate -> 0 legal moves
        assert engine_divide("4R1k1/5ppp/8/8/8/8/8/6K1 b - - 1 1", 1) == {}
        client.position("4R1k1/5ppp/8/8/8/8/8/6K1 b - - 1 1")
        res = client.go(depth=2)
        assert res.bestmove == "0000"

        # Stalemate: Black king on h8, White queen on f7, White king on g6
        stalemate_fen = "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"
        assert engine_divide(stalemate_fen, 1) == {}
        client.position(stalemate_fen)
        res_sm = client.go(depth=2)
        assert res_sm.bestmove == "0000"

        # Verify mate in 1 move from mate_fen
        client.position(mate_fen)
        res_m1 = client.go(depth=2)
        assert res_m1.bestmove == "e1e8"
