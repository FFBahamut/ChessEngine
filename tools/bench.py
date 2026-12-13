"""Run engine benchmark and report total nodes and NPS."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = ROOT_DIR / "engine" / "build" / "engine"


def run_bench(engine_path: Path) -> tuple[int, int, str]:
    proc = subprocess.run(
        [str(engine_path), "bench"],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    nodes_m = re.search(r"Total nodes:\s*(\d+)", proc.stdout)
    nps_m = re.search(r"NPS:\s*(\d+)", proc.stdout)
    if nodes_m is None or nps_m is None:
        raise RuntimeError(f"Unexpected bench output:\n{proc.stdout}")
    return int(nodes_m.group(1)), int(nps_m.group(1)), proc.stdout


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run ChessEngine bench")
    parser.add_argument(
        "--engine",
        type=Path,
        default=Path(os.environ.get("CHESS_ENGINE", str(DEFAULT_ENGINE))),
        help="Path to engine binary",
    )
    args = parser.parse_args(argv)

    total_nodes, nps, stdout = run_bench(args.engine)
    print(stdout, end="")
    print(f"Summary: {total_nodes} nodes @ {nps} nps")
    return 0


if __name__ == "__main__":
    sys.exit(main())
