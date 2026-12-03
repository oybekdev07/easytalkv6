from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class CreateUser(BaseModel):
    username: str = Field(min_length=2, max_length=50)
    email: str = Field(min_length=5, max_length=100, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=6, max_length=128)


class UpdateUser(BaseModel):
    username: Optional[str] = Field(default=None, min_length=2, max_length=50)
    email: Optional[str] = Field(default=None, min_length=5, max_length=100, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: Optional[str] = Field(default=None, min_length=6, max_length=128)


class LoginUser(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    """Foydalanuvchi javobi: parol hech qachon qaytarilmaydi."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: Optional[str] = None
    phone: Optional[str] = None
    created_at: Optional[datetime] = None
