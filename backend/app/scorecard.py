"""Pure cricket maths: overs, run rate, prediction buckets/scoring and per-innings aggregates.

Nothing here touches the database or network, so it is cheap to unit test.
Rules encoded here:
  * overs and run rate count LEGAL balls only (wides and no-balls are not legal),
  * a batter faces every delivery except wides,
  * runs conceded by the bowler exclude byes and leg byes,
  * run outs are not credited to the bowler.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

BUCKETS = ("0-5", "6-10", "11+")


def bucket_for(runs: int) -> str:
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def score_prediction(predicted: str, actual: str) -> int:
    """10 for the right bucket, 3 for the neighbouring one, otherwise 0."""
    if predicted == actual:
        return 10
    if abs(BUCKETS.index(predicted) - BUCKETS.index(actual)) == 1:
        return 3
    return 0


def overs_str(legal_balls: int) -> str:
    return f"{legal_balls // 6}.{legal_balls % 6}"


def run_rate(runs: int, legal_balls: int) -> float:
    return round(runs * 6 / legal_balls, 2) if legal_balls else 0.0


def ball_dict(b: Any) -> dict:
    """JSON shape of a delivery, used by REST and WebSocket alike."""
    return {
        "type": "ball",
        "seq": b.seq,
        "match_id": b.match_id,
        "game": b.game,
        "innings": b.innings,
        "over": b.over,
        "ball": b.ball,
        "batting_team": b.batting_team,
        "batter": b.batter,
        "non_striker": b.non_striker,
        "bowler": b.bowler,
        "batter_runs": b.batter_runs,
        "extras": b.extras,
        "extra_type": b.extra_type,
        "runs": b.runs,
        "legal": b.is_legal,
        "wicket": b.is_wicket,
        "wicket_kind": b.wicket_kind,
        "dismissed": b.dismissed,
        "innings_end": b.innings_end,
        "commentary": b.commentary,
        "score": score_dict(b.total_runs, b.total_wickets, b.total_legal),
        "ts": b.created_at.isoformat() if b.created_at else None,
    }


def score_dict(runs: int, wickets: int, legal: int) -> dict:
    return {
        "runs": runs,
        "wickets": wickets,
        "legal_balls": legal,
        "overs": overs_str(legal),
        "run_rate": run_rate(runs, legal),
    }


def innings_stats(balls: Iterable[Any]) -> dict:
    """Batting card, bowling card, extras and fall of wickets for one innings."""
    bat: dict[str, dict] = {}
    bowl: dict[str, dict] = defaultdict(lambda: {"legal": 0, "runs": 0, "wickets": 0})
    extras = 0
    fow: list[dict] = []
    runs = wickets = legal = 0
    for b in balls:
        runs += b.runs
        legal += 1 if b.is_legal else 0
        extras += b.extras
        s = bat.setdefault(b.batter, {"name": b.batter, "runs": 0, "balls": 0, "fours": 0, "sixes": 0, "out": None})
        s["runs"] += b.batter_runs
        if b.extra_type != "wide":
            s["balls"] += 1
        if b.batter_runs == 4:
            s["fours"] += 1
        elif b.batter_runs == 6:
            s["sixes"] += 1
        bw = bowl[b.bowler]
        bw["legal"] += 1 if b.is_legal else 0
        bw["runs"] += b.batter_runs + (b.extras if b.extra_type in ("wide", "noball") else 0)
        if b.is_wicket:
            wickets += 1
            who = b.dismissed or b.batter
            bat.setdefault(who, {"name": who, "runs": 0, "balls": 0, "fours": 0, "sixes": 0, "out": None})["out"] = (
                f"{b.wicket_kind} b {b.bowler}" if b.wicket_kind != "run out" else "run out")
            if b.wicket_kind != "run out":
                bw["wickets"] += 1
            fow.append({"wicket": wickets, "runs": runs, "batter": who, "over": overs_str(legal)})
    batters = []
    for s in bat.values():
        s["strike_rate"] = round(s["runs"] * 100 / s["balls"], 1) if s["balls"] else 0.0
        batters.append(s)
    bowlers = [
        {"name": n, "overs": overs_str(v["legal"]), "runs": v["runs"], "wickets": v["wickets"],
         "economy": round(v["runs"] * 6 / v["legal"], 2) if v["legal"] else 0.0}
        for n, v in bowl.items()
    ]
    return {"runs": runs, "wickets": wickets, "legal_balls": legal, "overs": overs_str(legal),
            "run_rate": run_rate(runs, legal), "extras": extras, "batters": batters,
            "bowlers": bowlers, "fall_of_wickets": fow}


def over_runs(balls: Iterable[Any], over: int) -> int:
    return sum(b.runs for b in balls if b.over == over)
