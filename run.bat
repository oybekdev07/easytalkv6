@echo off
REM Windows uchun: virtual muhit yaratadi, kutubxonalarni yangilaydi va serverni ishga tushiradi.
if not exist .venv (
    py -3.11 -m venv .venv || py -3.12 -m venv .venv
)
call .venv\Scripts\activate
REM Har safar tekshiradi (hammasi o'rnatilgan bo'lsa bir necha soniya oladi)
pip install -q -r requirements.txt
uvicorn main:app --reload --host 0.0.0.0 --port 8000
