"""Password hashing, JWT bearer tokens and role checks (enforced on the server)."""
import asyncio
import re
from datetime import timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .config import settings
from .db import SessionLocal, User, utcnow

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


async def hash_password(pw: str) -> str:
    return (await asyncio.to_thread(bcrypt.hashpw, pw.encode()[:72], bcrypt.gensalt(rounds=10))).decode()


async def verify_password(pw: str, hashed: str) -> bool:
    try:
        return await asyncio.to_thread(bcrypt.checkpw, pw.encode()[:72], hashed.encode())
    except ValueError:
        return False


def make_token(user: User) -> str:
    payload = {"sub": str(user.id), "role": user.role, "exp": utcnow() + timedelta(hours=settings.jwt_hours)}
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])


def user_dict(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "is_banned": bool(u.is_banned)}


async def current_user(request: Request) -> User:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise HTTPException(401, "Missing bearer token")
    try:
        data = decode_token(header[7:].strip())
        uid = int(data["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(401, "Invalid or expired token")
    async with SessionLocal() as s:
        user = await s.get(User, uid)
    if not user:
        raise HTTPException(401, "Unknown user")
    if user.is_banned:
        raise HTTPException(403, "Your account has been banned")
    return user  # role is read from the database, never trusted from the token


async def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Admin only")
    return user


async def seed_admin() -> None:
    email = settings.admin_email.strip().lower()
    async with SessionLocal() as s:
        exists = (await s.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if not exists:
            s.add(User(email=email, name="Match Admin", role="admin", is_banned=False,
                       password_hash=await hash_password(settings.admin_password)))
            try:
                await s.commit()
            except IntegrityError:
                await s.rollback()
        elif not await verify_password(settings.admin_password, exists.password_hash) or exists.role != "admin" or exists.is_banned:
            exists.role = "admin"
            exists.is_banned = False
            exists.password_hash = await hash_password(settings.admin_password)
            await s.commit()
