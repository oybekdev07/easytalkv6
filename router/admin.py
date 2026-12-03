"""Admin panel uchun: statistika va foydalanuvchilar ro'yxati (video yuklash router/signs.py da)."""
import os

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from db import get_db
from models.chat import Conversation, Message
from models.user import User
from router.signs import MEDIA_DIR, VIDEO_EXT, require_admin
from router.calls import online_ids

router = APIRouter()


@router.get("/check")
def check(request: Request):
    """Admin kaliti/tokeni to'g'rimi (403 bo'lmasa to'g'ri)."""
    require_admin(request)
    return {"ok": True}


@router.get("/stats")
def stats(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    folder = os.path.join(MEDIA_DIR, "words")
    videos = {os.path.splitext(n)[0] for n in os.listdir(folder) if os.path.splitext(n)[1].lower() in VIDEO_EXT} if os.path.isdir(folder) else set()
    return {
        "users": db.query(func.count(User.id)).scalar(),
        "online": len(online_ids()),
        "conversations": db.query(func.count(Conversation.id)).scalar(),
        "messages": db.query(func.count(Message.id)).scalar(),
        "videos": len(videos),
    }


@router.get("/users")
def users(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    rows = db.query(User).order_by(User.id.desc()).limit(200).all()
    online = online_ids()
    return {"items": [{"id": u.id, "name": u.username, "phone": u.phone, "online": u.id in online,
                       "created_at": u.created_at.isoformat() if u.created_at else None} for u in rows]}
