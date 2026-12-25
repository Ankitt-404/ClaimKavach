from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_database_session
from app.api.auth_routes import router as auth_router


app = FastAPI(title="Motor Claims Intake")
from app.api.auth_routes import router as auth_router
from app.api.claim_routes import router as claim_router
from fastapi import APIRouter, FastAPI
import fastapi_swagger_dark as fsd
from app.api.adjuster_routes import router as adjuster_router

app = FastAPI(docs_url=None)
router = APIRouter()
app.include_router(adjuster_router)
fsd.install(router)
app.include_router(router)


app.include_router(auth_router)


app.include_router(claim_router)

@app.get("/health")
def health_check(database_session: Session = Depends(get_database_session)):
    try:
        database_session.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="database unreachable")
    return {"status": "ok", "database": "connected"}