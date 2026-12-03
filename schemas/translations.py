from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class CreateTranslation(BaseModel):
    user_id: Optional[int] = None
    input_text: Optional[str] = None
    translated_text: Optional[str] = None
    source_lang: Optional[str] = None
    target_lang: Optional[str] = None


class UpdateTranslation(CreateTranslation):
    pass


class TranslationOut(CreateTranslation):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: Optional[datetime] = None
