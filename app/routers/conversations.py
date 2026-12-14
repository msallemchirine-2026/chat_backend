from datetime import datetime
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session


from app.database import get_db
from app.models import Conversation, Message, User, utc_now
from app.routers.auth import get_current_user

router = APIRouter(prefix="/conversations", tags=["Conversations"])

AI_CACHE_TTL_SECONDS = 300
AI_CACHE_MAX_ITEMS = 256
ai_response_cache: dict[str, tuple[float, str, int]] = {}


class ConversationCreate(BaseModel):
    title: str = Field(default="Nouvelle conversation", min_length=1, max_length=255)


class ConversationResponse(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    role: Literal["user", "assistant"]
    content: str
    tokens_used: int
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationDetailResponse(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[MessageResponse]

    model_config = {"from_attributes": True}


class MessageExchangeResponse(BaseModel):
    conversation_id: int
    user_message: MessageResponse
    assistant_message: MessageResponse


def get_owned_conversation(
    conversation_id: int,
    current_user: User,
    db: Session,
) -> Conversation:
    conversation = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation introuvable.",
        )

    if conversation.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès refusé : cette conversation appartient à un autre utilisateur.",
        )

    return conversation


def generate_assistant_reply(user_text: str) -> tuple[str, int]:
    cache_key = " ".join(user_text.lower().split())
    now = time.monotonic()

    cached = ai_response_cache.get(cache_key)
    if cached is not None:
        expires_at, cached_reply, cached_tokens = cached
        if now < expires_at:
            return cached_reply, cached_tokens
        del ai_response_cache[cache_key]

    reply = f"Réponse de l'assistant pour : {user_text}"
    tokens_used = max(1, len(reply.split()))

    if len(ai_response_cache) >= AI_CACHE_MAX_ITEMS:
        oldest_key = next(iter(ai_response_cache))
        del ai_response_cache[oldest_key]

    ai_response_cache[cache_key] = (now + AI_CACHE_TTL_SECONDS, reply, tokens_used)
    return reply, tokens_used


@router.post("", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Conversation:
    conversation = Conversation(
        user_id=current_user.id,
        title=payload.title.strip() or "Nouvelle conversation",
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


@router.get("", response_model=list[ConversationResponse])
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Conversation]:
    conversations = db.scalars(
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
    ).all()
    return list(conversations)


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetailResponse,
)
def get_conversation_detail(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Conversation:
    return get_owned_conversation(conversation_id, current_user, db)


@router.post(
    "/{conversation_id}/messages",
    response_model=MessageExchangeResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_message_to_conversation(
    conversation_id: int,
    payload: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageExchangeResponse:
    conversation = get_owned_conversation(conversation_id, current_user, db)
    clean_content = payload.content.strip()

    user_message = Message(
        conversation_id=conversation.id,
        role="user",
        content=clean_content,
        tokens_used=0,
    )
    db.add(user_message)
    db.flush()

    assistant_text, tokens_used = generate_assistant_reply(clean_content)
    assistant_message = Message(
        conversation_id=conversation.id,
        role="assistant",
        content=assistant_text,
        tokens_used=tokens_used,
    )
    db.add(assistant_message)

    conversation.updated_at = utc_now()
    db.commit()
    db.refresh(user_message)
    db.refresh(assistant_message)

    return MessageExchangeResponse(
        conversation_id=conversation.id,
        user_message=MessageResponse.model_validate(user_message),
        assistant_message=MessageResponse.model_validate(assistant_message),
    )