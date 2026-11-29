import hashlib
import secrets
from datetime import timedelta

from fastapi import APIRouter, HTTPException
from sqlalchemy import or_, select

from ..config import settings
from ..database import DB
from ..models import OtpCode, User, utcnow
from ..schemas import ForgotIn, LoginIn, ResetPasswordIn, SignupIn, UserOut, VerifyOtpIn
from ..security import (create_captcha, create_token, decode_token, hash_password, verify_captcha, verify_password)
from ..services.notifications import send_email

router = APIRouter(prefix="/auth", tags=["auth"])


def _find(db, identifier: str) -> User | None:
    ident = identifier.strip().lower()
    return db.scalar(select(User).where(or_(User.email == ident, User.username == ident)))


def _unique_username(db, base: str) -> str:
    base = "".join(ch for ch in base.lower() if ch.isalnum() or ch in "._")[:24] or "user"
    name = base
    while db.scalar(select(User.id).where(User.username == name)):
        name = f"{base}{secrets.randbelow(9000) + 1000}"
    return name


def _otp_hash(code: str) -> str:
    return hashlib.sha256((code + settings.jwt_secret).encode()).hexdigest()


@router.get("/captcha")
def captcha():
    """Login-page captcha. Send captcha_id + the typed answer back with /auth/login."""
    return create_captcha()


@router.post("/signup", status_code=201)
def signup(body: SignupIn, db: DB):
    email = body.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    username = body.username.lower() if body.username else _unique_username(db, email.split("@")[0])
    if body.username and db.scalar(select(User.id).where(User.username == username)):
        raise HTTPException(409, "Username already taken")
    user = User(name=body.name.strip(), email=email, username=username, phone=body.phone,
                password_hash=hash_password(body.password), country=body.country.strip(), state=body.state,
                annual_income=body.annual_income, category=body.category, gender=body.gender,
                age=body.age, education=body.education, extra_profile={})
    db.add(user)
    db.commit()
    return {"access_token": create_token(user.id, settings.jwt_expire_minutes), "token_type": "bearer",
            "credentials": {"username": user.username, "email": user.email},  # shown on the "your login credentials" page
            "user": UserOut.model_validate(user)}


@router.post("/login")
def login(body: LoginIn, db: DB):
    if settings.captcha_enabled and not verify_captcha(body.captcha_id, body.captcha_answer):
        raise HTTPException(400, "Captcha is incorrect or expired")
    user = _find(db, body.identifier)
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid username/email or password")
    return {"access_token": create_token(user.id, settings.jwt_expire_minutes), "token_type": "bearer",
            "user": UserOut.model_validate(user)}


@router.post("/logout")
def logout():
    """Tokens are stateless - the client just discards its token and shows the 'Thank You' page."""
    return {"message": "Thank You, SchemeGo will welcome you again"}


@router.post("/forgot-password")
def forgot_password(body: ForgotIn, db: DB):
    resp = {"message": "If the account exists, an OTP has been sent."}  # same reply either way (no account enumeration)
    user = _find(db, body.identifier)
    if user:
        code = f"{secrets.randbelow(10 ** 6):06d}"
        db.add(OtpCode(user_id=user.id, code_hash=_otp_hash(code), expires_at=utcnow() + timedelta(minutes=10)))
        db.commit()
        send_email(user.email, "Your SchemeGo password reset OTP", f"Your OTP is {code}. It is valid for 10 minutes.")
        if settings.dev_mode:
            resp["dev_otp"] = code  # demo convenience only; set DEV_MODE=false in production
    return resp


@router.post("/verify-otp")
def verify_otp(body: VerifyOtpIn, db: DB):
    user = _find(db, body.identifier)
    otp = user and db.scalar(select(OtpCode).where(OtpCode.user_id == user.id, OtpCode.used == False)  # noqa: E712
                             .order_by(OtpCode.id.desc()))
    if not otp or otp.expires_at < utcnow() or otp.attempts >= 5:
        raise HTTPException(400, "OTP expired or invalid. Request a new one.")
    otp.attempts += 1
    if otp.code_hash != _otp_hash(body.otp):
        db.commit()
        raise HTTPException(400, "Incorrect OTP")
    otp.used = True
    db.commit()
    return {"verified": True, "reset_token": create_token(user.id, 10, purpose="reset")}


@router.post("/reset-password")
def reset_password(body: ResetPasswordIn, db: DB):
    data = decode_token(body.reset_token, "reset")
    user = db.get(User, int(data["sub"]))
    if not user:
        raise HTTPException(404, "User not found")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return {"message": "Password changed successfully"}
