"""Sequential Probability Ratio Test (SPRT) for comparing UCI chess engines."""

from __future__ import annotations

import argparse
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path

try:
    from .uci_client import UCIClient
except ImportError:
    from uci_client import UCIClient

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = ROOT_DIR / "engine" / "build" / "engine"


@dataclass
class SPRTResult:
    wins: int
    draws: int
    losses: int
    llr: float
    lower_bound: float
    upper_bound: float
    decision: str


def elo_to_score(elo: float) -> float:
    return 1.0 / (1.0 + 10.0 ** (-elo / 400.0))


def sprt_bounds(alpha: float = 0.05, beta: float = 0.05) -> tuple[float, float]:
    if not (0.0 < alpha < 0.5 and 0.0 < beta < 0.5):
        raise ValueError("alpha and beta must be in (0, 0.5)")
    lower = math.log(beta / (1.0 - alpha))
    upper = math.log((1.0 - beta) / alpha)
    return lower, upper


def sprt_llr(wins: int, draws: int, losses: int, elo0: float, elo1: float) -> float:
    total = wins + draws + losses
    if total == 0:
        return 0.0
    score = (wins + 0.5 * draws) / total
    variance = (
        wins * (1.0 - score) ** 2 + draws * (0.5 - score) ** 2 + losses * (0.0 - score) ** 2
    ) / total
    variance = max(variance, 0.25 / (total + 1))

    s0 = elo_to_score(elo0)
    s1 = elo_to_score(elo1)
    return total * ((s1 - s0) * (2.0 * score - s0 - s1)) / (2.0 * variance)


def evaluate_sprt(
    wins: int,
    draws: int,
    losses: int,
    *,
    elo0: float = 0.0,
    elo1: float = 10.0,
    alpha: float = 0.05,
    beta: float = 0.05,
) -> SPRTResult:
    lower, upper = sprt_bounds(alpha, beta)
    llr = sprt_llr(wins, draws, losses, elo0, elo1)
    if llr >= upper:
        decision = "ACCEPT"
    elif llr <= lower:
        decision = "REJECT"
    else:
        decision = "CONTINUE"
    return SPRTResult(
        wins=wins,
        draws=draws,
        losses=losses,
        llr=llr,
        lower_bound=lower,
        upper_bound=upper,
        decision=decision,
    )


def run_sprt_match(
    engine1_path: Path,
    engine2_path: Path,
    *,
    elo0: float = 0.0,
    elo1: float = 10.0,
    alpha: float = 0.05,
    beta: float = 0.05,
    max_games: int = 200,
    movetime_ms: int | None = 50,
    depth: int | None = None,
) -> SPRTResult:
    try:
        from .match import OPENING_FENS, play_single_game
    except ImportError:
        from match import OPENING_FENS, play_single_game

    wins = 0
    draws = 0
    losses = 0

    with UCIClient(engine1_path) as c1, UCIClient(engine2_path) as c2:
        c1.uci()
        c2.uci()
        c1.isready()
        c2.isready()

        for g in range(max_games):
            fen = OPENING_FENS[(g // 2) % len(OPENING_FENS)]
            e1_white = (g % 2 == 0)
            if e1_white:
                w_score, _, _ = play_single_game(
                    c1, c2, fen, movetime_ms=movetime_ms, depth=depth
                )
                e1_score = w_score
            else:
                w_score, _, _ = play_single_game(
                    c2, c1, fen, movetime_ms=movetime_ms, depth=depth
                )
                e1_score = 1.0 - w_score

            if e1_score == 1.0:
                wins += 1
            elif e1_score == 0.0:
                losses += 1
            else:
                draws += 1

            res = evaluate_sprt(
                wins, draws, losses, elo0=elo0, elo1=elo1, alpha=alpha, beta=beta
            )
            if res.decision != "CONTINUE":
                return res

    return evaluate_sprt(wins, draws, losses, elo0=elo0, elo1=elo1, alpha=alpha, beta=beta)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run an SPRT match between two UCI engines")
    parser.add_argument(
        "--engine1",
        type=Path,
        default=Path(os.environ.get("CHESS_ENGINE", str(DEFAULT_ENGINE))),
    )
    parser.add_argument("--engine2", type=Path, required=True)
    parser.add_argument("--elo0", type=float, default=0.0)
    parser.add_argument("--elo1", type=float, default=10.0)
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument("--beta", type=float, default=0.05)
    parser.add_argument("--max-games", type=int, default=200)
    parser.add_argument("--movetime", type=int, default=50)
    parser.add_argument("--depth", type=int, default=None)
    args = parser.parse_args(argv)

    res = run_sprt_match(
        args.engine1,
        args.engine2,
        elo0=args.elo0,
        elo1=args.elo1,
        alpha=args.alpha,
        beta=args.beta,
        max_games=args.max_games,
        movetime_ms=None if args.depth is not None else args.movetime,
        depth=args.depth,
    )
    print(
        f"SPRT {res.decision} | W/D/L: {res.wins}/{res.draws}/{res.losses} | "
        f"LLR: {res.llr:.3f} [{res.lower_bound:.3f}, {res.upper_bound:.3f}]"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
