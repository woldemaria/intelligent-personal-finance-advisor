from fastapi import FastAPI
from fastapi.responses import Response

from app.core.config import settings
from app.models.database import Base, engine
from app.api.routes import router

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title=settings.app_name,
    version=settings.srs_version,
    description="Unified General-Purpose AI & Personal Financial Intelligence Platform (IPFA-SRS-001 v1.2)",
)

app.include_router(router, prefix="/api/v1")


@app.get("/", tags=["system"])
def home():
    """Provide a friendly entry point instead of returning a 404 at the site root."""
    return {
        "name": settings.app_name,
        "version": settings.srs_version,
        "status": "ok",
        "message": "Welcome to the Intelligent Personal Finance Advisor API.",
        "docs": "/docs",
        "redoc": "/redoc",
        "health": "/health",
        "api_prefix": "/api/v1",
    }


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """Browsers request a favicon automatically; return an empty response when absent."""
    return Response(status_code=204)


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok", "srs_version": settings.srs_version, "currency_default": "ETB"}
