"""FastAPI application, hardening middleware, REST endpoints, and WebSocket analysis stream."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

import chess
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .engine_bridge import (
    CAP_ANALYSIS_MS,
    EngineProtocol,
    EngineUnavailableError,
    UCIEngineBridge,
)
from .games import GameNotFoundError, GameStore, IllegalMoveError
from .models import (
    LEVEL_BY_ID,
    LEVEL_TABLE,
    CreateGameRequest,
    EngineMetadataResponse,
    EngineReplyInfo,
    GameStateResponse,
    HealthResponse,
    LevelInfo,
    MoveRequest,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_BODY_BYTES = 64 * 1024
CSP_HEADER = (
    "default-src 'self'; "
    "style-src 'self'; "
    "script-src 'self'; "
    "connect-src 'self' ws://127.0.0.1:* ws://localhost:*"
)


def _origin_allowed(origin: str | None, host: str | None) -> bool:
    if not origin:
        return True
    if not host:
        return False
    parsed = urlparse(origin)
    return parsed.netloc.lower() == host.lower()


def _pv_uci_to_san(fen: str, pv_uci: list[str]) -> list[str]:
    board = chess.Board(fen)
    san_moves: list[str] = []
    for uci_str in pv_uci:
        try:
            move = chess.Move.from_uci(uci_str)
        except ValueError:
            break
        if move not in board.legal_moves:
            break
        san_moves.append(board.san(move))
        board.push(move)
    return san_moves


def _uci_to_san_single(fen: str, uci_str: str) -> str:
    board = chess.Board(fen)
    try:
        move = chess.Move.from_uci(uci_str)
        if move in board.legal_moves:
            return board.san(move)
    except ValueError:
        pass
    return uci_str


def create_app(
    *,
    bridge: EngineProtocol | None = None,
    store: GameStore | None = None,
) -> FastAPI:
    engine_bridge: EngineProtocol = bridge if bridge is not None else UCIEngineBridge()
    game_store: GameStore = store if store is not None else GameStore()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await engine_bridge.shutdown()

    app = FastAPI(title="ChessEngine Web", lifespan=lifespan)
    app.state.bridge = engine_bridge
    app.state.store = game_store

    @app.middleware("http")
    async def security_middleware(request: Request, call_next: object) -> Response:
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > MAX_BODY_BYTES:
                    return JSONResponse(
                        status_code=413, content={"detail": "Request body too large"}
                    )
            except ValueError:
                return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length"})

        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if not _origin_allowed(request.headers.get("origin"), request.headers.get("host")):
                return JSONResponse(status_code=403, content={"detail": "Origin mismatch"})

        body = await request.body()
        if len(body) > MAX_BODY_BYTES:
            return JSONResponse(status_code=413, content={"detail": "Request body too large"})

        response: Response = await call_next(request)  # type: ignore[operator]
        response.headers["Content-Security-Policy"] = CSP_HEADER
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health", response_model=HealthResponse)
    async def get_health() -> HealthResponse:
        reachable, engine_id = await engine_bridge.health()
        return HealthResponse(
            status="ok" if reachable else "degraded",
            engine_reachable=reachable,
            engine_id=engine_id,
        )

    @app.get("/api/levels", response_model=list[LevelInfo])
    async def get_levels() -> list[LevelInfo]:
        return LEVEL_TABLE

    @app.get("/api/engine", response_model=EngineMetadataResponse)
    async def get_engine() -> EngineMetadataResponse:
        try:
            return await engine_bridge.metadata()
        except EngineUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    async def _run_engine_reply(rec_id: str) -> EngineReplyInfo | None:
        rec = game_store.get(rec_id)
        over, _, _ = rec.check_termination()
        if over or rec.board.turn == rec.player_color:
            return None

        cfg = LEVEL_BY_ID[rec.level]

        try:
            out = await engine_bridge.search(
                initial_fen=rec.initial_fen,
                moves_uci=list(rec.moves_uci),
                movetime_ms=cfg.movetime_ms,
                skill_level=cfg.skill,
                skill_seed=rec.skill_seed,
                timeout_s=15.0,
            )
        except EngineUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        try:
            game_store.apply_engine_move(rec_id, out.bestmove, out.info)
        except IllegalMoveError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return out.info

    @app.post("/api/games", response_model=GameStateResponse)
    async def create_game(req: CreateGameRequest) -> GameStateResponse:
        try:
            rec = game_store.create_game(
                color=req.color, level=req.level, fen=req.fen, skill_seed=req.skill_seed
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        info: EngineReplyInfo | None = None
        over, _, _ = rec.check_termination()
        if not over and rec.board.turn != rec.player_color:
            info = await _run_engine_reply(rec.game_id)
        return rec.to_response(info)

    @app.get("/api/games/{game_id}", response_model=GameStateResponse)
    async def get_game(game_id: str) -> GameStateResponse:
        try:
            rec = game_store.get(game_id)
        except GameNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Game not found") from exc
        return rec.to_response()

    @app.post("/api/games/{game_id}/move", response_model=GameStateResponse)
    async def post_move(game_id: str, req: MoveRequest) -> GameStateResponse:
        try:
            rec = game_store.apply_player_move(game_id, req.uci)
        except GameNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Game not found") from exc
        except IllegalMoveError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        info = await _run_engine_reply(game_id)
        return rec.to_response(info)

    @app.post("/api/games/{game_id}/undo", response_model=GameStateResponse)
    async def post_undo(game_id: str) -> GameStateResponse:
        try:
            rec = game_store.undo(game_id)
        except GameNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Game not found") from exc
        except IllegalMoveError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return rec.to_response()

    @app.post("/api/games/{game_id}/resign", response_model=GameStateResponse)
    async def post_resign(game_id: str) -> GameStateResponse:
        try:
            rec = game_store.resign(game_id)
        except GameNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Game not found") from exc
        except IllegalMoveError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return rec.to_response()

    @app.get("/api/games/{game_id}/pgn")
    async def get_pgn(game_id: str) -> PlainTextResponse:
        try:
            rec = game_store.get(game_id)
        except GameNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Game not found") from exc
        return PlainTextResponse(rec.to_pgn(), media_type="application/x-chess-pgn")

    @app.websocket("/ws/analyze")
    async def ws_analyze(websocket: WebSocket) -> None:
        if not _origin_allowed(
            websocket.headers.get("origin"), websocket.headers.get("host")
        ):
            await websocket.close(code=1008)
            return

        await websocket.accept()
        search_task: asyncio.Task[None] | None = None

        async def cancel_search() -> None:
            nonlocal search_task
            if search_task is not None and not search_task.done():
                search_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await search_task
            search_task = None

        try:
            while True:
                raw_text = await websocket.receive_text()
                if len(raw_text.encode("utf-8")) > MAX_BODY_BYTES:
                    await websocket.send_json({"type": "error", "detail": "Message too large"})
                    await websocket.close(code=1009)
                    return

                try:
                    payload = json.loads(raw_text)
                except json.JSONDecodeError:
                    await websocket.send_json({"type": "error", "detail": "Invalid JSON"})
                    await websocket.close(code=1003)
                    return

                if not isinstance(payload, dict):
                    await websocket.send_json({"type": "error", "detail": "Expected JSON object"})
                    await websocket.close(code=1003)
                    return

                if payload.get("stop") is True:
                    await cancel_search()
                    await websocket.send_json({"type": "stopped"})
                    continue

                fen = payload.get("fen")
                if not isinstance(fen, str):
                    await websocket.send_json({"type": "error", "detail": "Missing FEN"})
                    await websocket.close(code=1003)
                    return

                try:
                    board = chess.Board(fen)
                except ValueError:
                    await websocket.send_json({"type": "error", "detail": "Invalid FEN"})
                    await websocket.close(code=1003)
                    return

                if not board.is_valid():
                    await websocket.send_json({"type": "error", "detail": "Invalid FEN"})
                    await websocket.close(code=1003)
                    return

                if board.is_game_over(claim_draw=True):
                    await websocket.send_json({"type": "error", "detail": "Position is game over"})
                    await websocket.close(code=1000)
                    return

                raw_mt = payload.get("movetime")
                movetime_ms = 5000
                if raw_mt is not None:
                    if not isinstance(raw_mt, int) or raw_mt < 1:
                        await websocket.send_json({"type": "error", "detail": "Invalid movetime"})
                        await websocket.close(code=1003)
                        return
                    movetime_ms = min(raw_mt, CAP_ANALYSIS_MS)

                await cancel_search()

                async def run_analysis(
                    target_fen: str = board.fen(), mt: int = movetime_ms
                ) -> None:
                    async def on_info(info: EngineReplyInfo) -> None:
                        await websocket.send_json(
                            {
                                "type": "info",
                                "depth": info.depth,
                                "seldepth": info.seldepth,
                                "score_cp": info.score_cp,
                                "score_mate": info.score_mate,
                                "nodes": info.nodes,
                                "nps": info.nps,
                                "time_ms": info.time_ms,
                                "pv_uci": info.pv,
                                "pv_san": _pv_uci_to_san(target_fen, info.pv),
                            }
                        )

                    try:
                        out = await engine_bridge.search(
                            initial_fen=target_fen,
                            moves_uci=[],
                            movetime_ms=mt,
                            skill_level=20,
                            skill_seed=0,
                            on_info=on_info,
                            timeout_s=min(60.0, mt / 1000.0 + 5.0),
                        )
                        await websocket.send_json(
                            {
                                "type": "bestmove",
                                "bestmove": out.bestmove,
                                "bestmove_san": _uci_to_san_single(target_fen, out.bestmove),
                            }
                        )
                    except EngineUnavailableError as exc:
                        await websocket.send_json({"type": "error", "detail": str(exc)})

                search_task = asyncio.create_task(run_analysis())
        except WebSocketDisconnect:
            pass
        finally:
            await cancel_search()

    return app


app = create_app()
