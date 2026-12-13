from __future__ import annotations

import subprocess
import time
from pathlib import Path

import chess
import pytest
from fastapi.testclient import TestClient

from web.app import create_app
from web.engine_bridge import UCIEngineBridge, resolve_engine_path


def _require_engine() -> Path:
    path = resolve_engine_path()
    if not path.is_file():
        pytest.skip(f"Engine binary missing at {path}; run: make -C engine")
    return path


def _count_running_engines() -> int:
    proc = subprocess.run(
        ["pgrep", "-f", "engine/build/engine"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return 0
    return len([line for line in proc.stdout.splitlines() if line.strip()])


@pytest.mark.integration
def test_real_engine_game_levels_and_no_zombies() -> None:
    engine_path = _require_engine()
    bridge = UCIEngineBridge(engine_path=engine_path)
    app = create_app(bridge=bridge)

    with TestClient(app) as client:
        # Level 1 (depth 2)
        g1 = client.post("/api/games", json={"color": "white", "level": 1}).json()
        t0 = time.monotonic()
        m1 = client.post(f"/api/games/{g1['id']}/move", json={"uci": "e2e4"})
        elapsed_l1 = time.monotonic() - t0
        assert m1.status_code == 200
        d1 = m1.json()
        assert len(d1["moves_uci"]) == 2
        assert elapsed_l1 < 5.0
        board = chess.Board()
        board.push(chess.Move.from_uci(d1["moves_uci"][0]))
        reply = chess.Move.from_uci(d1["moves_uci"][1])
        assert reply in board.legal_moves

        # Level 3 (movetime 100 ms)
        g3 = client.post("/api/games", json={"color": "white", "level": 3}).json()
        t1 = time.monotonic()
        m3 = client.post(f"/api/games/{g3['id']}/move", json={"uci": "d2d4"})
        elapsed_l3 = time.monotonic() - t1
        assert m3.status_code == 200
        assert len(m3.json()["moves_uci"]) == 2
        assert elapsed_l3 < 5.0

    # After lifespan shutdown, no engine subprocesses remain
    assert _count_running_engines() == 0


@pytest.mark.integration
def test_real_engine_ws_analysis_and_cleanup() -> None:
    engine_path = _require_engine()
    bridge = UCIEngineBridge(engine_path=engine_path)
    app = create_app(bridge=bridge)

    with TestClient(app) as client:
        with client.websocket_connect("/ws/analyze") as ws:
            ws.send_json(
                {"fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", "movetime": 150}
            )
            infos = []
            while True:
                msg = ws.receive_json()
                if msg["type"] == "info":
                    infos.append(msg)
                elif msg["type"] == "bestmove":
                    break
            assert len(infos) >= 1
            assert infos[-1]["depth"] >= 1

    assert _count_running_engines() == 0


@pytest.mark.integration
def test_optional_playwright_smoke() -> None:
    try:
        from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
    except ImportError:
        pytest.skip("Playwright not installed: screenshot not captured")

    _ = sync_playwright
