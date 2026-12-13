from __future__ import annotations

import os
import random
import re
import subprocess
import time
from pathlib import Path

import pytest

from tools.uci_client import UCIClient

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = ROOT_DIR / "engine" / "build" / "engine"


def get_engine_path() -> Path:
    return Path(os.environ.get("CHESS_ENGINE", str(DEFAULT_ENGINE)))


def flip_fen_colors(fen: str) -> str:
    parts = fen.split()
    board, stm, castling, ep = parts[0], parts[1], parts[2], parts[3]
    halfmove = parts[4] if len(parts) > 4 else "0"
    fullmove = parts[5] if len(parts) > 5 else "1"

    ranks = board.split("/")[::-1]
    flipped_ranks = ["".join(c.swapcase() for c in r) for r in ranks]
    flipped_board = "/".join(flipped_ranks)
    flipped_stm = "b" if stm == "w" else "w"

    if castling == "-":
        flipped_castling = "-"
    else:
        swapped = "".join(c.swapcase() for c in castling)
        ordered = "".join(c for c in "KQkq" if c in swapped)
        flipped_castling = ordered or "-"

    if ep == "-":
        flipped_ep = "-"
    else:
        flipped_ep = f"{ep[0]}{9 - int(ep[1])}"

    return f"{flipped_board} {flipped_stm} {flipped_castling} {flipped_ep} {halfmove} {fullmove}"


def eval_fen(fen: str) -> int:
    proc = subprocess.run(
        [str(get_engine_path()), "eval", fen],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    m = re.search(r"Eval:\s*(-?\d+)", proc.stdout)
    assert m is not None, f"Unexpected eval output: {proc.stdout!r}"
    return int(m.group(1))


@pytest.mark.parametrize(
    "fen",
    [
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
        "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
        "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/2NP1N2/PPP2PPP/R1BQK2R b KQkq - 0 5",
        "4rrk1/pp1n1ppp/2p5/3pP3/3P4/2NB4/PP3PPP/R3R1K1 w - - 0 15",
        "8/1p3pk1/p5p1/P2P4/1P6/6P1/5P1P/3R2K1 w - - 0 32",
    ],
)
def test_eval_color_flip_symmetry(fen: str) -> None:
    flipped = flip_fen_colors(fen)
    assert eval_fen(fen) == eval_fen(flipped)


MATE_POSITIONS = [
    ("M1_back_rank", "6k1/5ppp/8/8/8/8/8/4R1K1 w - - 0 1", {"e1e8"}, 1),
    ("M1_ladder_rook", "6k1/R7/8/8/8/8/1R6/6K1 w - - 0 1", {"b2b8"}, 1),
    ("M1_black_diag", "6k1/8/8/8/8/1b6/4qPPP/6K1 b - - 0 1", {"e2e1", "e2d1"}, 1),
    ("M1_knight_smother", "r5rk/6pp/7N/8/8/8/8/6K1 w - - 0 1", {"h6f7"}, 1),
    ("M1_arabian", "7k/8/5NK1/8/8/8/8/R7 w - - 0 1", {"a1a8", "a1h1"}, 1),
    (
        "M2_legal",
        "2bqkbn1/2pppp2/np2N3/r3P1p1/p2N2B1/5Q2/PPPPKPP1/RNB2r2 w - - 0 1",
        {"f3f7"},
        2,
    ),
    (
        "M2_morphy",
        "r2qkb1r/pp2nppp/3p4/2pNN1B1/2BnP3/3P4/PPP2PPP/R2bK2R w KQkq - 1 10",
        {"d5f6"},
        2,
    ),
    (
        "M2_black_queen_sac",
        "r3k2r/ppp2Npp/1b5n/4p2b/2B1P2q/BQP2P2/P5PP/RN5K b kq - 0 1",
        {"h4e1"},
        2,
    ),
    (
        "M2_opera",
        "4kb1r/p2n1ppp/4q3/4p1B1/4P3/1Q6/PPP2PPP/2KR4 w k - 1 1",
        {"b3b8"},
        2,
    ),
    (
        "M2_kq_corner",
        "7k/8/5K2/8/8/8/8/2Q5 w - - 0 1",
        {"f6f7", "f6g6", "c1c7", "c1h6", "c1g5", "c1g1"},
        2,
    ),
]


@pytest.mark.parametrize("name,fen,expected_moves,mate_in", MATE_POSITIONS)
def test_forced_mates(
    name: str, fen: str, expected_moves: set[str], mate_in: int
) -> None:
    with UCIClient(get_engine_path(), timeout=15.0) as client:
        client.uci()
        client.isready()
        client.position(fen)
        res = client.go(depth=5)
        assert res.bestmove in expected_moves, (
            f"{name}: expected one of {expected_moves}, got {res.bestmove}"
        )
        assert res.info is not None
        assert res.info.score_mate == mate_in, (
            f"{name}: expected mate {mate_in}, got {res.info}"
        )


def test_uci_protocol_and_stop_latency() -> None:
    with UCIClient(get_engine_path(), timeout=10.0) as client:
        uci_lines = client.uci()
        assert any("id name" in line for line in uci_lines)
        assert any("option name NullMove" in line for line in uci_lines)
        assert any("option name LMR" in line for line in uci_lines)
        assert any("option name Aspiration" in line for line in uci_lines)
        assert any("option name Hash" in line for line in uci_lines)
        assert any("option name Threads" in line for line in uci_lines)

        client.isready()
        client.setoption("Hash", 32)
        client.setoption("NullMove", False)
        client.setoption("LMR", False)
        client.setoption("Aspiration", False)
        client.isready()

        # Malformed lines must not crash engine
        client.send("boguscommand foo bar")
        client.send("setoption name UnknownOption value 123")
        client.send("position fen not_a_valid_fen")
        client.isready()

        # Depth search
        client.position("startpos", ["e2e4", "e7e5"])
        res_d = client.go(depth=4)
        assert len(res_d.bestmove) in (4, 5)
        assert res_d.info is not None and res_d.info.depth == 4

        # Nodes search
        res_n = client.go(nodes=500)
        assert len(res_n.bestmove) in (4, 5)

        # Movetime search
        res_mt = client.go(movetime=40)
        assert len(res_mt.bestmove) in (4, 5)

        # Clock search (wtime/btime/winc/binc)
        res_wt = client.go(wtime=1000, btime=1000, winc=50, binc=50)
        assert len(res_wt.bestmove) in (4, 5)

        # Infinite + stop within 50 ms
        client.position("startpos")
        client.start_go(infinite=True)
        time.sleep(0.03)
        t0 = time.monotonic()
        res_stop = client.stop(timeout=1.0)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        assert len(res_stop.bestmove) in (4, 5)
        assert elapsed_ms < 50.0, f"stop took {elapsed_ms:.1f} ms (>= 50 ms)"


def test_beats_random_player_20_0_at_depth_4() -> None:
    import chess  # type: ignore[import-not-found]

    rng = random.Random(2026)
    wins = 0
    draws = 0
    losses = 0

    with UCIClient(get_engine_path(), timeout=15.0) as client:
        client.uci()
        for game_idx in range(20):
            client.ucinewgame()
            board = chess.Board()
            engine_color = chess.WHITE if (game_idx % 2 == 0) else chess.BLACK

            # Capped at 100 plies per side (200 half-moves total)
            for _ in range(200):
                if board.is_game_over(claim_draw=True):
                    break
                if board.turn == engine_color:
                    moves_uci = [m.uci() for m in board.move_stack]
                    client.position("startpos", moves_uci)
                    res = client.go(depth=4)
                    move = chess.Move.from_uci(res.bestmove)
                    assert move in board.legal_moves
                    board.push(move)
                else:
                    move = rng.choice(list(board.legal_moves))
                    board.push(move)

            outcome = board.outcome(claim_draw=True)
            if outcome is None or outcome.winner is None:
                draws += 1
            elif outcome.winner == engine_color:
                wins += 1
            else:
                losses += 1

    assert (wins, draws, losses) == (20, 0, 0), (
        f"Expected 20-0 vs random at depth 4, got W={wins} D={draws} L={losses}"
    )
