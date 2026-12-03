import json
import os
import random
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator

DB_PATH = Path(os.getenv("DB_PATH", "data/subscriptions.json")).expanduser()
DB_LOCK = threading.RLock()

PERSONAL_PLAN = {
    "tier": "personal",
    "name": "Shaxsiy — Oddiy odam (Yengil)",
    "audience": "Shaxsiy kundalik foydalanish va o'rganish",
    "inn_rule": "Talab qilinmaydi",
    "monthly_min_uzs": 100_000,
    "monthly_max_uzs": 150_000,
    "monthly_uzs": 100_000,
    "yearly_min_uzs": 1_000_000,
    "yearly_max_uzs": 1_500_000,
    "yearly_uzs": 1_000_000,
    "yearly_saving_uzs": 200_000,
    "max_screens": 1,
    "requires_inn": False,
    "summary": "Asosiy lug'at va kundalik so'zlar, bitta shaxsiy qurilma, cheklangan tezkor/sohaviy qidiruv",
    "features": [
        "Asosiy lug'at va kundalik so'zlar",
        "1 ta shaxsiy qurilma (STIR shart emas)",
        "Cheklangan tezkor/sohaviy qidiruv",
    ],
}

PLANS = {
    "start": {
        "tier": "org",
        "name": "Start (1-2 ekran / Pilot)",
        "audience": "1 ta kichik nuqta yoki sinov",
        "inn_rule": "9 xonali STIR shart",
        "monthly_uzs": 800_000,
        "yearly_uzs": 8_000_000,
        "yearly_saving_uzs": 1_600_000,
        "max_screens": 2,
        "requires_inn": True,
        "summary": "1-2 ish o'rni/ekran, boshlang'ich xizmat ko'rsatish",
        "features": ["1-2 ish o'rni/ekran", "Boshlang'ich xizmat ko'rsatish", "942+ video va 179+ lug'at"],
    },
    "standart": {
        "tier": "org",
        "name": "Standart (Filial / DXM)",
        "audience": "Bank filiali, DXM yoki ofis",
        "inn_rule": "9 xonali STIR shart",
        "monthly_uzs": 1_500_000,
        "yearly_uzs": 15_000_000,
        "yearly_saving_uzs": 3_000_000,
        "max_screens": 10,
        "requires_inn": True,
        "summary": "10 tagacha ekran, to'liq baza va muntazam yangilanish",
        "features": ["10 tagacha ekran", "To'liq baza va muntazam yangilanish", "Filial / DXM ish oqimi"],
    },
    "korporativ": {
        "tier": "org",
        "name": "Korporativ (Tarmoq / Bank)",
        "audience": "Ko'p filialli bank yoki yirik idora",
        "inn_rule": "9 xonali STIR shart",
        "monthly_uzs": 3_000_000,
        "yearly_uzs": 30_000_000,
        "yearly_saving_uzs": 6_000_000,
        "max_screens": 999,
        "requires_inn": True,
        "summary": "Cheksiz ekran, bank/davlat maxsus atamalari, ustuvor yordam",
        "features": ["Cheksiz ekran", "Bank/davlat maxsus atamalari", "24/7 ustuvor yordam"],
    },
}

ALL_PLANS = {"personal": PERSONAL_PLAN, **PLANS}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def generate_access_code() -> str:
    return f"ET-{random.randint(100000, 999999)}"


class PersonalCreate(BaseModel):
    full_name: str
    contact_phone: str = ""
    billing_cycle: Literal["monthly", "yearly"] = "monthly"
    personal_tier: Literal["100k", "150k"] = "100k"

    @field_validator("full_name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Ismingizni kamida 2 ta belgi bilan kiriting")
        return value

    @field_validator("contact_phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        return value.strip()


class OrgCreate(BaseModel):
    org_name: str
    inn: str
    contact_phone: str = ""
    plan: Literal["start", "standart", "korporativ"] = "standart"
    billing_cycle: Literal["monthly", "yearly"] = "monthly"

    @field_validator("org_name")
    @classmethod
    def validate_org_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Tashkilot nomini kamida 2 ta belgi bilan kiriting")
        return value

    @field_validator("inn")
    @classmethod
    def validate_inn(cls, value: str) -> str:
        digits = re.sub(r"\D", "", value or "")
        if len(digits) != 9:
            raise ValueError("Tashkilot STIR (INN) 9 ta raqamdan iborat bo'lishi shart")
        return digits

    @field_validator("contact_phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        return value.strip()


class OrgVerifyLogin(BaseModel):
    inn: str
    access_code: str

    @field_validator("inn")
    @classmethod
    def validate_inn(cls, value: str) -> str:
        digits = re.sub(r"\D", "", value or "")
        if len(digits) != 9:
            raise ValueError("STIR 9 ta raqamdan iborat bo'lishi shart")
        return digits

    @field_validator("access_code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        code = value.strip().upper()
        if len(code) < 4:
            raise ValueError("Maxfiy kirish kodini kiriting")
        return code


class RenewRequest(BaseModel):
    billing_cycle: Literal["monthly", "yearly"] = "monthly"


class ConfirmPaymentRequest(BaseModel):
    payment_ref: str = ""


def load_db() -> list[dict]:
    with DB_LOCK:
        if not DB_PATH.exists():
            return []
        try:
            data = json.loads(DB_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            raise HTTPException(status_code=500, detail="Obuna ma'lumotlarini o'qib bo'lmadi") from exc
        if not isinstance(data, list):
            raise HTTPException(status_code=500, detail="Obuna ma'lumotlari formati noto'g'ri")
        return data


def save_db(rows: list[dict]) -> None:
    with DB_LOCK:
        try:
            DB_PATH.parent.mkdir(parents=True, exist_ok=True)
            temp_path = DB_PATH.with_suffix(DB_PATH.suffix + ".tmp")
            temp_path.write_text(
                json.dumps(rows, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temp_path.replace(DB_PATH)
        except OSError as exc:
            raise HTTPException(status_code=500, detail="Obuna ma'lumotlarini saqlab bo'lmadi") from exc


def enrich_status(item: dict) -> dict:
    payment_status = item.get("payment_status", "active")
    if payment_status == "pending_payment":
        return {**item, "days_left": 0, "status": "active"}

    now = now_utc()
    expires_at = parse_datetime(item["expires_at"])
    seconds_left = (expires_at - now).total_seconds()
    days_left = max(0, int((seconds_left + 86_399) // 86_400))
    status = "expired" if seconds_left <= 0 else "expiring_soon" if days_left <= 5 else "active"
    return {**item, "days_left": days_left, "status": status}


router = APIRouter(prefix="/api/subscriptions", tags=["Subscriptions"])


@router.get("/plans")
def get_plans():
    return {"personal_plan": PERSONAL_PLAN, "plans": PLANS, "all_plans": ALL_PLANS}


@router.get("/orgs")
def list_orgs():
    return {"orgs": [enrich_status(row) for row in load_db()]}


@router.post("/personal")
def create_personal(payload: PersonalCreate):
    with DB_LOCK:
        rows = load_db()
        is_150k = payload.personal_tier == "150k"
        monthly_price = 150_000 if is_150k else 100_000
        yearly_price = 1_500_000 if is_150k else 1_000_000
        saving_price = 300_000 if is_150k else 200_000
        days = 365 if payload.billing_cycle == "yearly" else 30
        price = yearly_price if payload.billing_cycle == "yearly" else monthly_price
        now = now_utc()
        sub_id = f"PRS-{int(now.timestamp())}"
        access_code = generate_access_code()

        record = {
            "id": sub_id,
            "account_type": "personal",
            "org_name": payload.full_name,
            "inn": "-",
            "contact_phone": payload.contact_phone,
            "plan": "personal",
            "plan_title": f"Shaxsiy ({monthly_price // 1000} ming so'm/oy)",
            "billing_cycle": payload.billing_cycle,
            "price_uzs": price,
            "yearly_saving_uzs": saving_price,
            "payment_status": "pending_payment",
            "payment_ref": "",
            "access_code": access_code,
            "started_at": now.isoformat(timespec="seconds"),
            "expires_at": (now + timedelta(days=days)).isoformat(timespec="seconds"),
        }
        rows.append(record)
        save_db(rows)
    return {
        "ok": True,
        "org": enrich_status(record),
        "message": "Arizangiz qabul qilindi. To'lov tasdiqlangach kirish faollashadi.",
    }


@router.post("/orgs")
def create_org(payload: OrgCreate):
    with DB_LOCK:
        rows = load_db()
        if any(row.get("inn") == payload.inn for row in rows):
            raise HTTPException(
                status_code=409,
                detail="Bu STIR bilan tashkilot avval ro'yxatdan o'tgan. Mavjud tashkilotga STIR va maxfiy kod bilan kiring.",
            )

        plan = PLANS[payload.plan]
        days = 365 if payload.billing_cycle == "yearly" else 30
        price = plan["yearly_uzs"] if payload.billing_cycle == "yearly" else plan["monthly_uzs"]
        now = now_utc()
        access_code = generate_access_code()

        record = {
            "id": f"ORG-{int(now.timestamp())}-{payload.inn[-4:]}",
            "account_type": "org",
            "org_name": payload.org_name,
            "inn": payload.inn,
            "contact_phone": payload.contact_phone,
            "plan": payload.plan,
            "plan_title": plan["name"],
            "billing_cycle": payload.billing_cycle,
            "price_uzs": price,
            "yearly_saving_uzs": plan["yearly_saving_uzs"],
            "payment_status": "pending_payment",
            "payment_ref": "",
            "access_code": access_code,
            "started_at": now.isoformat(timespec="seconds"),
            "expires_at": (now + timedelta(days=days)).isoformat(timespec="seconds"),
        }
        rows.append(record)
        save_db(rows)
    return {
        "ok": True,
        "org": enrich_status(record),
        "message": "Tashkilot arizasi saqlandi. Pul o'tkazmasi tasdiqlangach kirish kodi bilan kirish mumkin bo'ladi.",
    }


@router.post("/orgs/{org_id}/confirm-payment")
def confirm_payment(org_id: str, req: ConfirmPaymentRequest):
    with DB_LOCK:
        rows = load_db()
        for index, row in enumerate(rows):
            if row.get("id") != org_id:
                continue
            days = 365 if row.get("billing_cycle") == "yearly" else 30
            now = now_utc()
            row["payment_status"] = "active"
            if req.payment_ref.strip():
                row["payment_ref"] = req.payment_ref.strip()
            if not row.get("access_code"):
                row["access_code"] = generate_access_code()
            row["started_at"] = now.isoformat(timespec="seconds")
            row["expires_at"] = (now + timedelta(days=days)).isoformat(timespec="seconds")
            rows[index] = row
            save_db(rows)
            return {"ok": True, "org": enrich_status(row)}
    raise HTTPException(status_code=404, detail="Obuna topilmadi")


@router.post("/verify-org")
def verify_org_login(payload: OrgVerifyLogin):
    for row in load_db():
        if row.get("inn") == payload.inn:
            if row.get("access_code", "").upper() != payload.access_code:
                raise HTTPException(status_code=403, detail="STIR yoki maxfiy kirish kodi noto'g'ri")
            enriched = enrich_status(row)
            if enriched["status"] == "pending_payment":
                raise HTTPException(status_code=402, detail="To'lov hali tasdiqlanmagan")
            if enriched["status"] == "expired":
                raise HTTPException(status_code=403, detail="Obuna muddati tugagan")
            return {
                "ok": True,
                "org": enriched,
                "redirect_url": f"/frontend-v2/index.html?org_id={enriched['id']}",
            }
    raise HTTPException(status_code=404, detail="Bunday STIR bilan faol tashkilot topilmadi")


@router.post("/orgs/{org_id}/renew")
def renew_org(org_id: str, req: RenewRequest):
    with DB_LOCK:
        rows = load_db()
        for index, row in enumerate(rows):
            if row.get("id") != org_id:
                continue
            plan_key = row["plan"]
            plan = ALL_PLANS.get(plan_key, PLANS["start"])
            days = 365 if req.billing_cycle == "yearly" else 30
            price = plan["yearly_uzs"] if req.billing_cycle == "yearly" else plan["monthly_uzs"]
            now = now_utc()
            current_expiry = parse_datetime(row["expires_at"])
            base_time = max(current_expiry, now)
            row["billing_cycle"] = req.billing_cycle
            row["price_uzs"] = price
            row["payment_status"] = "active"
            row["expires_at"] = (base_time + timedelta(days=days)).isoformat(timespec="seconds")
            rows[index] = row
            save_db(rows)
            return {"ok": True, "org": enrich_status(row)}
    raise HTTPException(status_code=404, detail="Obuna topilmadi")


@router.get("/check/{org_id}")
def check_access(org_id: str):
    for row in load_db():
        if row.get("id") == org_id:
            enriched = enrich_status(row)
            allowed = enriched["status"] in ("active", "expiring_soon")
            return {"allowed": allowed, "org": enriched}
    raise HTTPException(status_code=404, detail="Obuna topilmadi")
# DEMO_PAYMENT_BYPASS active
