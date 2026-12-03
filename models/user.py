from sqlalchemy import TIMESTAMP, Boolean, Column, Integer, String, false
from sqlalchemy.sql import func

from db import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    username = Column(String(50), nullable=False)
    # Telefon orqali kirgan foydalanuvchida email/parol bo'lmaydi
    email = Column(String(100), nullable=True, unique=True, index=True)
    password = Column(String(255), nullable=True)  # hash, ochiq parol emas
    phone = Column(String(20), nullable=True, unique=True, index=True)  # +998901234567
    is_verified = Column(Boolean, nullable=False, server_default=false(), default=False)
    created_at = Column(TIMESTAMP, nullable=False, server_default=func.current_timestamp())
