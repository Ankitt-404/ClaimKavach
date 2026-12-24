from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_database_session
from app.api.auth_routes import router as auth_router


app = FastAPI(title="Motor Claims Intake")
from app.api.auth_routes import router as auth_router
from app.api.claim_routes import router as claim_router

app.include_router(auth_router)

app.include_router(auth_router)
app.include_router(claim_router)

@app.get("/health")
def health_check(database_session: Session = Depends(get_database_session)):
    try:
        database_session.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="database unreachable")
    return {"status": "ok", "database": "connected"}