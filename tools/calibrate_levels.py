"""Calibrate ChessEngine Skill Level table for monotonicity and Stockfish UCI_Elo anchors."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

try:
    from .match import MatchSummary, run_match
    from .uci_client import UCIClient
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from tools.match import MatchSummary, run_match
    from tools.uci_client import UCIClient

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = REPO_ROOT / "engine" / "build" / "engine"
DEFAULT_OPENINGS = REPO_ROOT / "data" / "openings.epd"
DEFAULT_LOG_JSONL = REPO_ROOT / "logs" / "tuning.jsonl"
DEFAULT_STATE_JSON = REPO_ROOT / "logs" / "calibration_results.json"
DEFAULT_DOC = REPO_ROOT / "docs" / "difficulty.md"

DEFAULT_SKILLS = [0, 4, 7, 10, 13, 16, 19, 20]
SF_ELO_STEPS = [1320, 1500, 1700, 1900, 2100, 2300, 2500, 2700]


def get_cpu_brand() -> str:
    try:
        out = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True)
        return out.strip()
    except Exception:
        return platform.processor() or "unknown"


def inspect_stockfish_uci(sf_path: Path) -> tuple[str, int | None, int | None]:
    """Return Stockfish id name and advertised UCI_Elo min/max."""
    with UCIClient(sf_path, timeout=10.0) as sf:
        lines = sf.uci()
    id_name = "Stockfish"
    elo_min: int | None = None
    elo_max: int | None = None
    for line in lines:
        if line.startswith("id name "):
            id_name = line[len("id name ") :].strip()
        elif line.startswith("option name UCI_Elo type spin"):
            tokens = line.split()
            if "min" in tokens and "max" in tokens:
                elo_min = int(tokens[tokens.index("min") + 1])
                elo_max = int(tokens[tokens.index("max") + 1])
    return id_name, elo_min, elo_max


def interpolate_elo_50pct(step_scores: list[tuple[int, float]]) -> tuple[int | None, str]:
    """Estimate Stockfish UCI_Elo where score == 50% via linear interpolation."""
    if not step_scores:
        return None, "not measured"
    if step_scores[0][1] < 50.0:
        return None, f"below {step_scores[0][0]}, not measured"

    for (e1, s1), (e2, s2) in zip(step_scores, step_scores[1:], strict=False):
        if s1 >= 50.0 >= s2:
            if s1 == s2:
                est = e1
            else:
                est = round(e1 + (50.0 - s1) * (e2 - e1) / (s2 - s1))
            return est, str(est)

    last_elo, last_score = step_scores[-1]
    if last_score > 50.0:
        return None, f"above {last_elo}, not measured"
    return None, "not measured"


def run_monotonic_checks(
    engine_path: Path,
    skills: list[int],
    *,
    games: int,
    movetime_ms: int,
    concurrency: int,
    openings_path: Path,
    log_jsonl: Path,
    base_seed: int,
) -> list[dict[str, Any]]:
    """Run pairwise matches between adjacent candidate skills."""
    rows: list[dict[str, Any]] = []
    for idx in range(len(skills) - 1):
        weak = skills[idx]
        strong = skills[idx + 1]
        seed = base_seed + idx * 10
        print(
            f"[monotonic] Skill {strong} vs Skill {weak} ({games} games @ {movetime_ms} ms)...",
            flush=True,
        )
        summary: MatchSummary = run_match(
            engine_path,
            engine_path,
            games=games,
            movetime_ms=movetime_ms,
            options1={"Skill Level": strong, "Threads": 1, "Hash": 16},
            options2={"Skill Level": weak, "Threads": 1, "Hash": 16},
            openings_path=openings_path,
            concurrency=concurrency,
            seed=seed,
            log_jsonl_path=log_jsonl,
            verbose=False,
            vary_skill_seed=True,
        )
        passed = summary.score_pct >= 55.0
        row = {
            "level_strong": idx + 2,
            "level_weak": idx + 1,
            "skill_strong": strong,
            "skill_weak": weak,
            "seed": seed,
            "games": summary.games,
            "wins": summary.wins,
            "draws": summary.draws,
            "losses": summary.losses,
            "score_pct": round(summary.score_pct, 2),
            "elo": round(summary.elo, 1),
            "error_margin": round(summary.error_margin, 1),
            "wall_time_s": round(summary.wall_time_s, 1),
            "passed": passed,
        }
        rows.append(row)
        print(
            f"  -> {summary.wins}W/{summary.draws}D/{summary.losses}L "
            f"({summary.score_pct:.1f}%, {summary.elo:+.1f} +/- {summary.error_margin:.1f}) "
            f"[{'PASS' if passed else 'FAIL <55%'}]",
            flush=True,
        )
    return rows


def run_stockfish_anchors(
    engine_path: Path,
    sf_path: Path,
    skills: list[int],
    *,
    games_per_step: int,
    movetime_ms: int,
    concurrency: int,
    openings_path: Path,
    log_jsonl: Path,
    base_seed: int,
) -> dict[str, Any]:
    """Run Stockfish UCI_Elo ladder for each candidate skill level."""
    sf_id, sf_min, sf_max = inspect_stockfish_uci(sf_path)
    level_rows: list[dict[str, Any]] = []

    for lvl_idx, skill in enumerate(skills, start=1):
        step_results: list[dict[str, Any]] = []
        consec_below_25 = 0

        for step_idx, req_elo in enumerate(SF_ELO_STEPS):
            eff_elo = req_elo
            if sf_min is not None:
                eff_elo = max(sf_min, eff_elo)
            if sf_max is not None:
                eff_elo = min(sf_max, eff_elo)

            seed = base_seed + lvl_idx * 100 + step_idx
            print(
                f"[anchor] Level {lvl_idx} (Skill {skill}) vs SF UCI_Elo {eff_elo} "
                f"({games_per_step} games @ {movetime_ms} ms)...",
                flush=True,
            )
            summary: MatchSummary = run_match(
                engine_path,
                sf_path,
                games=games_per_step,
                movetime_ms=movetime_ms,
                options1={"Skill Level": skill, "Threads": 1, "Hash": 16},
                options2={
                    "UCI_LimitStrength": True,
                    "UCI_Elo": eff_elo,
                    "Threads": 1,
                    "Hash": 16,
                },
                openings_path=openings_path,
                concurrency=concurrency,
                seed=seed,
                log_jsonl_path=log_jsonl,
                verbose=False,
                vary_skill_seed=True,
            )
            step_row = {
                "uci_elo": eff_elo,
                "seed": seed,
                "games": summary.games,
                "wins": summary.wins,
                "draws": summary.draws,
                "losses": summary.losses,
                "score_pct": round(summary.score_pct, 2),
                "elo": round(summary.elo, 1),
                "error_margin": round(summary.error_margin, 1),
                "wall_time_s": round(summary.wall_time_s, 1),
            }
            step_results.append(step_row)
            print(
                f"  -> {summary.wins}W/{summary.draws}D/{summary.losses}L "
                f"({summary.score_pct:.1f}%)",
                flush=True,
            )

            if summary.score_pct < 25.0:
                consec_below_25 += 1
            else:
                consec_below_25 = 0

            if consec_below_25 >= 2:
                print(
                    f"  -> Stopping Level {lvl_idx} ladder (<25% for 2 consecutive steps).",
                    flush=True,
                )
                break

        pairs = [(r["uci_elo"], r["score_pct"]) for r in step_results]
        est_elo, note = interpolate_elo_50pct(pairs)
        level_rows.append(
            {
                "level": lvl_idx,
                "skill": skill,
                "estimated_uci_elo": est_elo,
                "estimated_note": note,
                "steps": step_results,
            }
        )

    return {
        "stockfish_id": sf_id,
        "stockfish_elo_min": sf_min,
        "stockfish_elo_max": sf_max,
        "levels": level_rows,
    }


LEVEL_NAMES = [
    "Beginner",
    "Casual",
    "Improver",
    "Club",
    "Strong club",
    "Advanced",
    "Expert",
    "Maximum",
]


def render_difficulty_markdown(data: dict[str, Any]) -> str:
    """Format calibration JSON data into docs/difficulty.md."""
    lines: list[str] = [
        "# Difficulty Model & Calibration Results",
        "",
        f"- **Date**: {data.get('timestamp', 'not measured')[:10]}",
        f"- **CPU**: {data.get('cpu', 'unknown')}",
        f"- **Engine**: `{data.get('engine', 'engine/build/engine')}` (`Threads=1`, `Hash=16`)",
        f"- **Time control**: fixed `{data.get('movetime_ms', 100)} ms` per move, "
        f"`concurrency={data.get('concurrency', 4)}`",
        "- **Openings**: `data/openings.epd` (colour-swapped pairs, distinct `SkillSeed` per game)",
        "",
        "## Skill Model (`Skill Level` 0–20, `SkillSeed`)",
        "",
        "At `Skill Level 20` (default) and `UCI_LimitStrength false`, no handicap runs and search",
        "behaviour is identical to baseline `v4`. Below `20`, parameters are linearly interpolated",
        "between five anchor rows (`0, 5, 10, 15, 20`) to cap depth, optional nodes, and per-move",
        "time while selecting among top `K` root candidates (via multi-PV root re-search) within",
        "a centipawn margin using softmax weights at `temperature_cp` driven by `SkillSeed`:",
        "",
        "| Anchor Skill | Max Depth | Node Cap | Time Cap (ms) | Candidates (K) "
        "| Margin (cp) | Temp (cp) |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        "| 0 | 1 | 0 (none) | 15 | 6 | 600 | 300 |",
        "| 5 | 2 | 0 (none) | 30 | 5 | 260 | 130 |",
        "| 10 | 4 | 8,000 | 55 | 4 | 120 | 60 |",
        "| 15 | 6 | 25,000 | 95 | 3 | 55 | 28 |",
        "| 20 (interp endpoint) | 8 | 70,000 | 160 | 2 | 22 | 11 |",
        "| 20 (active default) | unlimited (64) | unlimited (0) | unlimited (0) "
        "| 1 (bestmove) | 0 | 0 |",
        "",
        "Note on human-likeness: a depth-, node-, and softmax-handicapped engine still plays like",
        "a tactical search engine within its shallow horizon, punctuated by occasional",
        "odd mistakes when suboptimal root candidates are sampled. It does not mirror human",
        "intuition or human blunder distributions.",
        "",
        "## Monotonic Self-Play Verification (100 games per pair @ 100 ms/move)",
        "",
        "| Pair | Skills | Seed | Games | W / D / L | Score | Elo +/- Margin | Status |",
        "| :--- | :--- | ---: | ---: | :--- | ---: | ---: | :--- |",
    ]

    for row in data.get("monotonic", []):
        status = "PASS (>=55%)" if row["passed"] else "FAIL (<55%)"
        lines.append(
            f"| Level {row['level_strong']} vs {row['level_weak']} "
            f"| {row['skill_strong']} vs {row['skill_weak']} "
            f"| {row['seed']} "
            f"| {row['games']} "
            f"| {row['wins']} / {row['draws']} / {row['losses']} "
            f"| {row['score_pct']:.1f}% "
            f"| {row['elo']:+.1f} +/- {row['error_margin']:.1f} "
            f"| {status} |"
        )

    anchors = data.get("anchors", {})
    sf_id = anchors.get("stockfish_id", "Stockfish")
    sf_min = anchors.get("stockfish_elo_min", "?")
    sf_max = anchors.get("stockfish_elo_max", "?")

    lines.extend(
        [
            "",
            f"## Stockfish Anchor Ladder ({sf_id}, `UCI_LimitStrength=true`, "
            f"range `{sf_min}..{sf_max}`)",
            "",
            "Played 20 games per `UCI_Elo` step at fixed `100 ms/move`, stopping once a level",
            "scored below `25%` for two consecutive steps. **With only 20 games per step, error",
            "margins are wide** (typically +/-100 to +/-600+ Elo).",
            "",
            "> **Important:** Any `UCI_Elo` estimate below is only a **rough indicator measured at",
            f"> 100 ms per move against {sf_id}**, **NOT** a FIDE, USCF, Lichess, or real rating.",
            "> `UCI_LimitStrength` is calibrated at much longer time controls.",
            "",
            "| Level | Name | Skill | Interpolated 50% `UCI_Elo` | "
            "Step Results (`UCI_Elo`: W/D/L, Score%, Elo +/- Margin) |",
            "| ---: | :--- | ---: | :--- | :--- |",
        ]
    )

    for lv in anchors.get("levels", []):
        idx = lv["level"] - 1
        name = LEVEL_NAMES[idx] if 0 <= idx < len(LEVEL_NAMES) else f"Level {lv['level']}"
        steps_txt = "; ".join(
            f"**{s['uci_elo']}**: {s['wins']}/{s['draws']}/{s['losses']} "
            f"({s['score_pct']:.1f}%, {s['elo']:+.1f} +/- {s['error_margin']:.1f})"
            for s in lv.get("steps", [])
        )
        lines.append(
            f"| {lv['level']} | {name} | {lv['skill']} | {lv['estimated_note']} | {steps_txt} |"
        )

    lines.extend(
        [
            "",
            "## Precedence (`UCI_LimitStrength` vs `Skill Level`)",
            "",
            "- When `UCI_LimitStrength` is `true`, `UCI_Elo` (range `1421..2518`, interpolated",
            "  across `(1421, 7), (1486, 10), (2000, 13), (2060, 16), (2518, 19)`) sets",
            "  the effective skill level.",
            "- When `UCI_LimitStrength` is `false` (default), `Skill Level` (`0..20`,",
            "  default `20`) controls play.",
            "",
            "## Reproduction Commands",
            "",
            "```bash",
            ".venv/bin/python tools/calibrate_levels.py --mode monotonic "
            "--skills 0,4,7,10,13,16,19,20 --monotonic-games 100 --movetime 100 "
            "--concurrency 4 --seed 5100",
            ".venv/bin/python tools/calibrate_levels.py --mode anchors "
            "--skills 0,4,7,10,13,16,19,20 --anchor-games 20 --movetime 100 "
            "--concurrency 4 --seed 6100",
            ".venv/bin/python tools/calibrate_levels.py --mode doc",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibrate ChessEngine Skill Level ladder.")
    parser.add_argument("--engine", type=Path, default=DEFAULT_ENGINE)
    parser.add_argument(
        "--stockfish",
        type=Path,
        default=Path(shutil.which("stockfish") or "/opt/homebrew/bin/stockfish"),
    )
    parser.add_argument("--openings", type=Path, default=DEFAULT_OPENINGS)
    parser.add_argument("--log-jsonl", type=Path, default=DEFAULT_LOG_JSONL)
    parser.add_argument("--output-json", type=Path, default=DEFAULT_STATE_JSON)
    parser.add_argument("--skills", default="0,4,7,10,13,16,19,20")
    parser.add_argument(
        "--mode",
        choices=("all", "monotonic", "anchors", "doc"),
        default="all",
    )
    parser.add_argument("--doc-output", type=Path, default=DEFAULT_DOC)
    parser.add_argument("--monotonic-games", type=int, default=100)
    parser.add_argument("--anchor-games", type=int, default=20)
    parser.add_argument("--movetime", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--seed", type=int, default=5100)
    args = parser.parse_args(argv)

    skills = [int(x.strip()) for x in args.skills.split(",") if x.strip()]
    data: dict[str, Any] = {}
    if args.output_json.exists():
        data = json.loads(args.output_json.read_text(encoding="utf-8"))

    if args.mode != "doc":
        data.update(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "cpu": get_cpu_brand(),
                "engine": str(os.path.relpath(args.engine, REPO_ROOT)),
                "skills": skills,
                "movetime_ms": args.movetime,
                "concurrency": args.concurrency,
                "base_seed": args.seed,
            }
        )

    if args.mode in ("all", "monotonic"):
        data["monotonic"] = run_monotonic_checks(
            args.engine,
            skills,
            games=args.monotonic_games,
            movetime_ms=args.movetime,
            concurrency=args.concurrency,
            openings_path=args.openings,
            log_jsonl=args.log_jsonl,
            base_seed=args.seed,
        )

    if args.mode in ("all", "anchors"):
        if not args.stockfish.exists():
            raise FileNotFoundError(f"Stockfish binary not found at {args.stockfish}")
        data["anchors"] = run_stockfish_anchors(
            args.engine,
            args.stockfish,
            skills,
            games_per_step=args.anchor_games,
            movetime_ms=args.movetime,
            concurrency=args.concurrency,
            openings_path=args.openings,
            log_jsonl=args.log_jsonl,
            base_seed=args.seed + 1000,
        )

    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Saved calibration JSON to {args.output_json}")
    doc_md = render_difficulty_markdown(data)
    args.doc_output.parent.mkdir(parents=True, exist_ok=True)
    args.doc_output.write_text(doc_md, encoding="utf-8")
    print(f"Wrote {args.doc_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
