"""Loglar: logs/app.log (hammasi) va logs/error.log (faqat ogohlantirish va xatolar).

Fayllar avtomatik aylanadi (5 MB x 3 ta), disk to'lib ketmaydi.
Parollar, so'rov tanasi va URL parametrlari HECH QACHON yozilmaydi.
"""
import logging
import os
import time
import uuid
from logging.handlers import RotatingFileHandler

from fastapi import Request
from fastapi.responses import JSONResponse

ROOT_NAME = "easytalk"
_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def setup_logging() -> None:
    root = logging.getLogger(ROOT_NAME)
    if root.handlers:  # ikki marta sozlamaslik uchun
        return
    root.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())
    root.propagate = False

    formatter = logging.Formatter(_FORMAT)
    handlers = [logging.StreamHandler()]
    try:
        log_dir = os.getenv("LOG_DIR", "logs")
        os.makedirs(log_dir, exist_ok=True)
        app_file = RotatingFileHandler(
            os.path.join(log_dir, "app.log"), maxBytes=5_000_000, backupCount=3, encoding="utf-8"
        )
        err_file = RotatingFileHandler(
            os.path.join(log_dir, "error.log"), maxBytes=5_000_000, backupCount=3, encoding="utf-8"
        )
        err_file.setLevel(logging.WARNING)
        handlers += [app_file, err_file]
    except OSError as e:  # papkaga yozib bo'lmasa ham ilova ishlayveradi
        print(f"Log faylini ochib bo'lmadi: {e}")

    for h in handlers:
        h.setFormatter(formatter)
        root.addHandler(h)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"{ROOT_NAME}.{name}")


def mask_email(email: str) -> str:
    """o***@x.uz — logda to'liq email ko'rinmasligi uchun."""
    try:
        name, domain = email.split("@", 1)
        return f"{name[:1]}***@{domain}"
    except ValueError:
        return "***"


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "-"


_req_log = get_logger("http")


async def log_requests(request: Request, call_next):
    """Har bir HTTP so'rovni yozadi va kutilmagan xatolarni ushlaydi."""
    request_id = uuid.uuid4().hex[:8]
    request.state.request_id = request_id
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        ms = (time.perf_counter() - start) * 1000
        _req_log.exception("id=%s %s %s -> 500 (%.0f ms) ip=%s", request_id, request.method, request.url.path, ms, client_ip(request))
        return JSONResponse(
            status_code=500,
            content={"detail": "Ichki server xatosi", "request_id": request_id},
            headers={"X-Request-ID": request_id},
        )
    ms = (time.perf_counter() - start) * 1000
    level = logging.ERROR if response.status_code >= 500 else logging.WARNING if response.status_code >= 400 else logging.INFO
    _req_log.log(level, "id=%s %s %s -> %s (%.0f ms) ip=%s", request_id, request.method, request.url.path, response.status_code, ms, client_ip(request))
    response.headers["X-Request-ID"] = request_id
    return response
