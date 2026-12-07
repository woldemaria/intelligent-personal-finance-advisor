from fastapi import FastAPI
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

@app.get("/health")
def health():
    return {"status": "ok", "srs_version": settings.srs_version, "currency_default": "ETB"}
