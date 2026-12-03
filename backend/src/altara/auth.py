"""Autenticación de revisores: contraseña con scrypt y sesión en cookie firmada (HMAC).

Sin dependencias externas. La clave de firma sale de ALTARA_SECRET_KEY; si falta
(desarrollo), se genera una al arrancar y las sesiones se pierden al reiniciar.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import func, select

from altara.db.schema import User, session

log = logging.getLogger("altara.auth")

COOKIE = "altara_session"
SESSION_TTL = 12 * 3600            # sesión normal
REMEMBER_TTL = 30 * 24 * 3600      # «Recordarme»
_DEV_SECRET = secrets.token_bytes(32)


# -- contraseñas -----------------------------------------------------------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    if algo != "scrypt":
        return False
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
    return hmac.compare_digest(digest.hex(), digest_hex)


# -- tokens de sesión ------------------------------------------------------
def _secret() -> bytes:
    key = os.environ.get("ALTARA_SECRET_KEY")
    if key:
        return key.encode()
    return _DEV_SECRET


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_token(user_id: int, ttl: int) -> str:
    payload = _b64(json.dumps({"uid": user_id, "exp": int(time.time()) + ttl}).encode())
    sig = _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}"


def read_token(token: str | None) -> int | None:
    if not token or "." not in token:
        return None
    payload, sig = token.rsplit(".", 1)
    expected = _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(_unb64(payload))
    except ValueError:
        return None
    return data["uid"] if data.get("exp", 0) > time.time() else None


# -- usuarios --------------------------------------------------------------
def public(user: User) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name, "role": user.role}


def authenticate(email: str, password: str) -> User | None:
    with session() as s:
        user = s.scalars(select(User).where(func.lower(User.email) == email.strip().lower())).first()
        if not user or not user.active or not verify_password(password, user.password_hash):
            return None
        user.last_login = datetime.now(timezone.utc)
        s.commit()
        return user


def create_user(email: str, name: str, password: str, role: str = "revisor") -> User:
    with session() as s:
        user = User(email=email.strip().lower(), name=name.strip(), password_hash=hash_password(password), role=role)
        s.add(user)
        s.commit()
        return user


def ensure_admin() -> None:
    """Crea el primer usuario a partir de ALTARA_ADMIN_* si la tabla está vacía."""
    email = os.environ.get("ALTARA_ADMIN_EMAIL")
    password = os.environ.get("ALTARA_ADMIN_PASSWORD")
    with session() as s:
        if s.scalar(select(func.count(User.id))):
            return
    if email and password:
        create_user(email, os.environ.get("ALTARA_ADMIN_NAME", "Administrador"), password, role="admin")
        log.info("Usuario administrador creado: %s", email)
    else:
        log.warning("No hay usuarios. Define ALTARA_ADMIN_EMAIL y ALTARA_ADMIN_PASSWORD o usa python -m altara.users")


def current_user(request: Request) -> User:
    """Dependencia de FastAPI: exige una sesión válida."""
    uid = read_token(request.cookies.get(COOKIE))
    if uid is None:
        raise HTTPException(401, "Sesión no iniciada o vencida")
    with session() as s:
        user = s.get(User, uid)
        if not user or not user.active:
            raise HTTPException(401, "Usuario no disponible")
        return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Solo un administrador puede hacer este cambio.")
    return user
