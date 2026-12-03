"""Telefon raqam bilan kirish: kod yuborish -> tasdiqlash -> token.

Token `Authorization: Bearer <token>` headerida yuboriladi.
"""
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import otp_providers
from db import get_db
from logger import client_ip, get_logger
from models.auth import OtpCode
from models.user import User
from schemas.users import UserOut
from security import admin_phones, code_hash, create_token, limiter, parse_token

router = APIRouter()
log = get_logger("auth")

CODE_TTL = 5 * 60            # kod 5 daqiqa yaroqli
RESEND_AFTER = 60            # qayta yuborish oralig'i (soniya)
MAX_PER_HOUR = 5             # bitta raqamga soatiga
MAX_ATTEMPTS = 5             # bitta kodga urinish
DEFAULT_CC = os.getenv("DEFAULT_COUNTRY_CODE", "998")
LIMIT_OTP = os.getenv("RATE_LIMIT_OTP", "10/minute")


def normalize_phone(raw: str) -> str:
    """'+998 90 123-45-67', '998901234567', '901234567' -> '+998901234567'."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 9 and DEFAULT_CC:  # milliy format: 90 123 45 67
        digits = DEFAULT_CC + digits
    if not 10 <= len(digits) <= 15:
        raise HTTPException(status_code=422, detail="Telefon raqam noto'g'ri")
    return "+" + digits


class RequestCode(BaseModel):
    phone: str = Field(min_length=7, max_length=25)
    channel: str = "sms"


class VerifyCode(BaseModel):
    phone: str = Field(min_length=7, max_length=25)
    code: str = Field(min_length=4, max_length=8)
    username: Optional[str] = Field(default=None, min_length=2, max_length=50)


class UpdateMe(BaseModel):
    username: str = Field(min_length=2, max_length=50)


def _utcnow() -> datetime:
    return datetime.utcnow()


@router.get("/config")
def auth_config():
    """Qaysi kanallar ishlaydi; sinov rejimida kod javobda qaytadi."""
    return {"channels": otp_providers.available_channels(), "dev": otp_providers.dev_mode()}


@router.post("/request-code")
@limiter.limit(LIMIT_OTP)
def request_code(request: Request, data: RequestCode, db: Session = Depends(get_db)):
    phone = normalize_phone(data.phone)
    channel = data.channel.lower()
    if channel not in otp_providers.available_channels():
        raise HTTPException(status_code=400, detail="Bu usul hozir mavjud emas")
    now = _utcnow()
    recent = db.query(OtpCode).filter(OtpCode.phone == phone, OtpCode.created_at > now - timedelta(hours=1)).all()
    if recent:
        last = max(r.created_at for r in recent)
        wait = RESEND_AFTER - int((now - last).total_seconds())
        if wait > 0:
            raise HTTPException(status_code=429, detail=f"Yangi kodni {wait} soniyadan keyin so'rang")
        if len(recent) >= MAX_PER_HOUR:
            raise HTTPException(status_code=429, detail="Juda ko'p urinish. Bir soatdan keyin urinib ko'ring")
    db.query(OtpCode).filter(OtpCode.phone == phone).delete()  # eski kodlar bekor
    code = f"{secrets.randbelow(10**6):06d}"
    row = OtpCode(phone=phone, code_hash=code_hash(phone, code), channel=channel,
                  expires_at=now + timedelta(seconds=CODE_TTL), created_at=now)
    db.add(row)
    db.commit()
    try:
        dev = otp_providers.send_code(channel, phone, code)
    except otp_providers.DeliveryError as e:
        db.delete(row)
        db.commit()
        log.warning("kod yuborilmadi channel=%s ip=%s: %s", channel, client_ip(request), e)
        raise HTTPException(status_code=502, detail="Kodni yuborib bo'lmadi. Boshqa usulni sinab ko'ring")
    out = {"sent": True, "channel": channel, "expires_in": CODE_TTL, "resend_in": RESEND_AFTER}
    if dev:
        out["dev_code"] = code  # FAQAT sinov rejimida (hech qaysi kanal sozlanmagan)
    return out


@router.post("/verify-code")
@limiter.limit(LIMIT_OTP)
def verify_code(request: Request, data: VerifyCode, db: Session = Depends(get_db)):
    phone = normalize_phone(data.phone)
    row = db.query(OtpCode).filter(OtpCode.phone == phone).order_by(OtpCode.id.desc()).first()
    if not row or row.expires_at < _utcnow():
        raise HTTPException(status_code=400, detail="Kod topilmadi yoki muddati tugagan. Yangisini so'rang")
    if row.attempts >= MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Urinishlar tugadi. Yangi kod so'rang")
    if not hmac.compare_digest(row.code_hash, code_hash(phone, data.code.strip())):
        row.attempts += 1
        db.commit()
        log.warning("kod xato phone=%s ip=%s", phone[:-4] + "****", client_ip(request))
        raise HTTPException(status_code=400, detail="Kod noto'g'ri")
    db.delete(row)
    user = db.query(User).filter(User.phone == phone).first()
    created = user is None
    if created:
        user = User(username=(data.username or f"Foydalanuvchi {phone[-4:]}").strip(), phone=phone, is_verified=True)
        db.add(user)
    else:
        user.is_verified = True
        if data.username:
            user.username = data.username.strip()
    db.commit()
    db.refresh(user)
    log.info("login_ok id=%s new=%s ip=%s", user.id, created, client_ip(request))
    return {"token": create_token(user.id, phone in admin_phones()), "user": UserOut.model_validate(user), "created": created}


# ---------------------------------------------------------------- joriy foydalanuvchi
def bearer(authorization: Optional[str]) -> Optional[str]:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def current_user(authorization: Optional[str] = Header(default=None), db: Session = Depends(get_db)) -> User:
    payload = parse_token(bearer(authorization))
    user = db.get(User, payload["uid"]) if payload else None
    if not user:
        raise HTTPException(status_code=401, detail="Kirish kerak")
    return user


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@router.put("/me", response_model=UserOut)
def update_me(data: UpdateMe, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.username = data.username.strip()
    db.commit()
    db.refresh(user)
    return user
