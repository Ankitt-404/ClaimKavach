from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_database_session

app = FastAPI(title="Motor Claims Intake")


@app.get("/health")
def health_check(database_session: Session = Depends(get_database_session)):
    try:
        database_session.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="database unreachable")
    return {"status": "ok", "database": "connected"}