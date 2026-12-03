import envfile  # noqa: F401  (.env ni birinchi o‘qiydi)
import os
from contextlib import asynccontextmanager

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import text

import otp_providers
import models  # noqa: F401  (jadvallarni ro'yxatdan o'tkazadi)
from cache import cache
from db import DATABASE_URL, engine
from logger import client_ip, get_logger, log_requests, setup_logging
from router import ws
from router.admin import router as admin_router
from router.auth import router as auth_router
from router.calls import router as calls_router, ws_router as calls_ws_router
from router.conversations import router as conversations_router
from router.mix import mix_router
from router.signs import MEDIA_DIR, router as signs_router
from router.translations import router as translation_router
from router.users import router as user_router
from security import allowed_origins, limiter, security_headers
from subscriptions import router as subscriptions_router

setup_logging()
log = get_logger("main")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def run_migrations() -> None:
    """Bazani eng so'nggi sxemaga ko'taradi (ma'lumotlar saqlanadi).
    O'chirish uchun: RUN_MIGRATIONS=0 va qo'lda `alembic upgrade head`."""
    cfg = Config(os.path.join(BASE_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BASE_DIR, "alembic"))
    command.upgrade(cfg, "head")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("RUN_MIGRATIONS", "1") == "1":
        run_migrations()
        log.info("Baza migratsiyalari bajarildi")
    if otp_providers.dev_mode():
        log.warning("OTP SINOV REJIMI: kod yuboruvchi kanal sozlanmagan, kodlar javobda qaytadi. Internetga chiqarishdan oldin .env ni to'ldiring")
    log.info("EasyTalk ishga tushdi (kesh=%s, baza=%s)", cache.name, DATABASE_URL.split(":", 1)[0])
    yield
    log.info("EasyTalk to'xtadi")


app = FastAPI(title="EasyTalk", docs_url="/docs", lifespan=lifespan)

# Rate limiting
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Middleware tartibi: oxirgi qo'shilgani eng tashqi bo'ladi.
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.middleware("http")(security_headers)
app.middleware("http")(log_requests)  # eng tashqi: 429 va 500 ham logga tushadi

# Routerlar
app.include_router(user_router, prefix="/api/users", tags=["Users"])
app.include_router(translation_router, prefix="/api/translations", tags=["Translations"])
app.include_router(mix_router, prefix="/api/mix", tags=["Mix"])
app.include_router(signs_router, prefix="/api/signs", tags=["Signs"])
app.include_router(auth_router, prefix="/api/auth", tags=["Auth"])
app.include_router(conversations_router, prefix="/api/conversations", tags=["Conversations"])
app.include_router(calls_router, prefix="/api/calls", tags=["Calls"])
app.include_router(admin_router, prefix="/api/admin", tags=["Admin"])
app.include_router(subscriptions_router)
app.include_router(ws.router, tags=["WebSocket"])
app.include_router(calls_ws_router, tags=["WebSocket"])

# Statik fayllar: papka yo'q bo'lsa server yiqilmaydi
os.makedirs("images", exist_ok=True)
app.mount("/images", StaticFiles(directory="images"), name="images")
os.makedirs(os.path.join(MEDIA_DIR, "words"), exist_ok=True)
app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")  # imo GIF/video
for name in ("frontend-v1", "frontend-v2"):
    path = os.path.join("frontend", name)
    if os.path.isdir(path):
        app.mount(f"/{name}", StaticFiles(directory=path, html=True), name=name)


@app.get("/")
def read_root():
    return {
        "message": "EasyTalk Backend is running!",
        "docs": "/docs",
        "app": "/frontend-v2/",
        "admin": "/frontend-v2/admin.html",
        "subscriptions": "/frontend-v2/subscriptions.html",
        "demo": "/frontend-v1/",
    }


@app.get("/health")
def health():
    """Holat tekshiruvi (Docker/monitoring uchun)."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        log.exception("health: baza xatosi")
        db_ok = False
    body = {"status": "ok" if db_ok else "degraded", "db": db_ok, "cache": cache.name}
    return JSONResponse(body, status_code=200 if db_ok else 503)


if __name__ == "__main__":
    # `python main.py` ham ishlaydi
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))


# DEMO_ROOT_FREE_REDIRECT
try:
    from fastapi.responses import RedirectResponse
    if 'app' in globals():
        @app.get("/", include_in_schema=False)
        async def _demo_root_redirect():
            return RedirectResponse(url="/frontend-v2/index.html?mode=free", status_code=302)
except Exception as _err:
    pass