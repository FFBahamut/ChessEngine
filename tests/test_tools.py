from __future__ import annotations

import os
from pathlib import Path

import pytest

from tools.bench import run_bench
from tools.match import (
    clamp_option_value,
    elo_and_margin,
    parse_option_args,
    parse_uci_spin_ranges,
)
from tools.sprt import elo_to_score, evaluate_sprt, sprt_bounds, sprt_llr

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = ROOT_DIR / "engine" / "build" / "engine"


def get_engine_path() -> Path:
    return Path(os.environ.get("CHESS_ENGINE", str(DEFAULT_ENGINE)))


def test_sprt_math_accept_and_reject() -> None:
    assert elo_to_score(0.0) == pytest.approx(0.5)
    assert elo_to_score(400.0) == pytest.approx(10.0 / 11.0)

    lower, upper = sprt_bounds(alpha=0.05, beta=0.05)
    assert lower < 0.0 < upper
    assert lower == pytest.approx(-upper)

    # Clear positive score -> ACCEPT
    res_acc = evaluate_sprt(wins=140, draws=100, losses=60, elo0=0.0, elo1=10.0)
    assert res_acc.decision == "ACCEPT"
    assert res_acc.llr >= res_acc.upper_bound

    # Clear negative score -> REJECT
    res_rej = evaluate_sprt(wins=60, draws=100, losses=140, elo0=0.0, elo1=10.0)
    assert res_rej.decision == "REJECT"
    assert res_rej.llr <= res_rej.lower_bound

    # Small sample -> CONTINUE
    res_cont = evaluate_sprt(wins=5, draws=5, losses=5, elo0=0.0, elo1=10.0)
    assert res_cont.decision == "CONTINUE"
    assert sprt_llr(0, 0, 0, 0.0, 10.0) == 0.0

    with pytest.raises(ValueError):
        sprt_bounds(alpha=0.6, beta=0.05)


def test_elo_and_margin_math() -> None:
    elo_even, margin_even = elo_and_margin(25, 50, 25)
    assert elo_even == pytest.approx(0.0, abs=1e-6)
    assert margin_even > 0.0

    elo_pos, margin_pos = elo_and_margin(70, 20, 10)
    assert elo_pos > 150.0
    assert margin_pos > 0.0

    assert elo_and_margin(0, 0, 0) == (0.0, 0.0)


def test_bench_tool() -> None:
    total_nodes, nps, stdout = run_bench(get_engine_path())
    assert total_nodes > 0
    assert nps > 0
    assert "Total nodes:" in stdout


def test_match_tool_smoke(tmp_path: Path) -> None:
    from tools.match import run_match

    pgn_file = tmp_path / "match.pgn"
    engine = get_engine_path()
    summary = run_match(
        engine,
        engine,
        games=2,
        depth=2,
        max_plies=40,
        pgn_path=pgn_file,
    )
    assert summary.wins + summary.draws + summary.losses == 2
    assert pgn_file.exists()
    content = pgn_file.read_text(encoding="utf-8")
    assert "[Result " in content


def test_match_option_parsing_and_clamping() -> None:
    parsed = parse_option_args(["Threads=1", "Hash = 16", "UCI_LimitStrength=true"])
    assert parsed == {"Threads": "1", "Hash": "16", "UCI_LimitStrength": "true"}

    with pytest.raises(ValueError):
        parse_option_args(["MissingEquals"])
    with pytest.raises(ValueError):
        parse_option_args(["=NoName"])

    uci_fixture = [
        "id name Stockfish 17",
        "option name Threads type spin default 1 min 1 max 1024",
        "option name Hash type spin default 16 min 1 max 33554432",
        "option name UCI_LimitStrength type check default false",
        "option name UCI_Elo type spin default 1320 min 1320 max 3190",
        "uciok",
    ]
    ranges = parse_uci_spin_ranges(uci_fixture)
    assert ranges["uci_elo"] == (1320, 3190)
    assert ranges["threads"] == (1, 1024)

    assert clamp_option_value("UCI_Elo", "1000", ranges) == 1320
    assert clamp_option_value("UCI_Elo", "1500", ranges) == 1500
    assert clamp_option_value("UCI_Elo", "4000", ranges) == 3190
    assert clamp_option_value("UCI_LimitStrength", "true", ranges) == "true"


def test_match_applies_options_before_each_game(monkeypatch: pytest.MonkeyPatch) -> None:
    from tools import match as match_mod

    sent_options: list[tuple[str, str, object]] = []
    ready_calls: list[str] = []

    class FakeClient:
        def __init__(self, path: Path) -> None:
            self.tag = str(path)

        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def close(self) -> None:
            return None

        def uci(self) -> list[str]:
            return [
                "option name Threads type spin default 1 min 1 max 16",
                "option name UCI_Elo type spin default 1320 min 1320 max 3190",
                "uciok",
            ]

        def setoption(self, name: str, value: object) -> None:
            sent_options.append((self.tag, name, value))

        def isready(self) -> None:
            ready_calls.append(self.tag)

    monkeypatch.setattr(match_mod, "UCIClient", FakeClient)
    monkeypatch.setattr(
        match_mod,
        "play_single_game",
        lambda *args, **kwargs: (0.5, "draw", match_mod.PGNRecord()),
    )

    summary = match_mod.run_match(
        Path("my_engine"),
        Path("opp_engine"),
        games=2,
        options1={"Threads": "1", "Hash": "16"},
        options2={"Threads": "1", "UCI_Elo": "1200"},
    )
    assert (summary.wins, summary.draws, summary.losses) == (0, 2, 0)
    assert sent_options.count(("my_engine", "Threads", 1)) == 2
    assert sent_options.count(("my_engine", "Hash", "16")) == 2
    assert sent_options.count(("opp_engine", "Threads", 1)) == 2
    assert sent_options.count(("opp_engine", "Hash", 16)) == 2
    assert sent_options.count(("opp_engine", "UCI_Elo", 1320)) == 2
    assert len(ready_calls) == 4


def test_make_openings_determinism_count_and_uniqueness() -> None:
    from tools.make_openings import generate_openings

    # Deterministic dummy eval returning alternating in-range and out-of-range scores
    calls = 0

    def fake_eval(fen: str) -> int:
        nonlocal calls
        calls += 1
        return 50 if (calls % 3 != 0) else 200

    res1 = generate_openings(count=25, plies=8, max_abs_eval=120, seed=99, eval_fn=fake_eval)
    calls = 0
    res2 = generate_openings(count=25, plies=8, max_abs_eval=120, seed=99, eval_fn=fake_eval)

    assert len(res1) == 25
    assert res1 == res2
    assert len(set(" ".join(f.split()[:4]) for f in res1)) == 25


def test_match_sprt_early_stop_colour_pairs_and_jsonl(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import json

    from tools import match as match_mod

    openings_file = tmp_path / "openings.epd"
    fens = [
        "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
        "rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
    ]
    openings_file.write_text("\n".join(fens) + "\n", encoding="utf-8")

    class FakeClient:
        def __init__(self, path: Path) -> None:
            self.tag = str(path)

        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def close(self) -> None:
            return None

        def uci(self) -> list[str]:
            return ["uciok"]

        def setoption(self, name: str, value: object) -> None:
            return None

        def isready(self) -> None:
            return None

    played_pairs: list[tuple[str, str, str]] = []

    def fake_play(
        white_client: FakeClient,
        black_client: FakeClient,
        opening_fen: str,
        **kwargs: object,
    ) -> tuple[float, str, match_mod.PGNRecord]:
        played_pairs.append((white_client.tag, black_client.tag, opening_fen))
        w_score = 1.0 if white_client.tag == "eng1" else 0.0
        return w_score, "checkmate", match_mod.PGNRecord()

    monkeypatch.setattr(match_mod, "UCIClient", FakeClient)
    monkeypatch.setattr(match_mod, "play_single_game", fake_play)

    jsonl_accept = tmp_path / "tuning.jsonl"
    acc = match_mod.run_match(
        Path("eng1"),
        Path("eng2"),
        games=500,
        openings_path=openings_file,
        concurrency=1,
        sprt_params=(0.0, 10.0, 0.05, 0.05),
        log_jsonl_path=jsonl_accept,
    )
    assert acc.decision == "ACCEPT"
    assert acc.games < 500
    assert acc.games % 2 == 0
    # Verify colour-swapped pairs share the same opening FEN
    for i in range(0, len(played_pairs), 2):
        w1, b1, fen1 = played_pairs[i]
        w2, b2, fen2 = played_pairs[i + 1]
        assert w1 == "eng1" and b1 == "eng2"
        assert w2 == "eng2" and b2 == "eng1"
        assert fen1 == fen2

    # Verify INCONCLUSIVE when max_games reached without hitting bounds
    played_pairs.clear()
    monkeypatch.setattr(
        match_mod,
        "play_single_game",
        lambda w, b, fen, **kw: (0.5, "draw", match_mod.PGNRecord()),
    )
    inc = match_mod.run_match(
        Path("eng1"),
        Path("eng2"),
        games=6,
        openings_path=openings_file,
        concurrency=2,
        sprt_params=(0.0, 10.0, 0.05, 0.05),
        log_jsonl_path=jsonl_accept,
    )
    assert inc.decision == "INCONCLUSIVE"
    assert inc.games == 6

    lines = [json.loads(line) for line in jsonl_accept.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 2
    assert lines[0]["decision"] == "ACCEPT"
    assert lines[1]["decision"] == "INCONCLUSIVE"
    assert lines[1]["concurrency"] == 2
