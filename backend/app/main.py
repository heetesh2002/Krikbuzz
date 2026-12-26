"""Krikbuzz Live API + WebSocket hub (FastAPI)."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Literal

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from . import ai
from .auth import (EMAIL_RE, admin_user, current_user, decode_token, hash_password, make_token, seed_admin, user_dict,
                   verify_password)
from .config import settings
from .db import Ball, ChatMessage, InningsSummary, Match, SessionLocal, SiteSetting, User, init_db, utcnow
from .hub import hub
from .scorecard import ball_dict
from .service import demo_loop, engine, match_dict, seed_matches

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("krikbuzz")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await seed_admin()
    await seed_matches()
    if settings.redis_url:
        await hub.start_redis(settings.redis_url)
        log.info("WebSocket hub using Redis pub/sub")
    task = asyncio.create_task(demo_loop()) if settings.run_simulator else None
    yield
    if task:
        task.cancel()
    await hub.stop()


app = FastAPI(title="Krikbuzz Live", version="1.0.0", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException):
    return JSONResponse({"detail": exc.detail, "error": exc.detail}, status_code=exc.status_code, headers=exc.headers)


# ----------------------------------------------------------------------------- health + auth
@app.get("/api/health")
async def health():
    return {"status": "ok"}


async def get_site_settings() -> dict[str, bool]:
    async with SessionLocal() as s:
        rows = (await s.execute(select(SiteSetting))).scalars().all()
    raw = {r.key: r.value for r in rows}
    return {
        "chat_enabled": raw.get("chat_enabled", "true") != "false",
        "predictions_enabled": raw.get("predictions_enabled", "true") != "false",
    }


@app.get("/api/settings")
async def public_settings():
    return await get_site_settings()


class SignupIn(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(min_length=1, max_length=60)


class LoginIn(BaseModel):
    email: str
    password: str


@app.post("/api/auth/signup", status_code=201)
async def signup(body: SignupIn):
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(422, "Enter a valid email address")
    async with SessionLocal() as s:
        user = User(email=email, name=body.name.strip(), role="fan", password_hash=await hash_password(body.password))
        s.add(user)
        try:
            await s.commit()
        except IntegrityError:
            raise HTTPException(409, "An account with this email already exists")
    return {"token": make_token(user), "user": user_dict(user)}


@app.post("/api/auth/login")
async def login(body: LoginIn):
    async with SessionLocal() as s:
        user = (await s.execute(select(User).where(User.email == body.email.strip().lower()))).scalar_one_or_none()
    if not user or not await verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    if user.is_banned:
        raise HTTPException(403, "Your account has been banned")
    return {"token": make_token(user), "user": user_dict(user)}


@app.get("/api/auth/me")
async def me(user: User = Depends(current_user)):
    return {"user": user_dict(user)}


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@app.patch("/api/auth/me")
async def update_me(body: ProfileIn, user: User = Depends(current_user)):
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Enter a display name")
    async with SessionLocal() as s:
        db_user = await s.get(User, user.id)
        if not db_user:
            raise HTTPException(404, "User not found")
        db_user.name = name
        await s.commit()
        await s.refresh(db_user)
    return {"user": user_dict(db_user)}


# ----------------------------------------------------------------------------- matches + balls
@app.get("/api/matches")
async def matches():
    async with SessionLocal() as s:
        rows = (await s.execute(select(Match).order_by(Match.created_at))).scalars().all()
        out = []
        for m in rows:
            last = await engine.last_ball(s, m.id)
            d = match_dict(m)
            d["last_seq"] = last.seq if last else 0
            d["score"] = ({"batting_team": last.batting_team, "innings": last.innings,
                           **ball_dict(last)["score"]} if last else None)
            out.append(d)
    return {"matches": out}


async def _match_or_404(mid: str) -> Match:
    async with SessionLocal() as s:
        m = await s.get(Match, mid)
    if not m:
        raise HTTPException(404, "Match not found")
    return m


@app.get("/api/matches/{mid}/state")
async def state(mid: str):
    return await engine.state(mid)


@app.get("/api/matches/{mid}/balls")
async def balls(mid: str, since: int = Query(0, ge=0), limit: int | None = Query(None, ge=1, le=20000)):
    await _match_or_404(mid)
    q = select(Ball).where(Ball.match_id == mid, Ball.seq > since).order_by(Ball.seq)
    if limit:
        q = q.limit(limit)
    async with SessionLocal() as s:
        rows = (await s.execute(q)).scalars().all()
    return {"balls": [ball_dict(b) for b in rows]}


@app.get("/api/matches/{mid}/summaries")
async def summaries(mid: str):
    await _match_or_404(mid)
    async with SessionLocal() as s:
        rows = (await s.execute(select(InningsSummary).where(InningsSummary.match_id == mid)
                                .order_by(InningsSummary.id.desc()).limit(6))).scalars().all()
    return {"summaries": [{"game": r.game, "innings": r.innings, "headline": r.headline, "highlights": r.highlights}
                          for r in rows]}


class SimulateIn(BaseModel):
    balls: int = Field(1, ge=1, le=60)


@app.post("/api/matches/{mid}/simulate")
async def simulate(mid: str, body: SimulateIn | None = None, _: User = Depends(admin_user)):
    await _match_or_404(mid)
    out = await engine.step(mid, (body.balls if body else 1))
    return {"balls": out, "last_seq": out[-1]["seq"]}


class AdminSettingsIn(BaseModel):
    chat_enabled: bool | None = None
    predictions_enabled: bool | None = None


class BanUserIn(BaseModel):
    is_banned: bool


@app.patch("/api/admin/settings")
async def update_admin_settings(body: AdminSettingsIn, _: User = Depends(admin_user)):
    updates = {}
    if body.chat_enabled is not None:
        updates["chat_enabled"] = "true" if body.chat_enabled else "false"
    if body.predictions_enabled is not None:
        updates["predictions_enabled"] = "true" if body.predictions_enabled else "false"
    if updates:
        async with SessionLocal() as s:
            for k, v in updates.items():
                existing = await s.get(SiteSetting, k)
                if existing:
                    existing.value = v
                else:
                    s.add(SiteSetting(key=k, value=v))
            await s.commit()
    state = await get_site_settings()
    async with SessionLocal() as s:
        mids = (await s.execute(select(Match.id))).scalars().all()
    for mid in mids:
        await hub.publish(mid, {"type": "settings", **state})
    return state


@app.get("/api/admin/users")
async def list_users(_: User = Depends(admin_user)):
    async with SessionLocal() as s:
        rows = (await s.execute(select(User).order_by(User.created_at.desc(), User.id.desc()))).scalars().all()
    return {"users": [user_dict(u) for u in rows]}


@app.patch("/api/admin/users/{uid}")
async def set_user_ban(uid: int, body: BanUserIn, _: User = Depends(admin_user)):
    async with SessionLocal() as s:
        target = await s.get(User, uid)
        if not target:
            raise HTTPException(404, "User not found")
        if target.role == "admin":
            raise HTTPException(400, "Cannot ban an admin account")
        target.is_banned = body.is_banned
        await s.commit()
        await s.refresh(target)
    return {"user": user_dict(target)}


# ----------------------------------------------------------------------------- predictions
class PredictionIn(BaseModel):
    innings: int = Field(ge=1, le=2)
    over: int = Field(ge=0)
    bucket: Literal["0-5", "6-10", "11+"]


@app.post("/api/matches/{mid}/predictions", status_code=201)
async def predict(mid: str, body: PredictionIn, user: User = Depends(current_user)):
    if not (await get_site_settings())["predictions_enabled"]:
        raise HTTPException(403, "Predictions are currently disabled by an admin")
    return await engine.create_prediction(user, mid, body.innings, body.over, body.bucket)


@app.get("/api/matches/{mid}/predictions/me")
async def my_predictions(mid: str, user: User = Depends(current_user)):
    await _match_or_404(mid)
    return {"predictions": await engine.my_predictions(user, mid)}


@app.get("/api/matches/{mid}/leaderboard")
async def leaderboard(mid: str, limit: int = Query(50, ge=1, le=200)):
    await _match_or_404(mid)
    return {"leaderboard": await engine.leaderboard(mid, limit)}


# ----------------------------------------------------------------------------- chat
_chat_hits: dict[int, deque] = defaultdict(deque)


def _rate_limited(user_id: int) -> float | None:
    """Sliding window: at most CHAT_LIMIT messages per CHAT_WINDOW seconds. Returns seconds to wait."""
    now, hits = time.monotonic(), _chat_hits[user_id]
    while hits and now - hits[0] >= settings.chat_window:
        hits.popleft()
    if len(hits) >= settings.chat_limit:
        return settings.chat_window - (now - hits[0])
    hits.append(now)
    return None


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)


@app.post("/api/matches/{mid}/chat", status_code=201)
async def chat(mid: str, body: ChatIn, user: User = Depends(current_user)):
    await _match_or_404(mid)
    if not (await get_site_settings())["chat_enabled"]:
        raise HTTPException(403, "Fan chat is currently disabled by an admin")
    text = body.text.strip()
    if not text:
        raise HTTPException(422, "Message is empty")
    wait = _rate_limited(user.id)
    if wait is not None:
        raise HTTPException(429, "You're sending messages too fast. Wait a moment.",
                            headers={"Retry-After": str(int(wait) + 1)})
    if await ai.is_abusive(text):
        raise HTTPException(422, "Message blocked: keep the chat respectful.")
    async with SessionLocal() as s:
        m = ChatMessage(match_id=mid, user_id=user.id, name=user.name, text=text)
        s.add(m)
        await s.commit()
    msg = {"type": "chat", "id": m.id, "user_id": user.id, "name": user.name, "text": text,
           "created_at": m.created_at.isoformat() if m.created_at else utcnow().isoformat()}
    await hub.publish(mid, msg)
    return msg


@app.get("/api/matches/{mid}/chat")
async def chat_history(mid: str, limit: int = Query(50, ge=1, le=200)):
    await _match_or_404(mid)
    async with SessionLocal() as s:
        rows = (await s.execute(select(ChatMessage).where(ChatMessage.match_id == mid)
                                .order_by(ChatMessage.id.desc()).limit(limit))).scalars().all()
    return {"messages": [{"type": "chat", "id": r.id, "user_id": r.user_id, "name": r.name, "text": r.text,
                          "created_at": r.created_at.isoformat()} for r in reversed(rows)]}


# ----------------------------------------------------------------------------- ask the match
class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=300)


_ask_hits: dict[str, deque] = defaultdict(deque)


@app.post("/api/matches/{mid}/ask")
async def ask(mid: str, body: AskIn, request: Request):
    await _match_or_404(mid)
    who = request.client.host if request.client else "anon"
    now, hits = time.monotonic(), _ask_hits[who]
    while hits and now - hits[0] > 60:
        hits.popleft()
    if len(hits) >= 20:
        raise HTTPException(429, "Too many questions. Try again in a minute.")
    hits.append(now)
    return await ai.ask_match(body.question.strip(), await engine.facts(mid))


# ----------------------------------------------------------------------------- fan reactions
class ReactionIn(BaseModel):
    emoji: Literal["🔥", "👏", "🏏", "😱", "🎉"]


_react_hits: dict[str, deque] = defaultdict(deque)
_react_seq = 0


@app.post("/api/matches/{mid}/react", status_code=201)
async def react(mid: str, body: ReactionIn, request: Request):
    global _react_seq
    await _match_or_404(mid)
    who_ip = request.client.host if request.client else "anon"
    now, hits = time.monotonic(), _react_hits[who_ip]
    while hits and now - hits[0] > 10:
        hits.popleft()
    if len(hits) >= 15:
        raise HTTPException(429, "Easy on the taps! Wait a few seconds.")
    hits.append(now)

    name = "Fan"
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        try:
            uid = int(decode_token(auth[7:].strip())["sub"])
            async with SessionLocal() as s:
                u = await s.get(User, uid)
            if u:
                if u.is_banned:
                    raise HTTPException(403, "Your account has been banned")
                name = u.name
        except HTTPException:
            raise
        except Exception:
            pass

    _react_seq += 1
    msg = {"type": "reaction", "id": f"r-{_react_seq}", "emoji": body.emoji, "name": name,
           "created_at": utcnow().isoformat()}
    await hub.publish(mid, msg)
    return msg


# ----------------------------------------------------------------------------- websocket
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket, matchId: str = "demo", since: int | None = None):
    await ws.accept()
    async with SessionLocal() as s:
        if not await s.get(Match, matchId):
            await ws.close(code=4404, reason="match not found")
            return
    client = hub.join(matchId)  # 1) subscribe first, so nothing published from now on is missed
    try:
        if since is not None:  # 2) replay everything after `since`, in order
            cursor = since
            while True:
                async with SessionLocal() as s:
                    rows = (await s.execute(select(Ball).where(Ball.match_id == matchId, Ball.seq > cursor)
                                            .order_by(Ball.seq).limit(500))).scalars().all()
                if not rows:
                    break
                for b in rows:
                    await ws.send_text(json.dumps(ball_dict(b), separators=(",", ":")))
                    cursor = client.last_seq = b.seq
        await _pump(ws, client)  # 3) live messages; anything already replayed is skipped by seq
    except WebSocketDisconnect:
        pass
    except Exception:
        log.debug("ws closed", exc_info=True)
    finally:
        hub.leave(matchId, client)


async def _pump(ws: WebSocket, client) -> None:
    async def reader():
        while True:
            text = await ws.receive_text()
            if text == "ping":
                await ws.send_text('{"type":"pong"}')

    async def writer():
        while True:
            seq, data = await client.queue.get()
            if seq is not None:
                if seq <= client.last_seq:
                    continue
                client.last_seq = seq
            await asyncio.wait_for(ws.send_text(data), timeout=5)
            if client.dropped and client.queue.empty():
                await ws.close(code=1013, reason="slow consumer, reconnect with since")
                return

    tasks = [asyncio.create_task(reader()), asyncio.create_task(writer())]
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for t in pending:
        t.cancel()
    for t in done:
        t.result() if not t.cancelled() and t.exception() is None else None


# ----------------------------------------------------------------------------- frontend (built SPA)
_static = os.path.abspath(settings.static_dir)
if os.path.isdir(os.path.join(_static, "assets")):
    app.mount("/assets", StaticFiles(directory=os.path.join(_static, "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith(("api/", "ws")):
            raise HTTPException(404, "Not found")
        f = os.path.join(_static, path)
        if path and os.path.isfile(f) and os.path.commonpath([_static, os.path.abspath(f)]) == _static:
            return FileResponse(f)
        return FileResponse(os.path.join(_static, "index.html"))
