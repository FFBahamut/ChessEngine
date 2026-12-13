from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = ROOT_DIR / "engine" / "build" / "engine"


def get_engine_path() -> Path:
    return Path(os.environ.get("CHESS_ENGINE", str(DEFAULT_ENGINE)))


def run_perft(fen: str, depth: int) -> int:
    engine = get_engine_path()
    proc = subprocess.run(
        [str(engine), "perft", str(depth), fen],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    match = re.search(r"Nodes:\s*(\d+)", proc.stdout)
    assert match is not None, f"Unexpected perft output: {proc.stdout!r}"
    return int(match.group(1))


START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
KIWIPETE_FEN = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq -"
POS3_FEN = "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - -"
POS4_FEN = "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1"
POS5_FEN = "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8"

PERFT_CASES = [
    ("startpos", START_FEN, 1, 20),
    ("startpos", START_FEN, 2, 400),
    ("startpos", START_FEN, 3, 8902),
    ("startpos", START_FEN, 4, 197281),
    ("kiwipete", KIWIPETE_FEN, 1, 48),
    ("kiwipete", KIWIPETE_FEN, 2, 2039),
    ("kiwipete", KIWIPETE_FEN, 3, 97862),
    ("kiwipete", KIWIPETE_FEN, 4, 4085603),
    ("pos3", POS3_FEN, 1, 14),
    ("pos3", POS3_FEN, 2, 191),
    ("pos3", POS3_FEN, 3, 2812),
    ("pos3", POS3_FEN, 4, 43238),
    ("pos4", POS4_FEN, 1, 6),
    ("pos4", POS4_FEN, 2, 264),
    ("pos4", POS4_FEN, 3, 9467),
    ("pos4", POS4_FEN, 4, 422333),
    ("pos5", POS5_FEN, 1, 44),
    ("pos5", POS5_FEN, 2, 1486),
    ("pos5", POS5_FEN, 3, 62379),
    ("pos5", POS5_FEN, 4, 2103487),
]

SLOW_PERFT_CASES = [
    ("startpos", START_FEN, 5, 4865609),
    ("startpos", START_FEN, 6, 119060324),
    ("pos3", POS3_FEN, 5, 674624),
]


@pytest.mark.parametrize("name,fen,depth,expected", PERFT_CASES)
def test_perft(name: str, fen: str, depth: int, expected: int) -> None:
    assert run_perft(fen, depth) == expected, f"Failed {name} depth {depth}"


@pytest.mark.slow
@pytest.mark.parametrize("name,fen,depth,expected", SLOW_PERFT_CASES)
def test_perft_slow(name: str, fen: str, depth: int, expected: int) -> None:
    assert run_perft(fen, depth) == expected, f"Failed {name} depth {depth}"


def test_perft_check_oracle() -> None:
    from tools.perft_check import check_against_python_chess

    ok, msg = check_against_python_chess(get_engine_path(), playouts=200, seed=42)
    if msg.startswith("SKIPPED:"):
        pytest.skip(msg)
    assert ok, msg
