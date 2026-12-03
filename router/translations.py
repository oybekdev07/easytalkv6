from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from cache import cache
from db import get_db
from logger import client_ip, get_logger
from models.translation import Translation
from schemas.translations import CreateTranslation, TranslationOut, UpdateTranslation

router = APIRouter()
log = get_logger("translations")

TRANSLATION_TTL = 300  # soniya


def _key(translation_id: int) -> str:
    return f"translation:{translation_id}"


@router.post("/", response_model=TranslationOut, status_code=201)
def create_translation(request: Request, translation: CreateTranslation, db: Session = Depends(get_db)):
    db_translation = Translation(**translation.model_dump())
    db.add(db_translation)
    db.commit()
    db.refresh(db_translation)
    log.info("translation_created id=%s ip=%s", db_translation.id, client_ip(request))
    return db_translation


@router.get("/", response_model=List[TranslationOut])
def list_translations(skip: int = 0, limit: int = 50, db: Session = Depends(get_db)):
    return db.query(Translation).order_by(Translation.id.desc()).offset(skip).limit(min(limit, 200)).all()


@router.get("/{translation_id}", response_model=TranslationOut)
def get_translation(translation_id: int, db: Session = Depends(get_db)):
    cached = cache.get_json(_key(translation_id))
    if cached is not None:
        return cached
    translation = db.query(Translation).filter(Translation.id == translation_id).first()
    if not translation:
        raise HTTPException(status_code=404, detail="Translation not found")
    cache.set_json(
        _key(translation_id),
        TranslationOut.model_validate(translation).model_dump(mode="json"),
        ttl=TRANSLATION_TTL,
    )
    return translation


@router.put("/{translation_id}", response_model=TranslationOut)
def update_translation(request: Request, translation_id: int, translation: UpdateTranslation, db: Session = Depends(get_db)):
    db_translation = db.query(Translation).filter(Translation.id == translation_id).first()
    if not db_translation:
        raise HTTPException(status_code=404, detail="Translation not found")
    for key, value in translation.model_dump(exclude_unset=True).items():
        setattr(db_translation, key, value)
    db.commit()
    db.refresh(db_translation)
    cache.delete(_key(translation_id))
    log.info("translation_updated id=%s ip=%s", translation_id, client_ip(request))
    return db_translation


@router.delete("/{translation_id}")
def delete_translation(request: Request, translation_id: int, db: Session = Depends(get_db)):
    db_translation = db.query(Translation).filter(Translation.id == translation_id).first()
    if not db_translation:
        raise HTTPException(status_code=404, detail="Translation not found")
    db.delete(db_translation)
    db.commit()
    cache.delete(_key(translation_id))
    log.info("translation_deleted id=%s ip=%s", translation_id, client_ip(request))
    return {"detail": "Translation deleted successfully"}
