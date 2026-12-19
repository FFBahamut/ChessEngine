"""In-memory game store with LRU/TTL eviction, game-over detection, and PGN export."""

from __future__ import annotations

import random
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import chess

from .models import (
    ENGINE_DISPLAY_NAME,
    LEVEL_BY_ID,
    MAX_GAME_MOVES,
    EngineReplyInfo,
    GameStateResponse,
)

MAX_GAMES = 20
IDLE_TTL_SECONDS = 3600.0
_SEED_RNG = random.SystemRandom()


class GameNotFoundError(KeyError):
    """Raised when a game id does not exist or has expired."""


class IllegalMoveError(ValueError):
    """Raised when a move is illegal, out-of-turn, or the game is already over."""


@dataclass
class GameRecord:
    game_id: str
    initial_fen: str
    player_color: chess.Color
    level: int
    level_name: str
    skill_seed: int
    board: chess.Board
    created_date: str
    last_accessed: float
    moves_uci: list[str] = field(default_factory=list)
    moves_san: list[str] = field(default_factory=list)
    resigned_by: chess.Color | None = None
    last_engine_info: EngineReplyInfo | None = None

    def check_termination(self) -> tuple[bool, str, str | None]:
        if self.resigned_by is not None:
            result = "0-1" if self.resigned_by == chess.WHITE else "1-0"
            return True, result, "resignation"
        if self.board.is_checkmate():
            result = "1-0" if self.board.turn == chess.BLACK else "0-1"
            return True, result, "checkmate"
        if self.board.is_stalemate():
            return True, "1/2-1/2", "stalemate"
        if self.board.is_insufficient_material():
            return True, "1/2-1/2", "insufficient_material"
        if self.board.is_repetition(3):
            return True, "1/2-1/2", "threefold_repetition"
        if self.board.is_fifty_moves():
            return True, "1/2-1/2", "fifty_move_rule"
        return False, "*", None

    def to_response(self, engine_info: EngineReplyInfo | None = None) -> GameStateResponse:
        over, result, termination = self.check_termination()
        return GameStateResponse(
            id=self.game_id,
            fen=self.board.fen(),
            player_color="white" if self.player_color == chess.WHITE else "black",
            level=self.level,
            level_name=self.level_name,
            turn="white" if self.board.turn == chess.WHITE else "black",
            moves_san=list(self.moves_san),
            moves_uci=list(self.moves_uci),
            in_check=self.board.is_check(),
            game_over=over,
            result=result,
            termination=termination,
            last_move=self.moves_uci[-1] if self.moves_uci else None,
            engine_info=engine_info if engine_info is not None else self.last_engine_info,
        )

    def to_pgn(self) -> str:
        _, result, _ = self.check_termination()
        engine_label = f"{ENGINE_DISPLAY_NAME} ({self.level_name})"
        white_name = "Human" if self.player_color == chess.WHITE else engine_label
        black_name = engine_label if self.player_color == chess.WHITE else "Human"

        headers = [
            '[Event "ChessEngine Web Game"]',
            '[Site "Local"]',
            f'[Date "{self.created_date}"]',
            f'[White "{white_name}"]',
            f'[Black "{black_name}"]',
            f'[Result "{result}"]',
        ]
        if self.initial_fen != chess.STARTING_FEN:
            headers.append(f'[FEN "{self.initial_fen}"]')
            headers.append('[SetUp "1"]')

        start_board = chess.Board(self.initial_fen)
        move_num = start_board.fullmove_number
        turn = start_board.turn
        movetext_parts: list[str] = []

        for idx, san in enumerate(self.moves_san):
            if turn == chess.WHITE:
                movetext_parts.append(f"{move_num}. {san}")
            else:
                if idx == 0:
                    movetext_parts.append(f"{move_num}... {san}")
                else:
                    movetext_parts.append(san)
                move_num += 1
            turn = not turn
        movetext_parts.append(result)

        return "\n".join(headers) + "\n\n" + " ".join(movetext_parts) + "\n"


class GameStore:
    """In-memory store keeping at most MAX_GAMES with IDLE_TTL_SECONDS expiration."""

    def __init__(
        self,
        *,
        max_games: int = MAX_GAMES,
        ttl_seconds: float = IDLE_TTL_SECONDS,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.max_games = max_games
        self.ttl_seconds = ttl_seconds
        self._clock = clock or time.monotonic
        self._games: OrderedDict[str, GameRecord] = OrderedDict()

    def _evict(self) -> None:
        now = self._clock()
        expired = [
            gid
            for gid, rec in self._games.items()
            if (now - rec.last_accessed) >= self.ttl_seconds
        ]
        for gid in expired:
            del self._games[gid]
        while len(self._games) >= self.max_games:
            self._games.popitem(last=False)

    def create_game(
        self,
        *,
        color: str,
        level: int,
        fen: str | None = None,
        skill_seed: int | None = None,
    ) -> GameRecord:
        if level not in LEVEL_BY_ID:
            raise ValueError(f"Invalid level: {level}")
        level_info = LEVEL_BY_ID[level]
        resolved_seed = (
            skill_seed
            if skill_seed is not None
            else (
                0
                if level_info.seed_policy == "deterministic"
                else _SEED_RNG.randint(1, 2147483647)
            )
        )
        if fen is not None:
            try:
                board = chess.Board(fen)
            except ValueError as exc:
                raise ValueError(f"Invalid FEN: {exc}") from exc
            if not board.is_valid():
                raise ValueError("Invalid chess position")
            initial_fen = board.fen()
        else:
            board = chess.Board()
            initial_fen = chess.STARTING_FEN

        if color == "random":
            player_color = random.choice([chess.WHITE, chess.BLACK])
        elif color == "white":
            player_color = chess.WHITE
        elif color == "black":
            player_color = chess.BLACK
        else:
            raise ValueError(f"Invalid color: {color}")

        self._evict()
        gid = str(uuid.uuid4())
        rec = GameRecord(
            game_id=gid,
            initial_fen=initial_fen,
            player_color=player_color,
            level=level,
            level_name=level_info.name,
            skill_seed=resolved_seed,
            board=board,
            created_date=datetime.now(UTC).strftime("%Y.%m.%d"),
            last_accessed=self._clock(),
        )
        self._games[gid] = rec
        return rec

    def get(self, game_id: str) -> GameRecord:
        now = self._clock()
        rec = self._games.get(game_id)
        if rec is None:
            raise GameNotFoundError(game_id)
        if (now - rec.last_accessed) >= self.ttl_seconds:
            del self._games[game_id]
            raise GameNotFoundError(game_id)
        rec.last_accessed = now
        self._games.move_to_end(game_id)
        return rec

    def apply_player_move(self, game_id: str, uci_move: str) -> GameRecord:
        rec = self.get(game_id)
        over, _, term = rec.check_termination()
        if over:
            raise IllegalMoveError(f"Game is already over ({term})")
        if rec.board.turn != rec.player_color:
            raise IllegalMoveError("It is not the player's turn")
        if len(rec.moves_uci) >= MAX_GAME_MOVES:
            raise IllegalMoveError(f"Move limit ({MAX_GAME_MOVES}) reached")
        try:
            move = chess.Move.from_uci(uci_move)
        except ValueError as exc:
            raise IllegalMoveError(f"Malformed move: {uci_move}") from exc
        if move not in rec.board.legal_moves:
            raise IllegalMoveError(f"Illegal move: {uci_move}")
        rec.moves_san.append(rec.board.san(move))
        rec.moves_uci.append(uci_move)
        rec.board.push(move)
        return rec

    def apply_engine_move(
        self, game_id: str, uci_move: str, info: EngineReplyInfo | None = None
    ) -> GameRecord:
        rec = self.get(game_id)
        move = chess.Move.from_uci(uci_move)
        if move not in rec.board.legal_moves:
            raise IllegalMoveError(f"Illegal engine move: {uci_move}")
        rec.moves_san.append(rec.board.san(move))
        rec.moves_uci.append(uci_move)
        rec.board.push(move)
        rec.last_engine_info = info
        return rec

    def undo(self, game_id: str) -> GameRecord:
        rec = self.get(game_id)
        if rec.resigned_by is not None:
            raise IllegalMoveError("Cannot undo after resignation")
        if not rec.moves_uci:
            raise IllegalMoveError("No moves to undo")
        if rec.board.turn == rec.player_color:
            if len(rec.moves_uci) < 2:
                raise IllegalMoveError("No player move pair to undo")
            pops = 2
        else:
            pops = 1
        for _ in range(pops):
            rec.board.pop()
            rec.moves_uci.pop()
            rec.moves_san.pop()
        rec.last_engine_info = None
        return rec

    def resign(self, game_id: str) -> GameRecord:
        rec = self.get(game_id)
        over, _, term = rec.check_termination()
        if over:
            raise IllegalMoveError(f"Game is already over ({term})")
        rec.resigned_by = rec.player_color
        return rec

    def __len__(self) -> int:
        return len(self._games)
