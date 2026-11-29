import hashlib
import hmac
import random
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import User

_ITER = 260_000
_bearer = HTTPBearer(auto_error=False)


def hash_password(pw: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), _ITER).hex()
    return f"pbkdf2${_ITER}${salt}${dk}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, it, salt, dk = stored.split("$")
        cand = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), int(it)).hex()
    except ValueError:
        return False
    return hmac.compare_digest(cand, dk)


def create_token(sub: int | str, minutes: int, purpose: str = "access") -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(sub), "purpose": purpose, "iat": now, "exp": now + timedelta(minutes=minutes)}
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str, purpose: str) -> dict:
    try:
        data = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token")
    if data.get("purpose") != purpose:
        raise HTTPException(401, "Invalid token type")
    return data


def get_current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    if not creds:
        raise HTTPException(401, "Not authenticated")
    data = decode_token(creds.credentials, "access")
    user = db.get(User, int(data["sub"]))
    if not user:
        raise HTTPException(401, "User no longer exists")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(x_admin_key: Annotated[str | None, Header()] = None) -> None:
    if not x_admin_key or not hmac.compare_digest(x_admin_key, settings.admin_api_key):
        raise HTTPException(403, "Invalid admin key")


# ---- stateless math captcha (swap for Cloudflare Turnstile / reCAPTCHA in production) ----
def _h(answer: str) -> str:
    return hashlib.sha256((answer + settings.jwt_secret).encode()).hexdigest()


def create_captcha() -> dict:
    a, b = random.randint(1, 9), random.randint(1, 9)
    token = jwt.encode(
        {"h": _h(str(a + b)), "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        settings.jwt_secret, algorithm="HS256",
    )
    return {"captcha_id": token, "question": f"{a} + {b} = ?"}


def verify_captcha(captcha_id: str | None, answer: str | None) -> bool:
    if not captcha_id or answer is None:
        return False
    try:
        data = jwt.decode(captcha_id, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return False
    return hmac.compare_digest(data["h"], _h(answer.strip()))
