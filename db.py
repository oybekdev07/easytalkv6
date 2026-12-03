import os

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Standart: SQLite (alohida server kerak emas, kam RAM yeydi).
# MySQL ishlatmoqchi bo'lsangiz, .env faylida yozing:
# DATABASE_URL=mysql+pymysql://root:parol@localhost:3306/easytalk
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./easytalk.db")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
