"""Tests for C++ engine Skill Level, SkillSeed, UCI_LimitStrength, UCI_Elo, and v4 parity."""

from __future__ import annotations

import random
import subprocess
import time
from pathlib import Path

import chess
import pytest

from tools.match import run_match
from tools.uci_client import UCIClient

REPO_ROOT = Path(__file__).resolve().parent.parent
ENGINE_PATH = REPO_ROOT / "engine" / "build" / "engine"
V4_BASELINE_PATH = REPO_ROOT / "engine" / "build-baselines" / "v4" / "engine"
OPENINGS_PATH = REPO_ROOT / "data" / "openings.epd"


def _load_first_fens(n: int = 20) -> list[str]:
    fens: list[str] = []
    for raw in OPENINGS_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        fens.append(line.split(";", 1)[0].strip())
        if len(fens) >= n:
            break
    return fens


def test_default_skill20_matches_v4_baseline_exactly() -> None:
    if not V4_BASELINE_PATH.is_file():
        pytest.skip("v4 baseline binary missing")

    with UCIClient(ENGINE_PATH, timeout=10.0) as c_new, UCIClient(
        V4_BASELINE_PATH, timeout=10.0
    ) as c_v4:
        c_new.uci()
        c_v4.uci()
        c_new.isready()
        c_v4.isready()

        # Startpos depth 6 must remain 7943 nodes
        c_new.position("startpos")
        res_start = c_new.go(depth=6)
        assert res_start.info is not None and res_start.info.nodes == 7943

        # 20 fixed positions at depth 6 must match bestmove and nodes
        for fen in _load_first_fens(20):
            c_new.ucinewgame()
            c_v4.ucinewgame()
            c_new.position(fen)
            c_v4.position(fen)
            r_new = c_new.go(depth=6)
            r_v4 = c_v4.go(depth=6)
            assert r_new.bestmove == r_v4.bestmove
            assert r_new.info is not None and r_v4.info is not None
            assert r_new.info.nodes == r_v4.info.nodes

    # Bench nodes must equal baseline 77819
    p_new = subprocess.run([str(ENGINE_PATH), "bench"], capture_output=True, text=True, check=True)
    assert "Total nodes: 77819" in p_new.stdout


def test_setoption_skill_level_and_uci_elo_handling() -> None:
    with UCIClient(ENGINE_PATH, timeout=10.0) as client:
        lines = client.uci()
        assert any(
            "option name Skill Level type spin default 20 min 0 max 20" in ln for ln in lines
        )
        assert any(
            "option name SkillSeed type spin default 0 min 0 max 2147483647" in ln for ln in lines
        )
        assert any("option name UCI_LimitStrength type check default false" in ln for ln in lines)
        assert any(
            "option name UCI_Elo type spin default 2000 min 1421 max 2518" in ln for ln in lines
        )

        for n in (0, 5, 10, 15, 20, -10, 999, "notanumber"):
            client.setoption("Skill Level", n)
            client.isready()
        client.setoption("Skill Level", 20)
        client.position("startpos")
        res = client.go(depth=6)
        assert res.info is not None and res.info.nodes == 7943

        # Precedence: UCI_LimitStrength true overrides Skill Level 20
        client.setoption("UCI_LimitStrength", True)
        client.setoption("UCI_Elo", 1421)
        client.isready()
        client.position("startpos")
        res_limited = client.go(depth=6)
        assert res_limited.info is not None and res_limited.info.depth == 3

        # Precedence: UCI_LimitStrength false reverts to Skill Level 20
        client.setoption("UCI_LimitStrength", False)
        client.ucinewgame()
        client.position("startpos")
        res_full = client.go(depth=6)
        assert res_full.info is not None and res_full.info.nodes == 7943


def test_200_random_positions_legal_across_skill_levels() -> None:
    rng = random.Random(202612)
    fens: list[str] = []
    for _ in range(200):
        board = chess.Board()
        for _ in range(rng.randint(4, 24)):
            if board.is_game_over():
                break
            board.push(rng.choice(list(board.legal_moves)))
        if not board.is_game_over():
            fens.append(board.fen())
    while len(fens) < 200:
        fens.append(chess.STARTING_FEN)

    with UCIClient(ENGINE_PATH, timeout=15.0) as client:
        client.uci()
        client.setoption("SkillSeed", 777)
        for skill in (0, 5, 10, 15):
            client.setoption("Skill Level", skill)
            client.isready()
            for fen in fens:
                client.position(fen)
                res = client.go(movetime=50)
                board = chess.Board(fen)
                assert chess.Move.from_uci(res.bestmove) in board.legal_moves


def test_skill_seed_reproducibility_and_diversity() -> None:
    with UCIClient(ENGINE_PATH, timeout=10.0) as client:
        client.uci()
        client.setoption("Skill Level", 0)
        client.setoption("SkillSeed", 12345)
        client.isready()

        client.position("startpos")
        first = client.go(depth=6).bestmove
        client.position("startpos")
        second = client.go(depth=6).bestmove
        assert first == second

        distinct: set[str] = set()
        for seed in range(1, 31):
            client.setoption("SkillSeed", seed)
            client.isready()
            client.position("startpos")
            distinct.add(client.go(depth=6).bestmove)
        assert len(distinct) >= 2


def test_weak_level_time_cap_and_stop_latency() -> None:
    with UCIClient(ENGINE_PATH, timeout=10.0) as client:
        client.uci()

        # Skill 0 time cap (15 ms) + 50 ms tolerance even when movetime=2000 requested
        client.setoption("Skill Level", 0)
        client.setoption("SkillSeed", 1)
        client.isready()
        client.position("startpos")
        t0 = time.monotonic()
        res0 = client.go(movetime=2000)
        elapsed0_ms = (time.monotonic() - t0) * 1000.0
        assert len(res0.bestmove) in (4, 5)
        assert elapsed0_ms < 65.0

        # stop latency at skill 0
        client.position("startpos")
        client.start_go(infinite=True)
        time.sleep(0.025)
        t1 = time.monotonic()
        stop0 = client.stop(timeout=1.0)
        assert len(stop0.bestmove) in (4, 5)
        assert (time.monotonic() - t1) * 1000.0 < 50.0

        # stop latency at skill 20
        client.setoption("Skill Level", 20)
        client.isready()
        client.position("startpos")
        client.start_go(infinite=True)
        time.sleep(0.03)
        t2 = time.monotonic()
        stop20 = client.stop(timeout=1.0)
        assert len(stop20.bestmove) in (4, 5)
        assert (time.monotonic() - t2) * 1000.0 < 50.0


@pytest.mark.slow
def test_slow_monotonic_skill_pairs() -> None:
    pairs = [(4, 0), (13, 10), (20, 19)]
    for idx, (strong, weak) in enumerate(pairs):
        summary = run_match(
            ENGINE_PATH,
            ENGINE_PATH,
            games=20,
            movetime_ms=100,
            options1={"Skill Level": strong, "Threads": 1, "Hash": 16},
            options2={"Skill Level": weak, "Threads": 1, "Hash": 16},
            openings_path=OPENINGS_PATH,
            concurrency=4,
            seed=9100 + idx,
            log_jsonl_path=None,
            verbose=False,
            vary_skill_seed=True,
        )
        assert summary.score_pct >= 55.0, (
            f"Expected Skill {strong} >= 55% vs Skill {weak}, got {summary.score_pct:.1f}%"
        )
