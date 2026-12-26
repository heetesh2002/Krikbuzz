"""Match engine: persists deliveries, fans them out, scores predictions, builds API state."""
from __future__ import annotations

import asyncio
import logging
import random

from fastapi import HTTPException
from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError

from . import ai
from .config import settings
from .db import Ball, InningsSummary, Match, Prediction, SessionLocal, User
from .hub import hub
from .scorecard import (BUCKETS, ball_dict, bucket_for, innings_stats, overs_str, run_rate, score_dict,
                        score_prediction)
from .simulator import MatchSim

log = logging.getLogger("engine")
_tasks: set[asyncio.Task] = set()


def spawn(coro) -> None:
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


def ball_label(b) -> str:
    if b.is_wicket:
        return "W"
    if b.extra_type == "wide":
        return "Wd" if b.extras == 1 else f"Wd{b.extras}"
    if b.extra_type == "noball":
        return "Nb" if b.batter_runs == 0 else f"Nb{b.batter_runs}"
    if b.extra_type == "bye":
        return f"B{b.extras}"
    if b.extra_type == "legbye":
        return f"Lb{b.extras}"
    return str(b.batter_runs)


def ball_kind(b) -> str:
    if b.is_wicket:
        return "wicket"
    if b.extra_type:
        return "extra"
    return {0: "dot", 4: "four", 6: "six"}.get(b.batter_runs, "run")


class Engine:
    def __init__(self) -> None:
        self.sims: dict[str, MatchSim] = {}
        self.locks: dict[str, asyncio.Lock] = {}
        self.cache: dict[str, tuple[int, dict]] = {}

    # ------------------------------------------------------------------ lookups
    async def last_ball(self, s, mid: str) -> Ball | None:
        return (await s.execute(select(Ball).where(Ball.match_id == mid).order_by(Ball.seq.desc()).limit(1))).scalar_one_or_none()

    async def position(self, s, match: Match) -> dict:
        """Where the match is NOW, and the first over that has not started."""
        last = await self.last_ball(s, match.id)
        if not last:
            return {"game": 1, "innings": 1, "next_over": 0, "last": None}
        if last.innings_end:
            if last.innings == 1:
                return {"game": last.game, "innings": 2, "next_over": 0, "last": last}
            return {"game": last.game + 1, "innings": 1, "next_over": 0, "last": last}
        return {"game": last.game, "innings": last.innings, "next_over": last.over + 1, "last": last}

    # ------------------------------------------------------------------ simulation
    async def _sim_for(self, match: Match) -> MatchSim:
        sim = self.sims.get(match.id)
        if sim is None:
            async with SessionLocal() as s:
                top = (await s.execute(select(func.max(Ball.game)).where(Ball.match_id == match.id))).scalar() or 0
            # after a restart any half-played game is abandoned and a fresh one begins
            sim = MatchSim(team_a=match.team_a, team_b=match.team_b, overs=match.overs, game=top + 1, rng=random.Random())
            self.sims[match.id] = sim
            if top:
                await self.score_stale(match.id, top)
        return sim

    async def step(self, match_id: str, n: int = 1) -> list[dict]:
        out: list[dict] = []
        lock = self.locks.setdefault(match_id, asyncio.Lock())
        async with lock:
            async with SessionLocal() as s:
                match = await s.get(Match, match_id)
            if match is None:
                raise HTTPException(404, "Match not found")
            sim = await self._sim_for(match)
            for _ in range(n):
                out.append(await self._one(match, sim))
        return out

    async def _one(self, match: Match, sim: MatchSim) -> dict:
        d = sim.next_delivery()
        runs, wk, legal = sim.runs, sim.wickets, sim.legal  # totals AFTER this delivery
        ended = sim.innings_over()
        first_total = runs  # only used for the summary of innings 1
        end_kind = sim.advance()
        async with SessionLocal() as s:
            seq = ((await s.execute(select(func.max(Ball.seq)).where(Ball.match_id == match.id))).scalar() or 0) + 1
            b = Ball(match_id=match.id, seq=seq, game=d.game, innings=d.innings, over=d.over, ball=d.ball,
                     batting_team=d.batting_team, batter=d.batter, non_striker=d.non_striker, bowler=d.bowler,
                     batter_runs=d.batter_runs, extras=d.extras, extra_type=d.extra_type, runs=d.runs,
                     is_legal=d.is_legal, is_wicket=d.is_wicket, wicket_kind=d.wicket_kind, dismissed=d.dismissed,
                     total_runs=runs, total_wickets=wk, total_legal=legal, innings_end=ended)
            s.add(b)
            if match.status != "live":
                await s.execute(update(Match).where(Match.id == match.id).values(status="live"))
            await s.commit()
        msg = ball_dict(b)
        self.cache.pop(match.id, None)
        await hub.publish(match.id, msg)  # store first, then broadcast
        spawn(self._commentary(match.id, msg))
        if (d.is_legal and d.ball == 6) or ended:
            spawn(self.score_over(match.id, d.game, d.innings, d.over))
        if ended:
            spawn(self._summary(match, d.game, d.innings, d.batting_team, first_total))
        if end_kind == "game":
            sim.new_game()
        return msg

    async def _commentary(self, mid: str, msg: dict) -> None:
        try:
            text = await ai.commentary_for(msg)
            async with SessionLocal() as s:
                await s.execute(update(Ball).where(Ball.match_id == mid, Ball.seq == msg["seq"]).values(commentary=text))
                await s.commit()
            self.cache.pop(mid, None)
            await hub.publish(mid, {"type": "commentary", "ball_seq": msg["seq"], "text": text})
        except Exception:
            log.exception("commentary failed")

    async def _summary(self, match: Match, game: int, innings: int, team: str, _total: int) -> None:
        try:
            async with SessionLocal() as s:
                rows = (await s.execute(select(Ball).where(Ball.match_id == match.id, Ball.game == game,
                                                           Ball.innings == innings).order_by(Ball.seq))).scalars().all()
                stats = innings_stats(rows)
                stats["batting_team"] = team
                head, hl = await ai.summarise_innings(stats)
                if innings == 2:
                    first = (await s.execute(select(func.max(Ball.total_runs)).where(
                        Ball.match_id == match.id, Ball.game == game, Ball.innings == 1))).scalar() or 0
                    other = match.team_a if team == match.team_b else match.team_b
                    if stats["runs"] > first:
                        head = f"{team} won by {10 - stats['wickets']} wickets. " + head
                    elif stats["runs"] == first:
                        head = "The match is tied. " + head
                    else:
                        head = f"{other} won by {first - stats['runs']} runs. " + head
                s.add(InningsSummary(match_id=match.id, game=game, innings=innings, headline=head, highlights=hl))
                await s.commit()
            await hub.publish(match.id, {"type": "summary", "game": game, "innings": innings,
                                         "batting_team": team, "headline": head, "highlights": hl})
        except IntegrityError:
            pass
        except Exception:
            log.exception("summary failed")

    # ------------------------------------------------------------------ predictions
    async def score_over(self, mid: str, game: int, innings: int, over: int) -> None:
        try:
            async with SessionLocal() as s:
                total = (await s.execute(select(func.coalesce(func.sum(Ball.runs), 0)).where(
                    Ball.match_id == mid, Ball.game == game, Ball.innings == innings, Ball.over == over))).scalar() or 0
                actual = bucket_for(int(total))
                preds = (await s.execute(select(Prediction).where(
                    Prediction.match_id == mid, Prediction.game == game, Prediction.innings == innings,
                    Prediction.over == over, Prediction.points.is_(None)))).scalars().all()
                for p in preds:
                    p.points = score_prediction(p.bucket, actual)
                    p.over_runs = int(total)
                await s.commit()
            await hub.publish(mid, {"type": "over_result", "game": game, "innings": innings, "over": over,
                                    "runs": int(total), "bucket": actual, "scored": len(preds)})
            await hub.publish(mid, {"type": "leaderboard", "leaderboard": await self.leaderboard(mid, 10)})
        except Exception:
            log.exception("score_over failed")

    async def score_stale(self, mid: str, below_game: int) -> None:
        """After a restart, settle predictions for overs that were actually bowled in earlier games."""
        async with SessionLocal() as s:
            keys = (await s.execute(select(Prediction.game, Prediction.innings, Prediction.over).where(
                Prediction.match_id == mid, Prediction.points.is_(None), Prediction.game <= below_game).distinct())).all()
        for g, i, o in keys:
            await self.score_over(mid, g, i, o)

    async def leaderboard(self, mid: str, limit: int = 50) -> list[dict]:
        async with SessionLocal() as s:
            rows = (await s.execute(
                select(User.id, User.name, func.coalesce(func.sum(Prediction.points), 0).label("pts"),
                       func.count(Prediction.id).label("n"),
                       func.coalesce(func.sum(case((Prediction.points == 10, 1), else_=0)), 0).label("hits"))
                .join(User, User.id == Prediction.user_id).where(Prediction.match_id == mid)
                .group_by(User.id, User.name).order_by(func.sum(Prediction.points).desc().nulls_last(), User.name).limit(limit)
            )).all()
        return [{"rank": i + 1, "user_id": r.id, "name": r.name, "points": int(r.pts), "predictions": int(r.n),
                 "correct": int(r.hits)} for i, r in enumerate(rows)]

    async def create_prediction(self, user: User, mid: str, innings: int, over: int, bucket: str) -> dict:
        async with SessionLocal() as s:
            match = await s.get(Match, mid)
            if not match:
                raise HTTPException(404, "Match not found")
            pos = await self.position(s, match)
            if innings != pos["innings"] or over < pos["next_over"]:
                raise HTTPException(409, "Predictions for this over are locked: it has already started")
            if over >= match.overs or over < 0:
                raise HTTPException(422, f"over must be between 0 and {match.overs - 1}")
            p = Prediction(user_id=user.id, match_id=mid, game=pos["game"], innings=innings, over=over, bucket=bucket)
            s.add(p)
            try:
                await s.commit()
            except IntegrityError:
                raise HTTPException(409, "You already predicted this over")
            return {"id": p.id, "match_id": mid, "game": p.game, "innings": innings, "over": over, "bucket": bucket,
                    "points": None, "locked_when": f"the first ball of over {over + 1} is bowled"}

    async def my_predictions(self, user: User, mid: str, limit: int = 12) -> list[dict]:
        async with SessionLocal() as s:
            rows = (await s.execute(select(Prediction).where(Prediction.match_id == mid, Prediction.user_id == user.id)
                                    .order_by(Prediction.id.desc()).limit(limit))).scalars().all()
        return [{"game": p.game, "innings": p.innings, "over": p.over, "bucket": p.bucket, "points": p.points,
                 "over_runs": p.over_runs} for p in rows]

    # ------------------------------------------------------------------ read models
    async def state(self, mid: str) -> dict:
        async with SessionLocal() as s:
            match = await s.get(Match, mid)
            if not match:
                raise HTTPException(404, "Match not found")
            last = await self.last_ball(s, mid)
            seq = last.seq if last else 0
            hit = self.cache.get(mid)
            if hit and hit[0] == seq:
                return hit[1]
            pos = await self.position(s, match)
            base = {"match": match_dict(match), "last_seq": seq, "open_over": None, "this_over": [],
                    "score": None, "innings_scores": [], "at_crease": [], "bowler": None, "target": None, "balls": []}
            if last:
                rows = (await s.execute(select(Ball).where(Ball.match_id == mid, Ball.game == last.game)
                                        .order_by(Ball.seq))).scalars().all()
                by_inn: dict[int, list[Ball]] = {}
                for r in rows:
                    by_inn.setdefault(r.innings, []).append(r)
                cur_rows = by_inn[last.innings]
                st = innings_stats(cur_rows)
                first = by_inn.get(1, [])
                target = (first[-1].total_runs + 1) if last.innings == 2 and first else None
                balls_left = match.overs * 6 - last.total_legal
                over_rows = [r for r in cur_rows if r.over == last.over]
                base.update({
                    "game": last.game, "innings": last.innings, "batting_team": last.batting_team,
                    "score": score_dict(last.total_runs, last.total_wickets, last.total_legal),
                    "target": target,
                    "need": (max(target - last.total_runs, 0) if target else None),
                    "balls_left": balls_left,
                    "required_rate": (round(max(target - last.total_runs, 0) * 6 / balls_left, 2) if target and balls_left > 0 else None),
                    "this_over": [{"seq": r.seq, "label": ball_label(r), "kind": ball_kind(r)} for r in over_rows],
                    "this_over_number": last.over + 1,
                    "innings_scores": [{"innings": i, "team": v[0].batting_team, "runs": v[-1].total_runs,
                                        "wickets": v[-1].total_wickets, "overs": overs_str(v[-1].total_legal)}
                                       for i, v in sorted(by_inn.items())],
                    "bowler": last.bowler,
                    "at_crease": [b for b in st["batters"] if b["out"] is None][-2:] if not last.innings_end else [],
                    "balls": [ball_dict(r) for r in rows[-220:]],  # current game, oldest first
                })
            if pos["next_over"] < match.overs:
                base["open_over"] = {"game": pos["game"], "innings": pos["innings"], "over": pos["next_over"],
                                     "label": f"Over {pos['next_over'] + 1}"}
            self.cache[mid] = (seq, base)
            return base

    async def facts(self, mid: str) -> dict:
        """Structured, database-derived facts that 'Ask the match' is allowed to use."""
        async with SessionLocal() as s:
            match = await s.get(Match, mid)
            if not match:
                raise HTTPException(404, "Match not found")
            last = await self.last_ball(s, mid)
            if not last:
                return {"match": match.title, "innings": [], "current": {}}
            rows = (await s.execute(select(Ball).where(Ball.match_id == mid, Ball.game == last.game)
                                    .order_by(Ball.seq))).scalars().all()
        by_inn: dict[int, list[Ball]] = {}
        for r in rows:
            by_inn.setdefault(r.innings, []).append(r)
        inns = []
        for i, v in sorted(by_inn.items()):
            st = innings_stats(v)
            bowling = match.team_b if v[0].batting_team == match.team_a else match.team_a
            inns.append({"innings": i, "batting_team": v[0].batting_team, "bowling_team": bowling, **st})
        cur_rows = by_inn[last.innings]
        cs = innings_stats(cur_rows)
        first = by_inn.get(1)
        target = first[-1].total_runs + 1 if last.innings == 2 and first else None
        left = match.overs * 6 - last.total_legal
        over_rows = [r for r in cur_rows if r.over == last.over]
        fw = cs["fall_of_wickets"][-1] if cs["fall_of_wickets"] else None
        outs = {b["name"]: b["out"] for b in cs["batters"]}
        current = {
            "innings": last.innings, "batting_team": last.batting_team,
            "bowling_team": match.team_b if last.batting_team == match.team_a else match.team_a,
            "runs": last.total_runs, "wickets": last.total_wickets, "overs": overs_str(last.total_legal),
            "run_rate": run_rate(last.total_runs, last.total_legal), "target": target, "balls_left": left,
            "required_rate": round(max((target or 0) - last.total_runs, 0) * 6 / left, 2) if target and left > 0 else None,
            "at_crease": [b["name"] for b in cs["batters"] if b["out"] is None][-2:], "bowler": last.bowler,
            "last_wicket": ({"batter": fw["batter"], "how": outs.get(fw["batter"]), "runs": fw["runs"], "over": fw["over"]}
                            if fw else None),
        }
        return {"match": match.title, "game": last.game, "innings": inns, "current": current,
                "last_over": {"over": last.over, "bowler": over_rows[0].bowler, "runs": sum(r.runs for r in over_rows),
                              "wickets": sum(1 for r in over_rows if r.is_wicket),
                              "balls": [ball_label(r) for r in over_rows]}}


def match_dict(m: Match) -> dict:
    return {"id": m.id, "title": m.title, "team_a": m.team_a, "team_b": m.team_b, "status": m.status, "overs": m.overs}


engine = Engine()


async def seed_matches() -> None:
    async with SessionLocal() as s:
        if not await s.get(Match, "demo"):
            s.add(Match(id="demo", title="Kalinga Kings vs Deccan Dynamos", team_a="Kalinga Kings",
                        team_b="Deccan Dynamos", overs=settings.demo_overs, status="live"))
        derby = await s.get(Match, "derby")
        if not derby:
            s.add(Match(id="derby", title="Evening derby: Malabar Mavericks vs Konkan Knights",
                        team_a="Malabar Mavericks", team_b="Konkan Knights",
                        overs=settings.demo_overs, status="upcoming"))
        elif derby.team_a == "Deccan Dynamos" and derby.team_b == "Kalinga Kings":
            derby.title = "Evening derby: Malabar Mavericks vs Konkan Knights"
            derby.team_a = "Malabar Mavericks"
            derby.team_b = "Konkan Knights"
        try:
            await s.commit()
        except IntegrityError:
            await s.rollback()


async def demo_loop() -> None:
    loop = asyncio.get_running_loop()
    await asyncio.sleep(0.3)
    while True:
        t0 = loop.time()
        try:
            await engine.step("demo")
        except Exception:
            log.exception("simulator step failed")
        await asyncio.sleep(max(0.0, settings.sim_interval - (loop.time() - t0)))
