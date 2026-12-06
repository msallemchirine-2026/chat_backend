# app/main.py
from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import Base, engine, get_db
from app.routers import auth, chat, conversations

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Backend de messagerie IA",
    version="0.8.0",
    description="Connexion SQLite, inscription, JWT, conversations, propriété et cache mémoire temporaire.",
)

app.include_router(auth.router)
app.include_router(conversations.router)
app.include_router(chat.router)


@app.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Erreur de connexion à la base") from exc
    return {"status": "ok", "database": "connected"}