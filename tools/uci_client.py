"""Subprocess wrapper for communicating with a UCI chess engine."""

from __future__ import annotations

import os
import selectors
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class SearchInfo:
    depth: int = 0
    seldepth: int = 0
    score_cp: int | None = None
    score_mate: int | None = None
    nodes: int = 0
    nps: int = 0
    time_ms: int = 0
    pv: list[str] = field(default_factory=list)
    raw: str = ""


@dataclass
class GoResult:
    bestmove: str
    ponder: str | None = None
    info: SearchInfo | None = None
    info_lines: list[SearchInfo] = field(default_factory=list)


def parse_info_line(line: str) -> SearchInfo:
    tokens = line.split()
    info = SearchInfo(raw=line)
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
            val = int(tokens[i + 2])
            if kind == "cp":
                info.score_cp = val
            elif kind == "mate":
                info.score_mate = val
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


class UCIClient:
    """Context-managed UCI subprocess wrapper with timeouts."""

    def __init__(self, engine_path: str | Path, timeout: float = 10.0) -> None:
        self.engine_path = str(engine_path)
        self.timeout = timeout
        self.proc = subprocess.Popen(
            [self.engine_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
        self._read_buf = bytearray()
        self._closed = False

    def __enter__(self) -> UCIClient:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def send(self, command: str) -> None:
        if self._closed or self.proc.stdin is None:
            raise RuntimeError("UCIClient is closed")
        self.proc.stdin.write((command + "\n").encode("utf-8"))
        self.proc.stdin.flush()

    def readline(self, timeout: float | None = None) -> str:
        if self.proc.stdout is None:
            raise RuntimeError("Engine stdout unavailable")

        wait = self.timeout if timeout is None else timeout
        deadline = time.monotonic() + wait
        fd = self.proc.stdout.fileno()

        while True:
            nl_idx = self._read_buf.find(b"\n")
            if nl_idx != -1:
                raw_line = bytes(self._read_buf[:nl_idx])
                del self._read_buf[: nl_idx + 1]
                return raw_line.decode("utf-8", errors="replace").rstrip("\r")

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"Timed out after {wait}s waiting for engine output")

            sel = selectors.DefaultSelector()
            sel.register(fd, selectors.EVENT_READ)
            try:
                events = sel.select(timeout=remaining)
            finally:
                sel.close()

            if not events:
                raise TimeoutError(f"Timed out after {wait}s waiting for engine output")

            chunk = os.read(fd, 4096)
            if not chunk:
                if self._read_buf:
                    raw_line = bytes(self._read_buf)
                    self._read_buf.clear()
                    return raw_line.decode("utf-8", errors="replace").rstrip("\r")
                raise EOFError("Engine process closed stdout unexpectedly")
            self._read_buf.extend(chunk)

    def read_until(self, prefix: str, timeout: float | None = None) -> list[str]:
        wait = self.timeout if timeout is None else timeout
        deadline = time.monotonic() + wait
        lines: list[str] = []
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"Timed out waiting for '{prefix}' from engine")
            line = self.readline(timeout=remaining)
            lines.append(line)
            if line == prefix or line.startswith(prefix + " "):
                return lines

    def uci(self, timeout: float | None = None) -> list[str]:
        self.send("uci")
        return self.read_until("uciok", timeout=timeout)

    def isready(self, timeout: float | None = None) -> None:
        self.send("isready")
        self.read_until("readyok", timeout=timeout)

    def ucinewgame(self) -> None:
        self.send("ucinewgame")
        self.isready()

    def setoption(self, name: str, value: object) -> None:
        if isinstance(value, bool):
            val_str = "true" if value else "false"
        else:
            val_str = str(value)
        self.send(f"setoption name {name} value {val_str}")

    def position(self, fen: str | None = None, moves: list[str] | None = None) -> None:
        if fen is None or fen == "startpos":
            cmd = "position startpos"
        else:
            cmd = f"position fen {fen}"
        if moves:
            cmd += " moves " + " ".join(moves)
        self.send(cmd)

    def start_go(
        self,
        *,
        depth: int | None = None,
        nodes: int | None = None,
        movetime: int | None = None,
        wtime: int | None = None,
        btime: int | None = None,
        winc: int | None = None,
        binc: int | None = None,
        movestogo: int | None = None,
        infinite: bool = False,
    ) -> None:
        parts = ["go"]
        if depth is not None:
            parts.extend(["depth", str(depth)])
        if nodes is not None:
            parts.extend(["nodes", str(nodes)])
        if movetime is not None:
            parts.extend(["movetime", str(movetime)])
        if wtime is not None:
            parts.extend(["wtime", str(wtime)])
        if btime is not None:
            parts.extend(["btime", str(btime)])
        if winc is not None:
            parts.extend(["winc", str(winc)])
        if binc is not None:
            parts.extend(["binc", str(binc)])
        if movestogo is not None:
            parts.extend(["movestogo", str(movestogo)])
        if infinite:
            parts.append("infinite")
        self.send(" ".join(parts))

    def wait_bestmove(self, timeout: float | None = None) -> GoResult:
        lines = self.read_until("bestmove", timeout=timeout)
        info_lines: list[SearchInfo] = []
        bestmove = "0000"
        ponder: str | None = None

        for line in lines:
            if line.startswith("info "):
                info_lines.append(parse_info_line(line))
            elif line.startswith("bestmove"):
                parts = line.split()
                if len(parts) >= 2:
                    bestmove = parts[1]
                if len(parts) >= 4 and parts[2] == "ponder":
                    ponder = parts[3]

        last_info = info_lines[-1] if info_lines else None
        return GoResult(
            bestmove=bestmove,
            ponder=ponder,
            info=last_info,
            info_lines=info_lines,
        )

    def go(self, *, timeout: float | None = None, **kwargs: object) -> GoResult:
        self.start_go(**kwargs)  # type: ignore[arg-type]
        return self.wait_bestmove(timeout=timeout)

    def stop(self, timeout: float | None = None) -> GoResult:
        self.send("stop")
        return self.wait_bestmove(timeout=timeout)

    def quit(self) -> None:
        if self._closed:
            return
        try:
            self.send("quit")
            self.proc.wait(timeout=2.0)
        except Exception:
            self.proc.kill()
            self.proc.wait(timeout=2.0)
        finally:
            self._closed = True

    def close(self) -> None:
        if not self._closed:
            self.quit()
        for stream in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            if stream is not None and not stream.closed:
                stream.close()
