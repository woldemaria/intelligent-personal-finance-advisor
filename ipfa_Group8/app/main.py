from fastapi import FastAPI
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from app.core.config import settings
from app.models.database import Base, engine
from app.api.routes import router
from app.api.dashboard_routes import router as dashboard_router
from app.api.account_routes import router as account_router

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title=settings.app_name,
    version=settings.srs_version,
    description="Unified General-Purpose AI & Personal Financial Intelligence Platform (IPFA-SRS-001 v1.2)",
)

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(router, prefix="/api/v1")
app.include_router(dashboard_router, prefix="/api/v1")
app.include_router(account_router, prefix="/api/v1")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok", "srs_version": settings.srs_version, "currency_default": "ETB"}
