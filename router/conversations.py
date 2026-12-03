"""Saqlangan suhbatlar (matn ko'rinishida): kim nima degani keyin ham o'qilsin."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from db import get_db
from models.chat import Conversation, Message
from models.user import User
from router.auth import current_user

router = APIRouter()

MAX_MESSAGES = 5000  # bitta suhbatda


class NewConversation(BaseModel):
    mode: str = Field(pattern="^(online|offline)$")
    peer_user_id: Optional[int] = None
    peer_name: Optional[str] = Field(default=None, max_length=80)


class NewMessage(BaseModel):
    speaker: str = Field(pattern="^(me|other|sign)$")
    text: str = Field(min_length=1, max_length=1000)


def _own(db: Session, user: User, cid: int) -> Conversation:
    conv = db.query(Conversation).filter(Conversation.id == cid, Conversation.user_id == user.id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Suhbat topilmadi")
    return conv


def _msg(m: Message) -> dict:
    return {"id": m.id, "speaker": m.speaker, "text": m.text, "at": m.created_at.isoformat() if m.created_at else None}


def _head(c: Conversation, count: int = 0, preview: str = "") -> dict:
    return {
        "id": c.id, "mode": c.mode, "peer_name": c.peer_name, "peer_user_id": c.peer_user_id,
        "started_at": c.started_at.isoformat() if c.started_at else None,
        "ended_at": c.ended_at.isoformat() if c.ended_at else None,
        "count": count, "preview": preview,
    }


@router.post("/", status_code=201)
def create(data: NewConversation, user: User = Depends(current_user), db: Session = Depends(get_db)):
    conv = Conversation(user_id=user.id, mode=data.mode, peer_user_id=data.peer_user_id, peer_name=data.peer_name)
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return _head(conv)


@router.post("/{cid}/messages", status_code=201)
def add_message(cid: int, data: NewMessage, user: User = Depends(current_user), db: Session = Depends(get_db)):
    conv = _own(db, user, cid)
    if db.query(func.count(Message.id)).filter(Message.conversation_id == conv.id).scalar() >= MAX_MESSAGES:
        raise HTTPException(status_code=413, detail="Suhbat juda uzun")
    m = Message(conversation_id=conv.id, speaker=data.speaker, text=data.text.strip())
    db.add(m)
    db.commit()
    db.refresh(m)
    return _msg(m)


@router.post("/{cid}/end")
def end(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    conv = _own(db, user, cid)
    conv.ended_at = func.current_timestamp()
    db.commit()
    return {"detail": "ok"}


@router.get("/")
def list_all(skip: int = 0, limit: int = 50, user: User = Depends(current_user), db: Session = Depends(get_db)):
    convs = (db.query(Conversation).filter(Conversation.user_id == user.id)
             .order_by(Conversation.id.desc()).offset(max(skip, 0)).limit(min(limit, 100)).all())
    out = []
    for c in convs:
        count = db.query(func.count(Message.id)).filter(Message.conversation_id == c.id).scalar()
        last = db.query(Message).filter(Message.conversation_id == c.id).order_by(Message.id.desc()).first()
        out.append(_head(c, count, last.text[:80] if last else ""))
    return {"items": out}


@router.get("/{cid}")
def get_one(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    conv = _own(db, user, cid)
    return {**_head(conv, len(conv.messages)), "messages": [_msg(m) for m in conv.messages]}


@router.delete("/{cid}")
def delete(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(_own(db, user, cid))
    db.commit()
    return {"detail": "O'chirildi"}
