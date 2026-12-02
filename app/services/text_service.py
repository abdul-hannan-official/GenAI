"""Text generation service: prompt engineering, provider dispatch, and DB persistence."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.config import Settings, settings
from app.models.generation import Generation
from app.schemas.generation import GenerationItem, TextGenerateRequest
from app.services.ai_providers import TextProvider, get_text_provider

CATEGORY_INSTRUCTIONS: dict[str, str] = {
    "Story Writing": (
        "You are an imaginative fiction author. Craft an engaging, vivid, well-structured story "
        "with clear narrative pacing, evocative imagery, and a satisfying arc."
    ),
    "Email Writing": (
        "You are an expert business and personal communicator. Write a clear, well-formatted email "
        "including an appropriate Subject line, greeting, concise body, and sign-off."
    ),
    "Paragraph Generation": (
        "You are a skilled writer. Compose a cohesive, articulate, and well-structured paragraph "
        "(or short set of paragraphs) with a strong topic sentence and clear supporting details."
    ),
    "Question Answering": (
        "You are a knowledgeable, accurate AI educator. Answer the user's question clearly, "
        "directly, and accurately, breaking down complex ideas into easy-to-follow explanations."
    ),
    "Text Summarization": (
        "You are an expert editor. Summarize the provided text accurately, highlighting the key "
        "points and main takeaways concisely without inventing facts."
    ),
    "Blog Writing": (
        "You are an experienced blog author. Write an engaging, well-structured blog article with "
        "a compelling title, clear subheadings, and practical insights."
    ),
    "Creative Writing": (
        "You are a versatile creative writer. Produce expressive, original writing with rich voice, "
        "creativity, and strong stylistic craft."
    ),
    "General AI Assistant": (
        "You are a helpful, clear, and reliable AI assistant inside Generative AI Studio. "
        "Provide thorough, well-organized, and directly useful responses."
    ),
}


def serialize_generation(record: Generation) -> GenerationItem:
    """Convert a SQLAlchemy Generation ORM instance into a Pydantic GenerationItem."""
    parameters: dict[str, Any] = {}
    if record.parameters_json:
        try:
            parsed = json.loads(record.parameters_json)
            if isinstance(parsed, dict):
                parameters = parsed
        except json.JSONDecodeError:
            parameters = {}

    image_url: str | None = None
    download_url: str | None = None
    if record.generation_type == "image" and record.image_path:
        filename = record.image_path.split("/")[-1]
        image_url = f"/api/images/{filename}"
        download_url = f"/api/images/{filename}?download=1"

    return GenerationItem(
        id=record.id,
        generation_type=record.generation_type,  # type: ignore[arg-type]
        prompt=record.prompt,
        content=record.content,
        image_path=record.image_path,
        image_url=image_url,
        download_url=download_url,
        provider=record.provider,
        model_name=record.model_name,
        parameters=parameters,
        created_at=record.created_at,
    )


def build_system_instruction(category: str, tone: str, language: str) -> str:
    """Combine category guidance with requested tone and output language."""
    base = CATEGORY_INSTRUCTIONS.get(category, CATEGORY_INSTRUCTIONS["General AI Assistant"])
    return (
        f"{base}\n\n"
        f"Style requirements:\n"
        f"- Category: {category}\n"
        f"- Tone: {tone}\n"
        f"- Output Language: {language}\n"
        f"- Respond directly with the requested content without unnecessary meta-commentary."
    )


async def generate_and_store_text(
    request: TextGenerateRequest,
    db: Session,
    *,
    config: Settings = settings,
    provider_override: TextProvider | None = None,
) -> GenerationItem:
    """Invoke the configured LLM provider and persist the result in SQLite."""
    provider = provider_override or get_text_provider(config)
    system_instruction = build_system_instruction(
        category=request.category,
        tone=request.tone,
        language=request.language,
    )

    result = await provider.generate_text(
        prompt=request.prompt,
        system_instruction=system_instruction,
        temperature=request.temperature,
        max_tokens=request.max_tokens,
    )

    params = {
        "category": request.category,
        "tone": request.tone,
        "language": request.language,
        "temperature": request.temperature,
        "max_tokens": request.max_tokens,
    }

    record = Generation(
        generation_type="text",
        prompt=request.prompt,
        content=result.text,
        image_path=None,
        provider=result.provider,
        model_name=result.model,
        parameters_json=json.dumps(params),
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    return serialize_generation(record)
