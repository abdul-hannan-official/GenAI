"""Modular AI provider layer supporting real text and image generation APIs.

Switching providers only requires updating environment variables in `.env`
(e.g., TEXT_PROVIDER=gemini|openai, IMAGE_PROVIDER=gemini_imagen|openai|huggingface|stability).
No mock or placeholder outputs are ever returned.
"""

from __future__ import annotations

import asyncio
import base64
import random
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from app.config import Settings


class AIProviderError(Exception):
    """Base exception for AI provider errors with HTTP status metadata."""

    def __init__(self, message: str, status_code: int = 502, error_code: str = "provider_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class ProviderConfigError(AIProviderError):
    """Raised when an AI provider API key or model configuration is missing."""

    def __init__(self, message: str):
        super().__init__(message, status_code=503, error_code="provider_not_configured")


class ProviderRateLimitError(AIProviderError):
    """Raised when an upstream AI provider rate-limits the request."""

    def __init__(self, message: str):
        super().__init__(message, status_code=429, error_code="rate_limited")


class ProviderTimeoutError(AIProviderError):
    """Raised when an upstream AI provider exceeds the configured timeout."""

    def __init__(self, message: str):
        super().__init__(message, status_code=504, error_code="provider_timeout")


class ProviderAPIError(AIProviderError):
    """Raised when an upstream AI provider returns an unexpected error."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message, status_code=status_code, error_code="upstream_api_error")


@dataclass
class TextGenerationResult:
    """Normalized response from any text-generation provider."""

    text: str
    provider: str
    model: str


@dataclass
class GeneratedImageData:
    """Raw validated image payload returned by an image-generation provider."""

    data: bytes
    mime_type: str = "image/png"
    revised_prompt: str | None = None


@dataclass
class ImageGenerationResult:
    """Normalized response from any image-generation provider."""

    images: list[GeneratedImageData]
    provider: str
    model: str


def _extract_error_message(response: httpx.Response) -> str:
    """Extract a concise, human-readable error message from a JSON or text response."""
    try:
        payload = response.json()
        if isinstance(payload, dict):
            err = payload.get("error")
            if isinstance(err, dict):
                msg = err.get("message") or err.get("status")
                if msg:
                    return str(msg)
            elif isinstance(err, str):
                return err
            if "message" in payload:
                return str(payload["message"])
            if "errors" in payload and isinstance(payload["errors"], list) and payload["errors"]:
                return str(payload["errors"][0])
    except Exception:
        pass
    snippet = response.text.strip()[:300]
    return snippet or f"HTTP {response.status_code}"


def _raise_for_provider_status(response: httpx.Response, provider_label: str) -> None:
    """Translate upstream HTTP errors into meaningful AIProviderError subclasses."""
    if response.is_success:
        return
    detail = _extract_error_message(response)
    if response.status_code == 429:
        raise ProviderRateLimitError(
            f"{provider_label} rate limit reached. Please wait a moment and try again. ({detail})"
        )
    if response.status_code in (401, 403):
        raise ProviderConfigError(
            f"{provider_label} authentication failed. Verify your API key and permissions in .env. ({detail})"
        )
    if response.status_code == 400:
        raise ProviderAPIError(
            f"{provider_label} rejected the request parameters: {detail}",
            status_code=400,
        )
    raise ProviderAPIError(
        f"{provider_label} returned HTTP {response.status_code}: {detail}",
        status_code=502,
    )


# ---------------------------------------------------------------------------
# Text Generation Providers
# ---------------------------------------------------------------------------


class TextProvider(ABC):
    """Abstract interface for LLM text-generation providers."""

    provider_name: str

    @abstractmethod
    async def generate_text(
        self,
        *,
        prompt: str,
        system_instruction: str,
        temperature: float,
        max_tokens: int,
    ) -> TextGenerationResult:
        """Generate text from a real LLM API."""


class GeminiTextProvider(TextProvider):
    """Google Gemini text-generation provider via the Generative Language REST API."""

    provider_name = "gemini"

    def __init__(self, api_key: str, model: str, timeout: int = 90):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def generate_text(
        self,
        *,
        prompt: str,
        system_instruction: str,
        temperature: float,
        max_tokens: int,
    ) -> TextGenerationResult:
        if not self.api_key:
            raise ProviderConfigError(
                "Google Gemini API key is not configured. Add GEMINI_API_KEY to your .env file "
                "and restart the backend server."
            )

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        payload: dict[str, Any] = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"Google Gemini timed out after {self.timeout}s. Try a shorter prompt or retry."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderAPIError(f"Network error contacting Google Gemini: {exc}") from exc

        _raise_for_provider_status(response, "Google Gemini")
        data = response.json()

        candidates = data.get("candidates") or []
        if not candidates:
            block_reason = (data.get("promptFeedback") or {}).get("blockReason")
            if block_reason:
                raise ProviderAPIError(
                    f"Google Gemini blocked this prompt (reason: {block_reason}).",
                    status_code=400,
                )
            raise ProviderAPIError("Google Gemini returned no text candidates.")

        parts = (candidates[0].get("content") or {}).get("parts") or []
        text_chunks = [part.get("text", "") for part in parts if isinstance(part, dict) and part.get("text")]
        generated_text = "\n".join(text_chunks).strip()
        if not generated_text:
            raise ProviderAPIError("Google Gemini returned an empty response.")

        return TextGenerationResult(
            text=generated_text,
            provider=self.provider_name,
            model=self.model,
        )


class OpenAITextProvider(TextProvider):
    """OpenAI (and OpenAI-compatible) chat completions text provider."""

    provider_name = "openai"

    def __init__(self, api_key: str, model: str, base_url: str, timeout: int = 90):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def generate_text(
        self,
        *,
        prompt: str,
        system_instruction: str,
        temperature: float,
        max_tokens: int,
    ) -> TextGenerationResult:
        if not self.api_key:
            raise ProviderConfigError(
                "OpenAI API key is not configured. Add OPENAI_API_KEY to your .env file "
                "and restart the backend server."
            )

        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"OpenAI timed out after {self.timeout}s. Please try again."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderAPIError(f"Network error contacting OpenAI: {exc}") from exc

        _raise_for_provider_status(response, "OpenAI")
        data = response.json()
        choices = data.get("choices") or []
        if not choices:
            raise ProviderAPIError("OpenAI returned no completion choices.")

        content = (choices[0].get("message") or {}).get("content", "").strip()
        if not content:
            raise ProviderAPIError("OpenAI returned an empty text completion.")

        return TextGenerationResult(
            text=content,
            provider=self.provider_name,
            model=self.model,
        )


class OpenRouterTextProvider(TextProvider):
    """OpenRouter Chat Completions provider (e.g., openrouter/free or hosted LLMs)."""

    provider_name = "openrouter"

    def __init__(
        self,
        api_key: str | None,
        model: str = "openrouter/free",
        base_url: str = "https://openrouter.ai/api/v1",
        timeout: int = 90,
    ):
        self.api_key = (api_key or "").strip()
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def generate_text(
        self,
        *,
        prompt: str,
        system_instruction: str,
        temperature: float,
        max_tokens: int,
    ) -> TextGenerationResult:
        if not self.api_key:
            raise ProviderConfigError(
                "OpenRouter API key is not configured. Add OPENROUTER_API_KEY to your .env file "
                "and restart the backend server."
            )

        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://127.0.0.1:8000",
            "X-Title": "Generative AI Studio",
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"OpenRouter timed out after {self.timeout}s. Try again or switch to another model."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderAPIError(f"Network error contacting OpenRouter: {exc}") from exc

        _raise_for_provider_status(response, "OpenRouter")
        data = response.json()
        choices = data.get("choices") or []
        if not choices:
            raise ProviderAPIError("OpenRouter returned no completion choices.")

        raw_content = (choices[0].get("message") or {}).get("content", "")
        if isinstance(raw_content, list):
            parts = [
                part.get("text", "")
                for part in raw_content
                if isinstance(part, dict) and part.get("text")
            ]
            content = "\n".join(parts).strip()
        else:
            content = str(raw_content or "").strip()

        if not content:
            raise ProviderAPIError("OpenRouter returned an empty text completion.")

        resolved_model = str(data.get("model") or self.model)
        return TextGenerationResult(
            text=content,
            provider=self.provider_name,
            model=resolved_model,
        )


# ---------------------------------------------------------------------------
# Image Generation Providers
# ---------------------------------------------------------------------------


class ImageProvider(ABC):
    """Abstract interface for AI image-generation providers."""

    provider_name: str

    @abstractmethod
    async def generate_images(
        self,
        *,
        prompt: str,
        aspect_ratio: str,
        dimensions: str,
        quality: str,
        num_images: int,
    ) -> ImageGenerationResult:
        """Generate one or more real images from an AI image-generation API."""


class GeminiImageProvider(ImageProvider):
    """Google Imagen & Gemini Native Image Generation provider.

    Automatically routes to:
    - `:predict` for Imagen models (e.g., `imagen-3.0-generate-002`, `imagen-4.0-generate-001`)
    - `:generateContent` with `responseModalities: ["IMAGE", "TEXT"]` for Gemini image models
      (e.g., `gemini-2.0-flash-exp-image-generation`, `gemini-2.5-flash-image`).
    """

    provider_name = "gemini_imagen"

    def __init__(self, api_key: str, model: str, timeout: int = 90):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def generate_images(
        self,
        *,
        prompt: str,
        aspect_ratio: str,
        dimensions: str,
        quality: str,
        num_images: int,
    ) -> ImageGenerationResult:
        if not self.api_key:
            raise ProviderConfigError(
                "Image generation API is not configured. Set GEMINI_API_KEY in your .env file "
                "(or switch IMAGE_PROVIDER to openai, huggingface, or stability with its API key) "
                "and restart the backend server."
            )

        if self.model.lower().startswith("imagen"):
            return await self._generate_with_imagen(
                prompt=prompt,
                aspect_ratio=aspect_ratio,
                quality=quality,
                num_images=num_images,
            )
        return await self._generate_with_gemini_native(
            prompt=prompt,
            aspect_ratio=aspect_ratio,
            quality=quality,
            num_images=num_images,
        )

    async def _generate_with_imagen(
        self,
        *,
        prompt: str,
        aspect_ratio: str,
        quality: str,
        num_images: int,
    ) -> ImageGenerationResult:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:predict"
        enhanced_prompt = (
            f"{prompt}. Ultra-detailed, crisp high-resolution composition."
            if quality == "hd"
            else prompt
        )
        payload = {
            "instances": [{"prompt": enhanced_prompt}],
            "parameters": {
                "sampleCount": num_images,
                "aspectRatio": aspect_ratio,
                "outputOptions": {"mimeType": "image/png"},
            },
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"Google Imagen timed out after {self.timeout}s. Please try again."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderAPIError(f"Network error contacting Google Imagen: {exc}") from exc

        _raise_for_provider_status(response, "Google Imagen")
        data = response.json()

        predictions = data.get("predictions") or []
        images: list[GeneratedImageData] = []
        for pred in predictions:
            b64_data = pred.get("bytesBase64Encoded")
            if b64_data:
                images.append(
                    GeneratedImageData(
                        data=base64.b64decode(b64_data),
                        mime_type=pred.get("mimeType", "image/png"),
                    )
                )

        if not images:
            raise ProviderAPIError("Google Imagen did not return any image bytes.")

        return ImageGenerationResult(
            images=images,
            provider=self.provider_name,
            model=self.model,
        )

    async def _generate_with_gemini_native(
        self,
        *,
        prompt: str,
        aspect_ratio: str,
        quality: str,
        num_images: int,
    ) -> ImageGenerationResult:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }
        styled_prompt = (
            f"Generate an image matching this description: {prompt}. "
            f"Target aspect ratio: {aspect_ratio}. "
            f"Quality: {'high detail and crisp rendering' if quality == 'hd' else 'standard clean rendering'}."
        )
        images: list[GeneratedImageData] = []

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for _ in range(num_images):
                payload = {
                    "contents": [{"parts": [{"text": styled_prompt}]}],
                    "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
                }
                try:
                    response = await client.post(url, json=payload, headers=headers)
                except httpx.TimeoutException as exc:
                    raise ProviderTimeoutError(
                        f"Google Gemini Image timed out after {self.timeout}s."
                    ) from exc
                except httpx.HTTPError as exc:
                    raise ProviderAPIError(
                        f"Network error contacting Google Gemini Image: {exc}"
                    ) from exc

                _raise_for_provider_status(response, "Google Gemini Image")
                data = response.json()
                candidates = data.get("candidates") or []
                for candidate in candidates:
                    parts = (candidate.get("content") or {}).get("parts") or []
                    for part in parts:
                        inline = part.get("inlineData") or part.get("inline_data")
                        if inline and inline.get("data"):
                            images.append(
                                GeneratedImageData(
                                    data=base64.b64decode(inline["data"]),
                                    mime_type=inline.get("mimeType") or inline.get("mime_type") or "image/png",
                                )
                            )

        if not images:
            raise ProviderAPIError(
                f"Model '{self.model}' returned no image data. Ensure GEMINI_IMAGE_MODEL "
                "points to an image-capable model such as imagen-3.0-generate-002 or gemini-2.5-flash-image."
            )

        return ImageGenerationResult(
            images=images[:num_images],
            provider=self.provider_name,
            model=self.model,
        )


class OpenAIImageProvider(ImageProvider):
    """OpenAI Images API provider (DALL-E 3, GPT-Image-1, DALL-E 2)."""

    provider_name = "openai"

    def __init__(self, api_key: str, model: str, base_url: str, timeout: int = 90):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    @staticmethod
    def _map_size(aspect_ratio: str, dimensions: str, model: str) -> str:
        """Map requested aspect ratio / dimensions to valid OpenAI image sizes."""
        if model == "dall-e-2":
            return "512x512" if dimensions == "512x512" else "1024x1024"
        if aspect_ratio in ("16:9", "4:3") or dimensions in ("1280x720", "1792x1024", "1024x768"):
            return "1792x1024" if model == "dall-e-3" else "1536x1024"
        if aspect_ratio in ("9:16", "3:4") or dimensions in ("720x1280", "1024x1792"):
            return "1024x1792" if model == "dall-e-3" else "1024x1536"
        return "1024x1024"

    async def generate_images(
        self,
        *,
        prompt: str,
        aspect_ratio: str,
        dimensions: str,
        quality: str,
        num_images: int,
    ) -> ImageGenerationResult:
        if not self.api_key:
            raise ProviderConfigError(
                "OpenAI API key is not configured for image generation. Add OPENAI_API_KEY to .env "
                "and restart the backend server."
            )

        url = f"{self.base_url}/images/generations"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        size = self._map_size(aspect_ratio, dimensions, self.model)
        # DALL-E 3 only accepts n=1 per call, so loop when num_images > 1
        requests_needed = num_images if self.model == "dall-e-3" else 1
        per_call_n = 1 if self.model == "dall-e-3" else num_images

        images: list[GeneratedImageData] = []
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for _ in range(requests_needed):
                payload: dict[str, Any] = {
                    "model": self.model,
                    "prompt": prompt,
                    "n": per_call_n,
                    "size": size,
                }
                if self.model == "dall-e-3":
                    payload["quality"] = "hd" if quality == "hd" else "standard"
                    payload["response_format"] = "b64_json"
                elif self.model == "dall-e-2":
                    payload["response_format"] = "b64_json"

                try:
                    response = await client.post(url, json=payload, headers=headers)
                except httpx.TimeoutException as exc:
                    raise ProviderTimeoutError(
                        f"OpenAI Image API timed out after {self.timeout}s."
                    ) from exc
                except httpx.HTTPError as exc:
                    raise ProviderAPIError(f"Network error contacting OpenAI Image API: {exc}") from exc

                _raise_for_provider_status(response, "OpenAI Image")
                data = response.json()
                for item in data.get("data") or []:
                    b64 = item.get("b64_json")
                    if b64:
                        images.append(
                            GeneratedImageData(
                                data=base64.b64decode(b64),
                                mime_type="image/png",
                                revised_prompt=item.get("revised_prompt"),
                            )
                        )
                    elif item.get("url"):
                        img_resp = await client.get(item["url"])
                        if img_resp.is_success:
                            images.append(
                                GeneratedImageData(
                                    data=img_resp.content,
                                    mime_type=img_resp.headers.get("content-type", "image/png"),
                                    revised_prompt=item.get("revised_prompt"),
                                )
                            )

        if not images:
            raise ProviderAPIError("OpenAI Image API returned no image data.")

        return ImageGenerationResult(
            images=images[:num_images],
            provider=self.provider_name,
            model=self.model,
        )


class HuggingFaceImageProvider(ImageProvider):
    """Hugging Face Inference API image generation provider (e.g., FLUX / SDXL)."""

    provider_name = "huggingface"

    def __init__(self, api_key: str, model: str, timeout: int = 120):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    @staticmethod
    def _parse_dimensions(dimensions: str) -> tuple[int, int]:
        try:
            w_str, h_str = dimensions.lower().split("x")
            width = max(256, min(1536, int(w_str)))
            height = max(256, min(1536, int(h_str)))
            # Snap to multiples of 8 for diffusion pipelines
            return (width // 8) * 8, (height // 8) * 8
        except Exception:
            return 1024, 1024

    async def generate_images(
        self,
        *,
        prompt: str,
        aspect_ratio: str,
        dimensions: str,
        quality: str,
        num_images: int,
    ) -> ImageGenerationResult:
        if not self.api_key:
            raise ProviderConfigError(
                "Hugging Face API token is not configured. Add HUGGINGFACE_API_KEY to your .env "
                "file and restart the backend server."
            )

        url = f"https://router.huggingface.co/hf-inference/models/{self.model}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "image/png",
        }
        width, height = self._parse_dimensions(dimensions)
        images: list[GeneratedImageData] = []

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for idx in range(num_images):
                # Slight prompt variation hint only if multiple requested so seed differs naturally
                payload: dict[str, Any] = {
                    "inputs": prompt,
                    "parameters": {
                        "width": width,
                        "height": height,
                        "num_inference_steps": 30 if quality == "hd" else 20,
                        "seed": (idx + 1) * 104729 if num_images > 1 else None,
                    },
                }
                if payload["parameters"]["seed"] is None:
                    del payload["parameters"]["seed"]

                try:
                    response = await client.post(url, json=payload, headers=headers)
                except httpx.TimeoutException as exc:
                    raise ProviderTimeoutError(
                        f"Hugging Face timed out after {self.timeout}s. The model may be cold-starting."
                    ) from exc
                except httpx.HTTPError as exc:
                    raise ProviderAPIError(f"Network error contacting Hugging Face: {exc}") from exc

                _raise_for_provider_status(response, "Hugging Face")
                content_type = response.headers.get("content-type", "image/png")
                if not content_type.startswith("image/"):
                    raise ProviderAPIError(
                        f"Hugging Face returned non-image response ({content_type}): "
                        f"{response.text[:250]}"
                    )
                images.append(GeneratedImageData(data=response.content, mime_type=content_type))

        return ImageGenerationResult(
            images=images,
            provider=self.provider_name,
            model=self.model,
        )


class StabilityImageProvider(ImageProvider):
    """Stability AI REST API provider for image generation."""

    provider_name = "stability"

    def __init__(self, api_key: str, model: str = "core", timeout: int = 90):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def generate_images(
        self,
        *,
        prompt: str,
        aspect_ratio: str,
        dimensions: str,
        quality: str,
        num_images: int,
    ) -> ImageGenerationResult:
        if not self.api_key:
            raise ProviderConfigError(
                "Stability AI API key is not configured. Add STABILITY_API_KEY to your .env "
                "file and restart the backend server."
            )

        url = f"https://api.stability.ai/v2beta/stable-image/generate/{self.model}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "image/*",
        }
        images: list[GeneratedImageData] = []

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for _ in range(num_images):
                form_data = {
                    "prompt": prompt,
                    "aspect_ratio": aspect_ratio,
                    "output_format": "png",
                }
                try:
                    # Stability v2beta expects multipart/form-data
                    response = await client.post(
                        url,
                        headers=headers,
                        files={"none": ("", b"")},
                        data=form_data,
                    )
                except httpx.TimeoutException as exc:
                    raise ProviderTimeoutError(
                        f"Stability AI timed out after {self.timeout}s."
                    ) from exc
                except httpx.HTTPError as exc:
                    raise ProviderAPIError(f"Network error contacting Stability AI: {exc}") from exc

                _raise_for_provider_status(response, "Stability AI")
                images.append(
                    GeneratedImageData(
                        data=response.content,
                        mime_type=response.headers.get("content-type", "image/png"),
                    )
                )

        return ImageGenerationResult(
            images=images,
            provider=self.provider_name,
            model=f"stable-image-{self.model}",
        )


class PollinationsImageProvider(ImageProvider):
    """Free, keyless AI image-generation provider powered by Pollinations.ai."""

    provider_name = "pollinations"

    _ASPECT_FALLBACK: dict[str, tuple[int, int]] = {
        "1:1": (768, 768),
        "16:9": (1024, 576),
        "9:16": (576, 1024),
        "4:3": (896, 672),
        "3:4": (672, 896),
    }

    _PREFIX_RE = re.compile(
        r"^(?:please\s+)?(?:generate|create|make|draw|render|produce|show(?:\s+me)?)\s+"
        r"(?:an?\s+)?(?:image|picture|photo|illustration|artwork|drawing)\s+(?:of\s+)?",
        re.IGNORECASE,
    )

    def __init__(self, model: str = "flux", api_key: str = "", timeout: int = 90):
        self.model = model or "flux"
        self.api_key = api_key.strip()
        self.timeout = timeout

    def _resolve_dimensions(self, dimensions: str, aspect_ratio: str) -> tuple[int, int]:
        try:
            w_str, h_str = dimensions.lower().split("x")
            width = max(256, min(1536, int(w_str)))
            height = max(256, min(1536, int(h_str)))
            return (width // 8) * 8, (height // 8) * 8
        except Exception:
            return self._ASPECT_FALLBACK.get(aspect_ratio, (768, 768))

    @classmethod
    def _clean_prompt(cls, prompt: str) -> str:
        cleaned = cls._PREFIX_RE.sub("", prompt.strip()).strip()
        return cleaned if len(cleaned) >= 3 else prompt.strip()

    @staticmethod
    def _parse_retry_seconds(message: str) -> int | None:
        match = re.search(r"retry\s+after\s+(\d+)\s*s", message, re.IGNORECASE)
        return int(match.group(1)) if match else None

    async def generate_images(
        self,
        *,
        prompt: str,
        aspect_ratio: str,
        dimensions: str,
        quality: str,
        num_images: int,
    ) -> ImageGenerationResult:
        width, height = self._resolve_dimensions(dimensions, aspect_ratio)
        cleaned_prompt = self._clean_prompt(prompt)
        encoded_prompt = quote(cleaned_prompt, safe="")
        base_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}"

        headers: dict[str, str] = {"Accept": "image/*"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        images: list[GeneratedImageData] = []
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            for _ in range(num_images):
                params: dict[str, Any] = {
                    "width": width,
                    "height": height,
                    "model": self.model,
                    "nologo": "true",
                    "enhance": "true",
                    "seed": random.randint(1, 2_147_483_647),
                }

                response = None
                for attempt in range(2):
                    try:
                        response = await client.get(base_url, params=params, headers=headers)
                    except httpx.TimeoutException as exc:
                        if images:
                            break
                        raise ProviderTimeoutError(
                            f"Pollinations timed out after {self.timeout}s. Please try again."
                        ) from exc
                    except httpx.HTTPError as exc:
                        if images:
                            break
                        raise ProviderAPIError(f"Network error contacting Pollinations: {exc}") from exc

                    if response.status_code in (402, 429):
                        detail = _extract_error_message(response)
                        wait_s = self._parse_retry_seconds(detail)
                        # Auto-wait briefly if the cooldown is nearly finished
                        if attempt == 0 and wait_s is not None and 1 <= wait_s <= 15:
                            await asyncio.sleep(wait_s + 1)
                            continue
                        # If we already got at least one image in a multi-image batch, return it cleanly
                        if images:
                            response = None
                            break
                        cooldown_note = (
                            f"Please wait {wait_s}s and click Retry."
                            if wait_s
                            else "Please wait ~45s and click Retry."
                        )
                        raise ProviderRateLimitError(
                            f"Free image tier rate limit (1 image / 45s). {cooldown_note}"
                        )
                    break

                if response is None:
                    break

                _raise_for_provider_status(response, "Pollinations")
                content_type = response.headers.get("content-type", "image/jpeg")
                if not content_type.startswith("image/"):
                    raise ProviderAPIError(
                        f"Pollinations returned non-image response ({content_type}): "
                        f"{response.text[:250]}"
                    )
                images.append(
                    GeneratedImageData(
                        data=response.content,
                        mime_type=content_type,
                        revised_prompt=cleaned_prompt if cleaned_prompt != prompt.strip() else None,
                    )
                )

        if not images:
            raise ProviderAPIError("Pollinations did not return any image data.")

        return ImageGenerationResult(
            images=images,
            provider=self.provider_name,
            model=self.model,
        )


# ---------------------------------------------------------------------------
# Provider Factories
# ---------------------------------------------------------------------------


def get_text_provider(config: Settings) -> TextProvider:
    """Instantiate the configured text-generation provider."""
    provider = config.text_provider.lower()
    if provider == "gemini":
        return GeminiTextProvider(
            api_key=config.gemini_api_key if config.text_provider_configured else "",
            model=config.gemini_text_model,
            timeout=config.request_timeout_seconds,
        )
    if provider == "openrouter":
        return OpenRouterTextProvider(
            api_key=config.openrouter_api_key if config.text_provider_configured else "",
            model=config.openrouter_text_model,
            base_url=config.openrouter_base_url,
            timeout=config.request_timeout_seconds,
        )
    if provider == "openai":
        return OpenAITextProvider(
            api_key=config.openai_api_key if config.text_provider_configured else "",
            model=config.openai_text_model,
            base_url=config.openai_base_url,
            timeout=config.request_timeout_seconds,
        )
    raise ProviderConfigError(
        f"Unsupported TEXT_PROVIDER '{config.text_provider}'. Use 'gemini', 'openrouter', or 'openai'."
    )


def get_image_provider(config: Settings) -> ImageProvider:
    """Instantiate the configured image-generation provider."""
    provider = config.image_provider.lower()
    if provider == "pollinations":
        return PollinationsImageProvider(
            model=config.pollinations_image_model,
            api_key=config.pollinations_api_key,
            timeout=max(config.request_timeout_seconds, 90),
        )
    if provider in ("gemini", "gemini_imagen", "imagen"):
        return GeminiImageProvider(
            api_key=config.gemini_api_key if config.image_provider_configured else "",
            model=config.gemini_image_model,
            timeout=config.request_timeout_seconds,
        )
    if provider == "openai":
        return OpenAIImageProvider(
            api_key=config.openai_api_key if config.image_provider_configured else "",
            model=config.openai_image_model,
            base_url=config.openai_base_url,
            timeout=config.request_timeout_seconds,
        )
    if provider == "huggingface":
        return HuggingFaceImageProvider(
            api_key=config.huggingface_api_key if config.image_provider_configured else "",
            model=config.huggingface_image_model,
            timeout=max(config.request_timeout_seconds, 120),
        )
    if provider == "stability":
        return StabilityImageProvider(
            api_key=config.stability_api_key if config.image_provider_configured else "",
            model=config.stability_image_model,
            timeout=config.request_timeout_seconds,
        )
    raise ProviderConfigError(
        f"Unsupported IMAGE_PROVIDER '{config.image_provider}'. "
        "Use 'pollinations', 'gemini_imagen', 'openai', 'huggingface', or 'stability'."
    )


def env_var_hint_for_provider(provider_name: str) -> str:
    """Return the environment variable name required for a provider."""
    mapping = {
        "pollinations": "None (Free)",
        "gemini": "GEMINI_API_KEY",
        "gemini_imagen": "GEMINI_API_KEY",
        "imagen": "GEMINI_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "openai": "OPENAI_API_KEY",
        "huggingface": "HUGGINGFACE_API_KEY",
        "stability": "STABILITY_API_KEY",
    }
    return mapping.get(provider_name.lower(), "GEMINI_API_KEY")
