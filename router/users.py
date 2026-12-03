from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from cache import cache
from db import get_db
from logger import client_ip, get_logger, mask_email
from models.user import User
from schemas.users import CreateUser, LoginUser, UpdateUser, UserOut
from security import LIMIT_LOGIN, LIMIT_REGISTER, hash_password, limiter, verify_password

router = APIRouter()
log = get_logger("users")

USER_TTL = 60  # soniya


def _key(user_id: int) -> str:
    return f"user:{user_id}"


@router.post("/", response_model=UserOut, status_code=201)
@limiter.limit(LIMIT_REGISTER)
def create_user(request: Request, user: CreateUser, db: Session = Depends(get_db)):
    data = user.model_dump()
    data["password"] = hash_password(data["password"])
    db_user = User(**data)
    db.add(db_user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        log.warning("register: email band %s ip=%s", mask_email(user.email), client_ip(request))
        raise HTTPException(status_code=409, detail="Bu email allaqachon ro'yxatdan o'tgan")
    db.refresh(db_user)
    log.info("user_created id=%s ip=%s", db_user.id, client_ip(request))
    return db_user


@router.post("/login", response_model=UserOut)
@limiter.limit(LIMIT_LOGIN)
def login(request: Request, data: LoginUser, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == data.email).first()
    # Email yoki parol xato bo'lsa bir xil xabar (qaysi biri xatoligini oshkor qilmaymiz)
    if not user or not verify_password(data.password, user.password):
        log.warning("login_failed email=%s ip=%s", mask_email(data.email), client_ip(request))
        raise HTTPException(status_code=401, detail="Email yoki parol noto'g'ri")
    log.info("login_ok id=%s ip=%s", user.id, client_ip(request))
    return user


@router.get("/", response_model=List[UserOut])
def list_users(skip: int = 0, limit: int = 50, db: Session = Depends(get_db)):
    return db.query(User).offset(skip).limit(min(limit, 200)).all()


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, db: Session = Depends(get_db)):
    cached = cache.get_json(_key(user_id))
    if cached is not None:
        return cached
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    cache.set_json(_key(user_id), UserOut.model_validate(user).model_dump(mode="json"), ttl=USER_TTL)
    return user


@router.put("/{user_id}", response_model=UserOut)
def update_user(request: Request, user_id: int, user: UpdateUser, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.id == user_id).first()
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")
    update_data = user.model_dump(exclude_unset=True)
    if "password" in update_data:
        update_data["password"] = hash_password(update_data["password"])
    for key, value in update_data.items():
        setattr(db_user, key, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Bu email band")
    db.refresh(db_user)
    cache.delete(_key(user_id))
    log.info("user_updated id=%s fields=%s ip=%s", user_id, sorted(update_data), client_ip(request))
    return db_user


@router.delete("/{user_id}")
def delete_user(request: Request, user_id: int, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.id == user_id).first()
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")
    db.delete(db_user)
    db.commit()
    cache.delete(_key(user_id))
    log.info("user_deleted id=%s ip=%s", user_id, client_ip(request))
    return {"detail": "User deleted successfully"}
