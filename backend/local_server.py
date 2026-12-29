"""Single-machine installation. Always bind the web service to loopback."""
import os
from pathlib import Path
import secrets

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

BIND = "127.0.0.1"


def configure(directory: Path, port: int, *, brand=""):
    directory = directory.absolute()
    if directory.resolve() != directory or directory.is_symlink():
        raise RuntimeError("The data directory cannot be a symlink")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for file in ("sales.db", "uploads", "mailbox.dpapi", "model.dpapi", "first-setup.txt"):
        path = directory / file
        if path.resolve() != path or path.is_symlink():
            raise RuntimeError("Data links are not allowed")
    (directory / "uploads").mkdir(mode=0o700, exist_ok=True)
    os.environ.update(
        DATABASE_PATH=str(directory / "sales.db"), STORAGE_ROOT=str(directory / "uploads"),
        JWT_SECRET_KEY=secrets.token_urlsafe(60), JWT_ACCESS_TOKEN_EXPIRE_MINUTES="480",
        EMAIL_MODE="mock", EMAIL_SEND_ENABLED="false", GMAIL_ACCOUNT="",
        SALES_DEMO="0", SALES_EMPTY_START="1", SALES_BRAND=brand,
        CORS_ORIGINS=f"http://{BIND}:{port},http://localhost:{port}",
        NO_PROXY="localhost,127.0.0.1,::1", no_proxy="localhost,127.0.0.1,::1",
        LOG_LEVEL="WARNING",
    )
    for name in ("HOST", "PORT", "FOLDER", "USER", "PASSWORD", "AUTH_ID", "SYNC_SECONDS"):
        os.environ.setdefault("SALES_IMAP_" + name, "")
    os.environ.setdefault("SALES_WEBSITE_KEY", "")
    for key, value in dict(
        MOCK_AI="true", MOCK_EMBEDDING="true", OPENAI_API_KEY="",
        SALES_AI_DAILY_CALLS="0"
    ).items():
        os.environ.setdefault(key, value)


def mount(directory: Path, web: Path, port: int, *, protected=False):
    if not (web / "index.html").is_file() or not (web / "assets").is_dir():
        raise RuntimeError("Build the web application before starting the server.")
    from app.database import DATABASE_PATH, SessionLocal
    if DATABASE_PATH != (directory / "sales.db").resolve():
        raise RuntimeError("Database path mismatch")
    from app.main import app
    from app import mailbox_vault, profile
    from app.ai import settings as ai_settings
    from app.models import User
    from app.seed import init_database

    init_database()
    if protected:
        with SessionLocal() as db:
            if not db.query(User).filter(User.password_hash != "").first():
                key = directory / "first-setup.txt"
                if not key.exists():
                    with key.open("x", encoding="ascii") as file:
                        file.write(secrets.token_urlsafe(36))
                profile.protect_first_run(key)
    mailbox_vault.initialize(directory)
    ai_settings.initialize(directory)
    trusted = {f"http://{BIND}:{port}", f"http://localhost:{port}"}

    @app.middleware("http")
    async def local_access(request: Request, call_next):
        origin = request.headers.get("origin", "")
        if (origin and origin not in trusted) or request.headers.get("sec-fetch-site") == "cross-site" and request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "请从本机工作台访问。"}, status_code=403)
        size = request.headers.get("content-length", "0")
        if not size.isdigit() or len(size) > 10 or int(size) > 16 * 1024**2:
            return JSONResponse({"detail": "请求内容超出限制。"}, status_code=413)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        else:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"
            )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[BIND, "localhost"])
    app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str):
        if path.split("/")[0] == "api":
            raise HTTPException(404, "Unknown API route")
        return FileResponse(web / "index.html", headers={"Cache-Control": "no-store"})

    return app
