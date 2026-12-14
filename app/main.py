import asyncio
from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import Base, engine, get_db
from app.routers import auth, chat, conversations, study_pack

Base.metadata.create_all(bind=engine)

bg_router = APIRouter(tags=["Background"])


class EventRequest(BaseModel):
    event_name: str = Field(..., min_length=1, max_length=200)


async def write_audit_log(event_name: str) -> None:
    """Tâche secondaire exécutée après l'envoi de la réponse HTTP."""
    await asyncio.sleep(0.5)
    print(f"[AUDIT] Événement enregistré : {event_name}")


@bg_router.post("/track-event")
async def track_event(payload: EventRequest, background_tasks: BackgroundTasks) -> dict[str, str]:
    background_tasks.add_task(write_audit_log, payload.event_name)
    return {"status": "queued", "event": payload.event_name}


app = FastAPI(
    title="Backend de messagerie IA",
    version="0.9.0",
    description="Connexion SQLite, inscription, JWT, conversations, appels IA asynchrones, timeout et génération parallèle.",
)

app.include_router(auth.router)
app.include_router(conversations.router)
app.include_router(chat.router)
app.include_router(study_pack.router)
app.include_router(bg_router)


@app.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Erreur de connexion à la base") from exc
    return {"status": "ok", "database": "connected"}