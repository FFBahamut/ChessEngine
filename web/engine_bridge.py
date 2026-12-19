"""Async UCI subprocess bridge with pooling, timeouts, and move validation."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import chess

from .models import EngineMetadataResponse, EngineReplyInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE_PATH = REPO_ROOT / "engine" / "build" / "engine"

MAX_WORKERS = 2
SEMAPHORE_WAIT_S = 5.0
CAP_MOVETIME_MS = 5000
CAP_DEPTH = 20
CAP_ANALYSIS_MS = 60000
STOP_KILL_GRACE_S = 1.0


class EngineUnavailableError(RuntimeError):
    """Raised when no engine worker is available or the engine fails."""


@dataclass
class EngineSearchOutput:
    bestmove: str
    info: EngineReplyInfo = field(default_factory=EngineReplyInfo)


class EngineProtocol(Protocol):
    async def health(self) -> tuple[bool, str | None]: ...
    async def metadata(self) -> EngineMetadataResponse: ...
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
    ) -> EngineSearchOutput: ...
    async def shutdown(self) -> None: ...


def resolve_engine_path() -> Path:
    env_val = os.environ.get("CHESS_ENGINE_PATH", "").strip()
    if env_val:
        return Path(env_val)
    return DEFAULT_ENGINE_PATH


def parse_uci_info(line: str, side_to_move: chess.Color) -> EngineReplyInfo:
    tokens = line.split()
    info = EngineReplyInfo()
    sign = 1 if side_to_move == chess.WHITE else -1
    i = 1
    while i < len(tokens):
        tok = tokens[i]
        if tok == "depth" and i + 1 < len(tokens):
            info.depth = int(tokens[i + 1])
            i += 2
        elif tok == "seldepth" and i + 1 < len(tokens):
            info.seldepth = int(tokens[i + 1])
            i += 2
        elif tok == "score" and i + 2 < len(tokens):
            kind = tokens[i + 1]
            val = int(tokens[i + 2]) * sign
            if kind == "cp":
                info.score_cp = val
                info.score_mate = None
            elif kind == "mate":
                info.score_mate = val
                info.score_cp = None
            i += 3
        elif tok == "nodes" and i + 1 < len(tokens):
            info.nodes = int(tokens[i + 1])
            i += 2
        elif tok == "nps" and i + 1 < len(tokens):
            info.nps = int(tokens[i + 1])
            i += 2
        elif tok == "time" and i + 1 < len(tokens):
            info.time_ms = int(tokens[i + 1])
            i += 2
        elif tok == "pv":
            info.pv = tokens[i + 1 :]
            break
        else:
            i += 1
    return info


class _UCIProcess:
    """Single managed UCI subprocess."""

    def __init__(self, engine_path: Path) -> None:
        self.engine_path = engine_path
        self.proc: asyncio.subprocess.Process | None = None
        self.id_name: str = "ChessEngine"
        self.id_author: str | None = None
        self.options: list[str] = []

    @property
    def alive(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    async def start(self) -> None:
        if self.alive:
            return
        if not self.engine_path.is_file():
            raise EngineUnavailableError(
                f"Engine binary not found at {self.engine_path}; run: make -C engine"
            )
        self.proc = await asyncio.create_subprocess_exec(
            str(self.engine_path),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await self._send("uci")
        lines = await self._read_until("uciok", timeout_s=5.0)
        self.options = []
        for line in lines:
            if line.startswith("id name "):
                self.id_name = line[len("id name ") :].strip()
            elif line.startswith("id author "):
                self.id_author = line[len("id author ") :].strip()
            elif line.startswith("option "):
                self.options.append(line)

        await self._send("setoption name Threads value 1")
        await self._send("setoption name Hash value 16")
        await self._send("isready")
        await self._read_until("readyok", timeout_s=5.0)

    async def _send(self, command: str) -> None:
        if not self.alive or self.proc is None or self.proc.stdin is None:
            raise EngineUnavailableError("Engine process is not running")
        self.proc.stdin.write((command + "\n").encode("utf-8"))
        await self.proc.stdin.drain()

    async def _readline(self, timeout_s: float) -> str:
        if not self.alive or self.proc is None or self.proc.stdout is None:
            raise EngineUnavailableError("Engine stdout unavailable")
        raw = await asyncio.wait_for(self.proc.stdout.readline(), timeout=timeout_s)
        if not raw:
            raise EngineUnavailableError("Engine process terminated unexpectedly")
        return raw.decode("utf-8", errors="replace").rstrip("\r\n")

    async def _read_until(self, prefix: str, timeout_s: float) -> list[str]:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_s
        lines: list[str] = []
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise TimeoutError(f"Timed out waiting for '{prefix}'")
            line = await self._readline(remaining)
            lines.append(line)
            if line == prefix or line.startswith(prefix + " "):
                return lines

    async def stop_and_wait_or_kill(self) -> None:
        if not self.alive or self.proc is None:
            return
        try:
            await self._send("stop")
            await self._read_until("bestmove", timeout_s=STOP_KILL_GRACE_S)
        except Exception:
            await self.kill()

    async def kill(self) -> None:
        proc = self.proc
        self.proc = None
        if proc is None:
            return
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()

    async def run_search(
        self,
        *,
        initial_fen: str,
        moves_uci: list[str],
        depth: int | None,
        movetime_ms: int | None,
        skill_level: int,
        skill_seed: int,
        on_info: Callable[[EngineReplyInfo], Awaitable[None]] | None,
        timeout_s: float,
    ) -> EngineSearchOutput:
        await self.start()

        board = chess.Board(initial_fen)
        for uci_m in moves_uci:
            board.push(chess.Move.from_uci(uci_m))
        side_to_move = board.turn

        clamped_skill = min(max(0, skill_level), 20)
        clamped_seed = min(max(0, skill_seed), 2147483647)
        await self._send("setoption name UCI_LimitStrength value false")
        await self._send(f"setoption name Skill Level value {clamped_skill}")
        await self._send(f"setoption name SkillSeed value {clamped_seed}")
        await self._send("isready")
        await self._read_until("readyok", timeout_s=5.0)

        pos_cmd = f"position fen {initial_fen}"
        if moves_uci:
            pos_cmd += " moves " + " ".join(moves_uci)
        await self._send(pos_cmd)

        if depth is not None:
            go_cmd = f"go depth {depth}"
        else:
            ms = movetime_ms if movetime_ms is not None else 100
            go_cmd = f"go movetime {ms}"
        await self._send(go_cmd)

        last_info = EngineReplyInfo()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_s

        try:
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    raise TimeoutError("Search timed out")
                line = await self._readline(remaining)
                if line.startswith("info "):
                    parsed = parse_uci_info(line, side_to_move)
                    last_info = parsed
                    if on_info is not None:
                        await on_info(parsed)
                elif line.startswith("bestmove"):
                    parts = line.split()
                    if len(parts) < 2:
                        raise EngineUnavailableError(f"Malformed bestmove line: {line!r}")
                    bestmove = parts[1]
                    try:
                        move_obj = chess.Move.from_uci(bestmove)
                    except ValueError as exc:
                        raise EngineUnavailableError(
                            f"Invalid bestmove UCI from engine: {bestmove!r}"
                        ) from exc
                    if move_obj not in board.legal_moves:
                        raise EngineUnavailableError(
                            f"Illegal bestmove from engine: {bestmove!r}"
                        )
                    return EngineSearchOutput(bestmove=bestmove, info=last_info)
        except asyncio.CancelledError:
            await self.stop_and_wait_or_kill()
            raise
        except TimeoutError as exc:
            await self.stop_and_wait_or_kill()
            raise EngineUnavailableError("Engine search timed out") from exc


class UCIEngineBridge:
    """Pooled async bridge managing at most 2 concurrent UCI engine workers."""

    def __init__(self, engine_path: Path | None = None) -> None:
        self.engine_path = engine_path or resolve_engine_path()
        self._semaphore = asyncio.Semaphore(MAX_WORKERS)
        self._pool: asyncio.Queue[_UCIProcess] = asyncio.Queue(maxsize=MAX_WORKERS)
        self._all_workers: set[_UCIProcess] = set()
        self._created = 0
        self._lock = asyncio.Lock()

    async def _acquire_worker(self) -> _UCIProcess:
        try:
            await asyncio.wait_for(self._semaphore.acquire(), timeout=SEMAPHORE_WAIT_S)
        except TimeoutError as exc:
            raise EngineUnavailableError("Engine pool busy; please retry") from exc

        try:
            if not self._pool.empty():
                worker = self._pool.get_nowait()
                if worker.alive:
                    return worker
                self._all_workers.discard(worker)
                self._created = max(0, self._created - 1)

            async with self._lock:
                if not self._pool.empty():
                    worker = self._pool.get_nowait()
                    if worker.alive:
                        return worker
                    self._all_workers.discard(worker)
                    self._created = max(0, self._created - 1)
                worker = _UCIProcess(self.engine_path)
                self._all_workers.add(worker)
                self._created += 1
                return worker
        except Exception:
            self._semaphore.release()
            raise

    def _release_worker(self, worker: _UCIProcess) -> None:
        if worker.alive and self._pool.qsize() < MAX_WORKERS:
            self._pool.put_nowait(worker)
        else:
            self._all_workers.discard(worker)
        self._semaphore.release()

    async def health(self) -> tuple[bool, str | None]:
        if not self.engine_path.is_file():
            return False, None
        try:
            meta = await self.metadata()
            return True, meta.id_name
        except Exception:
            return False, None

    async def metadata(self) -> EngineMetadataResponse:
        worker = await self._acquire_worker()
        try:
            await worker.start()
            return EngineMetadataResponse(
                id_name=worker.id_name,
                id_author=worker.id_author,
                options=list(worker.options),
            )
        except Exception as exc:
            await worker.kill()
            raise EngineUnavailableError(str(exc)) from exc
        finally:
            self._release_worker(worker)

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
        capped_depth = min(max(1, depth), CAP_DEPTH) if depth is not None else None
        is_analysis = on_info is not None
        max_ms = CAP_ANALYSIS_MS if is_analysis else CAP_MOVETIME_MS
        capped_ms = min(max(1, movetime_ms), max_ms) if movetime_ms is not None else None
        capped_timeout = min(max(1.0, timeout_s), 60.0 if is_analysis else 15.0)

        worker = await self._acquire_worker()
        try:
            try:
                return await worker.run_search(
                    initial_fen=initial_fen,
                    moves_uci=moves_uci,
                    depth=capped_depth,
                    movetime_ms=capped_ms,
                    skill_level=skill_level,
                    skill_seed=skill_seed,
                    on_info=on_info,
                    timeout_s=capped_timeout,
                )
            except asyncio.CancelledError:
                raise
            except Exception:
                # Restart once on engine crash, timeout, or invalid move.
                await worker.kill()
                try:
                    return await worker.run_search(
                        initial_fen=initial_fen,
                        moves_uci=moves_uci,
                        depth=capped_depth,
                        movetime_ms=capped_ms,
                        skill_level=skill_level,
                        skill_seed=skill_seed,
                        on_info=on_info,
                        timeout_s=capped_timeout,
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    await worker.kill()
                    raise EngineUnavailableError(
                        f"Engine failed after restart: {exc}"
                    ) from exc
        finally:
            self._release_worker(worker)

    async def shutdown(self) -> None:
        workers = list(self._all_workers)
        self._all_workers.clear()
        while not self._pool.empty():
            try:
                self._pool.get_nowait()
            except asyncio.QueueEmpty:
                break
        for w in workers:
            await w.kill()
        self._created = 0
