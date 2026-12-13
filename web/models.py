"""Strict Pydantic models and level configuration for the ChessEngine web API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LEVEL_CONFIGS: dict[int, tuple[str, int]] = {
    1: ("depth", 2),
    2: ("depth", 4),
    3: ("movetime", 100),
    4: ("movetime", 500),
    5: ("movetime", 2000),
}

ENGINE_DISPLAY_NAME = "ChessEngine v4"
MAX_GAME_MOVES = 1000


class CreateGameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    color: Literal["white", "black", "random"] = "white"
    level: int = Field(default=3, ge=1, le=5)
    fen: str | None = Field(default=None, max_length=256)


class MoveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    uci: str = Field(min_length=4, max_length=5, pattern=r"^[a-h][1-8][a-h][1-8][nbrq]?$")


class EngineReplyInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    depth: int = 0
    seldepth: int = 0
    score_cp: int | None = None
    score_mate: int | None = None
    nodes: int = 0
    nps: int = 0
    time_ms: int = 0
    pv: list[str] = Field(default_factory=list)


class GameStateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    fen: str
    player_color: Literal["white", "black"]
    level: int
    turn: Literal["white", "black"]
    moves_san: list[str]
    moves_uci: list[str]
    in_check: bool
    game_over: bool
    result: str
    termination: str | None = None
    last_move: str | None = None
    engine_info: EngineReplyInfo | None = None


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    engine_reachable: bool
    engine_id: str | None = None


class EngineMetadataResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_name: str
    id_author: str | None = None
    options: list[str] = Field(default_factory=list)
