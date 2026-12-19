"""Strict Pydantic models and 8-level configuration for the ChessEngine web API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LevelInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    name: str
    description: str
    skill: int
    movetime_ms: int
    seed_policy: Literal["random", "deterministic"]
    measured_elo_note: str | None = None


LEVEL_TABLE: list[LevelInfo] = [
    LevelInfo(
        id=1,
        name="Beginner",
        description="Depth 1 with wide root candidate sampling for forgiving play.",
        skill=0,
        movetime_ms=100,
        seed_policy="random",
        measured_elo_note=None,
    ),
    LevelInfo(
        id=2,
        name="Casual",
        description="Light depth-2 play with frequent positional and tactical slips.",
        skill=4,
        movetime_ms=100,
        seed_policy="random",
        measured_elo_note=None,
    ),
    LevelInfo(
        id=3,
        name="Improver",
        description="Shallow tactical search (~1421 SF UCI_Elo at 0.1 s/move indicator).",
        skill=7,
        movetime_ms=100,
        seed_policy="random",
        measured_elo_note="~1421 Stockfish UCI_Elo at 0.1 s/move (rough indicator, wide margin)",
    ),
    LevelInfo(
        id=4,
        name="Club",
        description="Balanced depth-4 play (~1486 SF UCI_Elo at 0.1 s/move indicator).",
        skill=10,
        movetime_ms=100,
        seed_policy="random",
        measured_elo_note="~1486 Stockfish UCI_Elo at 0.1 s/move (rough indicator, wide margin)",
    ),
    LevelInfo(
        id=5,
        name="Strong club",
        description="Solid search (~2000 SF UCI_Elo at 0.1 s/move indicator).",
        skill=13,
        movetime_ms=100,
        seed_policy="random",
        measured_elo_note="~2000 Stockfish UCI_Elo at 0.1 s/move (rough indicator, wide margin)",
    ),
    LevelInfo(
        id=6,
        name="Advanced",
        description="Sharp tactical play (~2060 SF UCI_Elo at 0.1 s/move indicator).",
        skill=16,
        movetime_ms=100,
        seed_policy="random",
        measured_elo_note="~2060 Stockfish UCI_Elo at 0.1 s/move (rough indicator, wide margin)",
    ),
    LevelInfo(
        id=7,
        name="Expert",
        description="Strong search with rare slips (~2518 SF UCI_Elo at 0.1 s/move indicator).",
        skill=19,
        movetime_ms=100,
        seed_policy="random",
        measured_elo_note="~2518 Stockfish UCI_Elo at 0.1 s/move (rough indicator, wide margin)",
    ),
    LevelInfo(
        id=8,
        name="Maximum",
        description="Full unhandicapped v4 engine strength (2000 ms/move).",
        skill=20,
        movetime_ms=2000,
        seed_policy="deterministic",
        measured_elo_note=None,
    ),
]

LEVEL_BY_ID: dict[int, LevelInfo] = {lvl.id: lvl for lvl in LEVEL_TABLE}
DEFAULT_LEVEL_ID = 4

ENGINE_DISPLAY_NAME = "ChessEngine v4"
MAX_GAME_MOVES = 1000


class CreateGameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    color: Literal["white", "black", "random"] = "white"
    level: int = Field(default=DEFAULT_LEVEL_ID, ge=1, le=8)
    fen: str | None = Field(default=None, max_length=256)
    skill_seed: int | None = Field(default=None, ge=0, le=2147483647)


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
    level_name: str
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
