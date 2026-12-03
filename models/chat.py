from sqlalchemy import TIMESTAMP, Column, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from db import Base


class Conversation(Base):
    """Saqlangan suhbat (onlayn qo'ng'iroq yoki oflayn yuzma-yuz)."""
    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    mode = Column(String(10), nullable=False)  # online | offline
    peer_user_id = Column(Integer, nullable=True)
    peer_name = Column(String(80), nullable=True)
    started_at = Column(TIMESTAMP, nullable=False, server_default=func.current_timestamp())
    ended_at = Column(TIMESTAMP, nullable=True)
    messages = relationship("Message", cascade="all, delete-orphan", order_by="Message.id")


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False, index=True)
    speaker = Column(String(10), nullable=False)  # me | other | sign
    text = Column(Text, nullable=False)
    created_at = Column(TIMESTAMP, nullable=False, server_default=func.current_timestamp())
