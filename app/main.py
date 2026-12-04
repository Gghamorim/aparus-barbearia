
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api import router
from app.auth import router as auth_router
from app.booking_service import BookingService
from app.config import Settings
from app.db import Database
from app.panel_api import router as panel_router

WEB = Path(__file__).with_name("web")
LOGO = Path(__file__).resolve().parents[1] / "static" / "images" / "aparus-logo.png"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    db = Database(settings.panel_db_path)

    @asynccontextmanager
    async def lifespan(application):
        db.initialize()
        yield

    application = FastAPI(title=settings.app_name, lifespan=lifespan)
    application.state.settings = settings
    application.state.db = db
    application.state.booking = BookingService(db)
    application.include_router(router)
    application.include_router(auth_router)
    application.include_router(panel_router)
    application.mount("/painel/assets", StaticFiles(directory=WEB / "assets"), name="panel-assets")

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/panel/"):
            fields = [
                {"loc": error["loc"], "type": error["type"]}
                for error in exc.errors()
            ]
            return JSONResponse(
                {"detail": "Confira os campos informados.", "fields": fields}, status_code=422
            )
        return await request_validation_exception_handler(request, exc)

    @application.middleware("http")
    async def panel_headers(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith(("/painel", "/login", "/api/panel")):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; object-src 'none'; base-uri 'none'; "
                "frame-ancestors 'none'; form-action 'self'"
            )
        return response

    @application.get("/", include_in_schema=False)
    def home():
        return RedirectResponse("/painel")

    @application.get("/login", include_in_schema=False)
    def login_page():
        return FileResponse(WEB / "login.html")

    @application.get("/static/images/aparus-logo.png", include_in_schema=False)
    def brand_logo():
        if not LOGO.is_file():
            raise HTTPException(status_code=404)
        return FileResponse(LOGO, media_type="image/png")

    @application.get("/painel", include_in_schema=False)
    def panel_page():
        return FileResponse(WEB / "panel.html")

    return application


app = create_app()
