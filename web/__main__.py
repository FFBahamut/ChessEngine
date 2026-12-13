"""Entrypoint for `python -m web`."""

from __future__ import annotations

import argparse
import sys

import uvicorn

from .engine_bridge import resolve_engine_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start the ChessEngine local web server")
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on (127.0.0.1)")
    args = parser.parse_args(argv)

    engine_path = resolve_engine_path()
    if not engine_path.is_file():
        print(f"Engine binary not found at {engine_path}\nrun: make -C engine", file=sys.stderr)
        return 1

    uvicorn.run("web.app:app", host="127.0.0.1", port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
