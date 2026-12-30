"""Sign-in: hashed passwords, and sessions kept in the database."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import db

HOURS = 12
MOST_TRIES, WAIT = 5, 60  # after 5 wrong passwords, wait a minute
_wrong: dict[str, list[float]] = {}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()}"


NOBODY = hash_password(secrets.token_hex(16))


def right_password(password: str, saved: str) -> bool:
    salt, want = saved.split("$")
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(got.hex(), want)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def must_wait(username: str) -> bool:
    now = time.monotonic()
    _wrong[username] = [t for t in _wrong.get(username, []) if now - t < WAIT]
    return len(_wrong[username]) >= MOST_TRIES


def check(user: db.UserRow, password: str) -> bool:
    """Right password? A wrong one counts towards the limit."""
    if right_password(password, user.password):
        return True
    _wrong.setdefault(user.username, []).append(time.monotonic())
    return False


def sign_in(s: Session, username: str, password: str) -> str | None:
    """A new session token, or None. An unknown name takes as long as a wrong password."""
    user = s.scalar(select(db.UserRow).where(db.UserRow.username == username, db.UserRow.active))
    if not right_password(password, user.password if user else NOBODY) or not user:
        _wrong.setdefault(username, []).append(time.monotonic())
        return None
    _wrong.pop(username, None)
    return start(s, user)


def start(s: Session, user: db.UserRow) -> str:
    now = datetime.now(timezone.utc)
    s.execute(delete(db.SessionRow).where(db.SessionRow.ends < now))
    token = secrets.token_urlsafe(32)
    s.add(db.SessionRow(token=_hash(token), user_id=user.id, ends=now + timedelta(hours=HOURS)))
    return token


def who(s: Session, token: str | None) -> db.UserRow | None:
    if not token:
        return None
    row = s.get(db.SessionRow, _hash(token))
    if not row or row.ends.replace(tzinfo=row.ends.tzinfo or timezone.utc) < datetime.now(timezone.utc):
        return None
    user = s.get(db.UserRow, row.user_id)
    return user if user and user.active else None


def set_password(s: Session, user: db.UserRow, password: str, keep: str | None = None) -> None:
    """Changes a password and signs the person out everywhere else."""
    user.password = hash_password(password)
    gone = delete(db.SessionRow).where(db.SessionRow.user_id == user.id)
    s.execute(gone.where(db.SessionRow.token != _hash(keep)) if keep else gone)


def sign_out(s: Session, token: str | None) -> None:
    if token:
        s.execute(delete(db.SessionRow).where(db.SessionRow.token == _hash(token)))
