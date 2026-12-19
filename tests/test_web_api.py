from __future__ import annotations

import asyncio
import re
import shutil
import subprocess
from collections.abc import Awaitable, Callable
from pathlib import Path

import chess
import pytest
from fastapi.testclient import TestClient

from web.app import CSP_HEADER, create_app
from web.engine_bridge import EngineSearchOutput, EngineUnavailableError
from web.games import GameStore
from web.models import EngineMetadataResponse, EngineReplyInfo


class FakeEngine:
    """In-process test double returning first legal move and canned telemetry."""

    def __init__(self, *, fail_search: bool = False, slow_delay_s: float = 0.0) -> None:
        self.fail_search = fail_search
        self.slow_delay_s = slow_delay_s
        self.active_searches = 0
        self.cancelled_searches = 0
        self.shutdown_called = False
        self.search_calls: list[dict[str, object]] = []

    async def health(self) -> tuple[bool, str | None]:
        return (not self.fail_search, "FakeEngine" if not self.fail_search else None)

    async def metadata(self) -> EngineMetadataResponse:
        if self.fail_search:
            raise EngineUnavailableError("Fake failure")
        return EngineMetadataResponse(
            id_name="FakeEngine",
            id_author="Test",
            options=["option name Hash type spin default 16 min 1 max 1024"],
        )

    async def search(
        self,
        *,
        initial_fen: str,
        moves_uci: list[str],
        depth: int | None = None,
        movetime_ms: int | None = None,
        skill_level: int = 20,
        skill_seed: int = 0,
        on_info: Callable[[EngineReplyInfo], Awaitable[None]] | None = None,
        timeout_s: float = 15.0,
    ) -> EngineSearchOutput:
        if self.fail_search:
            raise EngineUnavailableError("Simulated engine failure")
        self.search_calls.append(
            {
                "depth": depth,
                "movetime_ms": movetime_ms,
                "skill_level": skill_level,
                "skill_seed": skill_seed,
                "is_analysis": on_info is not None,
            }
        )
        self.active_searches += 1
        try:
            board = chess.Board(initial_fen)
            for uci in moves_uci:
                board.push(chess.Move.from_uci(uci))
            legal = sorted(m.uci() for m in board.legal_moves)
            best = legal[0]
            sign = 1 if board.turn == chess.WHITE else -1
            info = EngineReplyInfo(
                depth=depth or 4,
                seldepth=(depth or 4) + 2,
                score_cp=25 * sign,
                nodes=1234,
                nps=500000,
                time_ms=10,
                pv=[best],
            )
            if on_info is not None:
                await on_info(info)
            if self.slow_delay_s > 0:
                await asyncio.sleep(self.slow_delay_s)
            return EngineSearchOutput(bestmove=best, info=info)
        except asyncio.CancelledError:
            self.cancelled_searches += 1
            raise
        finally:
            self.active_searches -= 1

    async def shutdown(self) -> None:
        self.shutdown_called = True


def _make_client(
    *,
    engine: FakeEngine | None = None,
    store: GameStore | None = None,
) -> tuple[TestClient, FakeEngine, GameStore]:
    eng = engine if engine is not None else FakeEngine()
    st = store if store is not None else GameStore()
    app = create_app(bridge=eng, store=st)
    return TestClient(app), eng, st


def test_health_and_engine_metadata() -> None:
    client, _, _ = _make_client()
    with client:
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["engine_reachable"] is True

        m = client.get("/api/engine")
        assert m.status_code == 200
        assert m.json()["id_name"] == "FakeEngine"


def test_create_move_undo_resign_and_pgn() -> None:
    client, _, _ = _make_client()
    with client:
        # White game: player moves first
        r = client.post("/api/games", json={"color": "white", "level": 2})
        assert r.status_code == 200
        g = r.json()
        gid = g["id"]
        assert g["player_color"] == "white"
        assert g["turn"] == "white"
        assert g["moves_san"] == []

        # Legal move -> engine replies
        mv = client.post(f"/api/games/{gid}/move", json={"uci": "e2e4"})
        assert mv.status_code == 200
        gm = mv.json()
        assert len(gm["moves_san"]) == 2
        assert gm["moves_uci"][0] == "e2e4"
        assert gm["turn"] == "white"
        assert gm["engine_info"]["depth"] == 4

        # Illegal move -> 400
        bad = client.post(f"/api/games/{gid}/move", json={"uci": "e2e5"})
        assert bad.status_code == 400

        # Undo removes full move pair
        u = client.post(f"/api/games/{gid}/undo")
        assert u.status_code == 200
        assert u.json()["moves_san"] == []
        assert u.json()["turn"] == "white"

        # Resign
        res = client.post(f"/api/games/{gid}/resign")
        assert res.status_code == 200
        assert res.json()["game_over"] is True
        assert res.json()["termination"] == "resignation"
        assert res.json()["result"] == "0-1"

        # Move after game over -> 400
        after = client.post(f"/api/games/{gid}/move", json={"uci": "e2e4"})
        assert after.status_code == 400

        # PGN
        pgn = client.get(f"/api/games/{gid}/pgn")
        assert pgn.status_code == 200
        text = pgn.text
        assert '[Event "ChessEngine Web Game"]' in text
        assert '[White "Human"]' in text
        assert '[Black "ChessEngine v4 (Casual)"]' in text
        assert '[Result "0-1"]' in text

        # Black game: engine moves first automatically
        rb = client.post("/api/games", json={"color": "black", "level": 1})
        assert rb.status_code == 200
        gb = rb.json()
        assert gb["player_color"] == "black"
        assert gb["level"] == 1
        assert gb["level_name"] == "Beginner"
        assert gb["turn"] == "black"
        assert len(gb["moves_uci"]) == 1
        assert gb["engine_info"]["depth"] == 4


def test_out_of_turn_rejected() -> None:
    store = GameStore()
    rec = store.create_game(color="black", level=1)
    client, _, _ = _make_client(store=store)
    with client:
        r = client.post(f"/api/games/{rec.game_id}/move", json={"uci": "e2e4"})
        assert r.status_code == 400


def test_game_over_types() -> None:
    client, _, _ = _make_client()
    with client:
        # 1. Checkmate after White plays e1e8
        r1 = client.post(
            "/api/games",
            json={"color": "white", "level": 1, "fen": "6k1/5ppp/8/8/8/8/8/4R1K1 w - - 0 1"},
        )
        gid1 = r1.json()["id"]
        m1 = client.post(f"/api/games/{gid1}/move", json={"uci": "e1e8"}).json()
        assert m1["game_over"] is True
        assert m1["termination"] == "checkmate"
        assert m1["result"] == "1-0"

        # 2. Stalemate after White plays f1f7
        r2 = client.post(
            "/api/games",
            json={"color": "white", "level": 1, "fen": "7k/8/6K1/8/8/8/8/5Q2 w - - 0 1"},
        )
        gid2 = r2.json()["id"]
        m2 = client.post(f"/api/games/{gid2}/move", json={"uci": "f1f7"}).json()
        assert m2["game_over"] is True
        assert m2["termination"] == "stalemate"
        assert m2["result"] == "1/2-1/2"

        # 3. Insufficient material after White captures last pawn: K+P vs K -> K vs K
        r3 = client.post(
            "/api/games",
            json={"color": "white", "level": 1, "fen": "8/6k1/8/4p3/3K4/8/8/8 w - - 0 1"},
        )
        gid3 = r3.json()["id"]
        m3 = client.post(f"/api/games/{gid3}/move", json={"uci": "d4e5"}).json()
        assert m3["game_over"] is True
        assert m3["termination"] == "insufficient_material"
        assert m3["result"] == "1/2-1/2"

        # 4. Fifty-move rule: halfmove clock 99 -> quiet move makes 100
        r4 = client.post(
            "/api/games",
            json={"color": "white", "level": 1, "fen": "4k3/8/8/8/8/8/R7/4K3 w - - 99 60"},
        )
        gid4 = r4.json()["id"]
        m4 = client.post(f"/api/games/{gid4}/move", json={"uci": "e1d1"}).json()
        assert m4["game_over"] is True
        assert m4["termination"] == "fifty_move_rule"

        # 5. Threefold repetition: Black's only legal moves are h8g8 <-> g8h8
        r5 = client.post(
            "/api/games",
            json={"color": "white", "level": 1, "fen": "7k/7p/4N2P/8/8/8/8/5R1K w - - 0 1"},
        )
        gid5 = r5.json()["id"]
        client.post(f"/api/games/{gid5}/move", json={"uci": "h1g1"})  # Black: h8g8
        client.post(f"/api/games/{gid5}/move", json={"uci": "g1h1"})  # Black: g8h8 (2nd)
        client.post(f"/api/games/{gid5}/move", json={"uci": "h1g1"})  # Black: h8g8
        m5 = client.post(f"/api/games/{gid5}/move", json={"uci": "g1h1"}).json()
        assert m5["game_over"] is True
        assert m5["termination"] == "threefold_repetition"


def test_validation_422_404_ttl_cap_and_503() -> None:
    now = 1000.0
    store = GameStore(max_games=20, ttl_seconds=3600.0, clock=lambda: now)
    client, eng, _ = _make_client(store=store)

    with client:
        # Invalid FEN -> 422
        bad_fen = client.post("/api/games", json={"color": "white", "level": 1, "fen": "invalid"})
        assert bad_fen.status_code == 422

        # Unknown id -> 404
        assert client.get("/api/games/00000000-0000-0000-0000-000000000000").status_code == 404

        # 20-game cap evicts oldest
        ids = []
        for _ in range(21):
            res = client.post("/api/games", json={"color": "white", "level": 1})
            assert res.status_code == 200
            ids.append(res.json()["id"])
        assert len(store) == 20
        assert client.get(f"/api/games/{ids[0]}").status_code == 404
        assert client.get(f"/api/games/{ids[-1]}").status_code == 200

        # TTL eviction after 1 hour
        now += 3601.0
        assert client.get(f"/api/games/{ids[-1]}").status_code == 404

        # 503 when engine fails
        eng.fail_search = True
        r503 = client.post("/api/games", json={"color": "black", "level": 1})
        assert r503.status_code == 503


def test_security_headers_origin_rejection_and_static() -> None:
    client, _, _ = _make_client()
    with client:
        idx = client.get("/")
        assert idx.status_code == 200
        assert "ChessEngine v4" in idx.text
        assert idx.headers["content-security-policy"] == CSP_HEADER
        assert idx.headers["x-content-type-options"] == "nosniff"
        assert idx.headers["referrer-policy"] == "no-referrer"

        # Mismatched Origin on POST -> 403
        evil = client.post(
            "/api/games",
            json={"color": "white", "level": 1},
            headers={"Origin": "https://evil.example"},
        )
        assert evil.status_code == 403

        # Matching Origin on POST -> 200
        good = client.post(
            "/api/games",
            json={"color": "white", "level": 1},
            headers={"Origin": "http://testserver"},
        )
        assert good.status_code == 200

        # Oversized body -> 413
        big = client.post(
            "/api/games",
            content="x" * (70 * 1024),
            headers={"Content-Type": "application/json"},
        )
        assert big.status_code == 413

    static_dir = Path(__file__).resolve().parent.parent / "web" / "static"
    for fpath in static_dir.iterdir():
        if fpath.is_file():
            content = fpath.read_text(encoding="utf-8")
            assert "http://" not in content, f"Forbidden http:// in {fpath.name}"
            assert "https://" not in content, f"Forbidden https:// in {fpath.name}"


def test_solid_chess_glyphs_and_vs15() -> None:
    static_dir = Path(__file__).resolve().parent.parent / "web" / "static"
    for fname in ("app.js", "index.html", "style.css"):
        text = (static_dir / fname).read_text(encoding="utf-8")
        # No hollow glyphs U+2654..U+2659 (literal or escaped)
        assert not re.search(r"[\u2654-\u2659]|\\u265[4-9]|&#x265[4-9]", text, re.IGNORECASE), (
            f"Hollow chess glyph found in {fname}"
        )
        # Every literal solid glyph U+265A..U+265F must be followed by U+FE0E
        for m in re.finditer(r"[\u265A-\u265F]", text):
            nxt = text[m.end() : m.end() + 1]
            assert nxt == "\uFE0E", f"Solid glyph without U+FE0E in {fname} at offset {m.start()}"
        # Every escaped solid glyph \u265A..\u265F must be followed by \uFE0E
        for m in re.finditer(r"\\u265[a-fA-F]", text):
            nxt = text[m.end() : m.end() + 6]
            assert nxt.lower() == "\\ufe0e", (
                f"Escaped solid glyph without \\uFE0E in {fname} at offset {m.start()}"
            )


def test_sounds_js_served_and_sound_controls() -> None:
    client, _, _ = _make_client()
    with client:
        idx = client.get("/")
        assert idx.status_code == 200
        assert 'aria-label="Sound on/off"' in idx.text
        assert 'id="sound-volume"' in idx.text

        res = client.get("/static/sounds.js")
        assert res.status_code == 200
        assert "javascript" in res.headers.get("content-type", "").lower()
        assert res.headers["content-security-policy"] == CSP_HEADER
        assert res.headers["x-content-type-options"] == "nosniff"
        assert res.headers["referrer-policy"] == "no-referrer"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not found on PATH")
def test_classify_san_with_node() -> None:
    sounds_path = Path(__file__).resolve().parent.parent / "web" / "static" / "sounds.js"
    script = (
        f"const {{ classifySan }} = require({str(sounds_path)!r});\n"
        "const cases = [\n"
        '  ["e4", "move"],\n'
        '  ["exd5", "capture"],\n'
        '  ["O-O", "castle"],\n'
        '  ["O-O-O", "castle"],\n'
        '  ["Qh5+", "check"],\n'
        '  ["Qh7#", "gameEnd"],\n'
        '  ["e8=Q", "promote"],\n'
        '  ["exd8=Q+", "check"],\n'
        "];\n"
        "for (const [san, expected] of cases) {\n"
        "  const got = classifySan(san);\n"
        "  if (got !== expected) {\n"
        '    throw new Error(`${san}: expected ${expected}, got ${got}`);\n'
        "  }\n"
        "}\n"
    )
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_levels_endpoint_validation_and_pgn_names() -> None:
    client, eng, _ = _make_client()
    with client:
        lvls_res = client.get("/api/levels")
        assert lvls_res.status_code == 200
        lvls = lvls_res.json()
        assert len(lvls) == 8
        assert [lvl["name"] for lvl in lvls] == [
            "Beginner",
            "Casual",
            "Improver",
            "Club",
            "Strong club",
            "Advanced",
            "Expert",
            "Maximum",
        ]
        assert [lvl["skill"] for lvl in lvls] == [0, 4, 7, 10, 13, 16, 19, 20]
        assert lvls[0]["measured_elo_note"] is None
        assert lvls[1]["measured_elo_note"] is None
        assert lvls[7]["measured_elo_note"] is None
        for measured_lvl in lvls[2:7]:
            assert measured_lvl["measured_elo_note"] is not None

        # Invalid levels rejected with 422
        for bad_level in (0, 9, "abc"):
            bad = client.post("/api/games", json={"color": "white", "level": bad_level})
            assert bad.status_code == 422

        # Old clients sending 1..5 work without crashing and carry level names
        for lvl_id, exp_name in ((1, "Beginner"), (5, "Strong club")):
            g = client.post("/api/games", json={"color": "white", "level": lvl_id})
            assert g.status_code == 200
            data = g.json()
            assert data["level_name"] == exp_name
            pgn = client.get(f"/api/games/{data['id']}/pgn")
            assert f'[Black "ChessEngine v4 ({exp_name})"]' in pgn.text


def test_no_setting_leak_and_analysis_at_full_strength() -> None:
    client, eng, _ = _make_client()
    with client:
        # Start Beginner (level 1 -> skill 0) and play e2e4
        g1 = client.post("/api/games", json={"color": "white", "level": 1}).json()
        assert client.post(f"/api/games/{g1['id']}/move", json={"uci": "e2e4"}).status_code == 200
        assert eng.search_calls[-1]["skill_level"] == 0
        assert int(eng.search_calls[-1]["skill_seed"]) >= 1

        # Analysis after Beginner game must run at Skill Level 20 and SkillSeed 0
        with client.websocket_connect("/ws/analyze") as ws:
            ws.send_json(
                {
                    "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                    "movetime": 100,
                }
            )
            while True:
                msg = ws.receive_json()
                if msg["type"] in {"bestmove", "error"}:
                    break
        assert eng.search_calls[-1]["is_analysis"] is True
        assert eng.search_calls[-1]["skill_level"] == 20
        assert eng.search_calls[-1]["skill_seed"] == 0

        # Subsequent Club (level 4 -> skill 10) game gets its own skill + random seed
        g4 = client.post("/api/games", json={"color": "white", "level": 4}).json()
        assert client.post(f"/api/games/{g4['id']}/move", json={"uci": "d2d4"}).status_code == 200
        assert eng.search_calls[-1]["skill_level"] == 10
        assert int(eng.search_calls[-1]["skill_seed"]) >= 1


def test_uci_process_sends_skill_setoption_before_every_search() -> None:
    from web.engine_bridge import _UCIProcess

    proc = _UCIProcess(Path("/nonexistent"))
    sent: list[str] = []

    async def fake_start() -> None:
        return None

    async def fake_send(cmd: str) -> None:
        sent.append(cmd)

    async def fake_read_until(prefix: str, timeout_s: float = 5.0) -> list[str]:
        return ["readyok"] if prefix == "readyok" else []

    read_seq = iter(["info depth 1 score cp 20 nodes 20 nps 20 time 0 pv e2e4", "bestmove e2e4"])

    async def fake_readline(timeout_s: float = 5.0) -> str:
        return next(read_seq)

    proc.start = fake_start  # type: ignore[method-assign]
    proc._send = fake_send  # type: ignore[method-assign]
    proc._read_until = fake_read_until  # type: ignore[method-assign]
    proc._readline = fake_readline  # type: ignore[method-assign]

    asyncio.run(
        proc.run_search(
            initial_fen=chess.STARTING_FEN,
            moves_uci=[],
            depth=None,
            movetime_ms=100,
            skill_level=0,
            skill_seed=99,
            on_info=None,
            timeout_s=5.0,
        )
    )
    assert "setoption name Skill Level value 0" in sent
    assert "setoption name SkillSeed value 99" in sent

    sent.clear()
    read_seq = iter(["info depth 6 score cp 7 nodes 7943 nps 7943 time 1 pv e2e4", "bestmove e2e4"])
    asyncio.run(
        proc.run_search(
            initial_fen=chess.STARTING_FEN,
            moves_uci=[],
            depth=None,
            movetime_ms=500,
            skill_level=20,
            skill_seed=0,
            on_info=None,
            timeout_s=5.0,
        )
    )
    assert "setoption name Skill Level value 20" in sent
    assert "setoption name SkillSeed value 0" in sent


def test_frontend_levels_no_innerhtml_and_info_toggle() -> None:
    static_dir = Path(__file__).resolve().parent.parent / "web" / "static"
    index_html = (static_dir / "index.html").read_text(encoding="utf-8")
    app_js = (static_dir / "app.js").read_text(encoding="utf-8")
    assert 'id="chk-show-engine-info"' in index_html
    assert 'id="ng-level-desc"' in index_html
    assert "innerHTML" not in app_js
    assert "/api/levels" in app_js
