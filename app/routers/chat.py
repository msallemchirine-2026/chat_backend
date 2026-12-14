import asyncio
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(tags=["Chat"])


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)


class ChatResponse(BaseModel):
    reply: str


class AIServiceError(Exception):
    """Erreur levée lors d'une défaillance temporaire du service IA."""


async def generate_chat_reply(message: str) -> str:
    """Service IA asynchrone simulé (remplaçable par un appel OpenRouter async)."""
    await asyncio.sleep(1.0)
    return f"Réponse simulée pour : {message}"


@router.post("/chat", response_model=ChatResponse)
async def chat_placeholder(payload: ChatRequest) -> ChatResponse:
    try:
        reply_text = await asyncio.wait_for(
            generate_chat_reply(payload.message),
            timeout=5.0,
        )
        return ChatResponse(reply=reply_text)
    except asyncio.TimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail="Le service IA met trop de temps à répondre.",
        ) from exc
    except AIServiceError as exc:
        raise HTTPException(
            status_code=502,
            detail="Le service IA est temporairement indisponible.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Une erreur inattendue est survenue lors du traitement.",
        ) from exc