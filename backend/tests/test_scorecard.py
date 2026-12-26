import random
from types import SimpleNamespace as NS

from app.scorecard import (bucket_for, innings_stats, overs_str, run_rate, score_prediction)
from app.simulator import MatchSim


def ball(**kw):
    base = dict(batter="A", bowler="X", batter_runs=0, extras=0, extra_type=None, runs=0, is_legal=True,
                is_wicket=False, wicket_kind=None, dismissed=None, over=0)
    base.update(kw)
    return NS(**base)


def test_buckets():
    assert [bucket_for(r) for r in (0, 5, 6, 10, 11, 24)] == ["0-5", "0-5", "6-10", "6-10", "11+", "11+"]


def test_prediction_scoring():
    assert score_prediction("6-10", "6-10") == 10
    assert score_prediction("0-5", "6-10") == 3
    assert score_prediction("11+", "6-10") == 3
    assert score_prediction("0-5", "11+") == 0  # not adjacent


def test_overs_count_legal_balls_only():
    balls = [ball(runs=1, extras=1, extra_type="wide", is_legal=False)] + [ball(batter_runs=1, runs=1) for _ in range(6)]
    st = innings_stats(balls)
    assert st["legal_balls"] == 6 and st["overs"] == "1.0"
    assert st["runs"] == 7 and st["run_rate"] == 7.0


def test_run_rate_and_overs_str():
    assert overs_str(0) == "0.0" and overs_str(23) == "3.5"
    assert run_rate(30, 12) == 15.0 and run_rate(5, 0) == 0.0


def test_batter_and_bowler_cards():
    balls = [ball(batter_runs=4, runs=4), ball(batter_runs=0, extras=1, extra_type="wide", runs=1, is_legal=False),
             ball(batter_runs=0, extras=2, extra_type="bye", runs=2),
             ball(is_wicket=True, wicket_kind="bowled", dismissed="A")]
    st = innings_stats(balls)
    a = st["batters"][0]
    assert (a["runs"], a["balls"], a["fours"]) == (4, 3, 1)  # the wide is not a ball faced
    assert st["wickets"] == 1 and st["bowlers"][0]["runs"] == 5  # 4 off the bat + 1 wide; the 2 byes are not charged
    assert st["bowlers"][0]["wickets"] == 1


def test_simulator_is_consistent():
    s = MatchSim(rng=random.Random(7), overs=5)
    runs = 0
    for _ in range(500):
        d = s.next_delivery()
        runs += d.runs
        assert s.runs == runs or s.innings_over()
        if s.advance() == "game":
            break
        if s.innings == 2 and s.legal == 0:
            runs = 0
    assert s.innings == 2
