from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter(tags=["Chat"])


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)


class ChatResponse(BaseModel):
    reply: str


@router.post("/chat", response_model=ChatResponse)
def chat_placeholder(payload: ChatRequest) -> ChatResponse:
    return ChatResponse(reply=f"Réponse simulée pour : {payload.message}")