import asyncio
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(tags=["StudyPack"])


class StudyPackRequest(BaseModel):
    topic: str = Field(..., min_length=1, max_length=500)


class StudyPackResponse(BaseModel):
    cv: str
    quiz: str
    flashcards: str


class AIServiceError(Exception):
    """Erreur levée lors d'une défaillance temporaire du service IA."""


async def generate_cv(topic: str) -> str:
    await asyncio.sleep(1.5)
    return f"Résumé CV orienté compétences pour : {topic}"


async def generate_quiz(topic: str) -> str:
    await asyncio.sleep(1.5)
    return f"Quiz (3 questions) sur : {topic}"


async def generate_flashcards(topic: str) -> str:
    await asyncio.sleep(1.5)
    return f"Flashcards clés sur : {topic}"


@router.post("/study-pack", response_model=StudyPackResponse)
async def create_study_pack(payload: StudyPackRequest) -> StudyPackResponse:
    try:
        cv_result, quiz_result, flashcards_result = await asyncio.wait_for(
            asyncio.gather(
                generate_cv(payload.topic),
                generate_quiz(payload.topic),
                generate_flashcards(payload.topic),
            ),
            timeout=5.0,
        )
        return StudyPackResponse(
            cv=cv_result,
            quiz=quiz_result,
            flashcards=flashcards_result,
        )
    except asyncio.TimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail="La génération parallèle a dépassé le délai autorisé.",
        ) from exc
    except AIServiceError as exc:
        raise HTTPException(
            status_code=502,
            detail="Le service IA est temporairement indisponible.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Une erreur inattendue est survenue pendant la génération.",
        ) from exc