from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.test_web_api import FakeEngine
from web.app import create_app


def test_ws_analyze_stream_until_finished() -> None:
    eng = FakeEngine()
    app = create_app(bridge=eng)
    with TestClient(app) as client:
        with client.websocket_connect("/ws/analyze") as ws:
            ws.send_json(
                {"fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", "movetime": 100}
            )
            msg1 = ws.receive_json()
            assert msg1["type"] == "info"
            assert msg1["depth"] == 4
            assert msg1["score_cp"] == 25
            assert len(msg1["pv_san"]) >= 1

            msg2 = ws.receive_json()
            assert msg2["type"] == "bestmove"
            assert msg2["bestmove"] == "a2a3"
    assert eng.active_searches == 0


def test_ws_analyze_stop_and_release_on_disconnect() -> None:
    eng = FakeEngine(slow_delay_s=2.0)
    app = create_app(bridge=eng)
    with TestClient(app) as client:
        with client.websocket_connect("/ws/analyze") as ws:
            ws.send_json(
                {
                    "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                    "movetime": 5000,
                }
            )
            info_msg = ws.receive_json()
            assert info_msg["type"] == "info"

            ws.send_json({"stop": True})
            stopped = ws.receive_json()
            assert stopped["type"] == "stopped"
    assert eng.active_searches == 0
    assert eng.cancelled_searches >= 1


def test_ws_analyze_invalid_fen_and_origin_reject() -> None:
    eng = FakeEngine()
    app = create_app(bridge=eng)
    with TestClient(app) as client:
        with client.websocket_connect("/ws/analyze") as ws:
            ws.send_json({"fen": "not-a-valid-fen"})
            err = ws.receive_json()
            assert err["type"] == "error"

        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(
                "/ws/analyze", headers={"Origin": "https://evil.example"}
            ):
                pass
