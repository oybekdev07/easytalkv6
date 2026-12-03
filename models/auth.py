from sqlalchemy import TIMESTAMP, Column, Integer, String
from sqlalchemy.sql import func

from db import Base


class OtpCode(Base):
    """Tasdiqlash kodi. Kodning o'zi saqlanmaydi, faqat hash."""
    __tablename__ = "otp_codes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    phone = Column(String(20), nullable=False, index=True)
    code_hash = Column(String(64), nullable=False)
    channel = Column(String(12), nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    expires_at = Column(TIMESTAMP, nullable=False)
    created_at = Column(TIMESTAMP, nullable=False, server_default=func.current_timestamp())
