"""Bản cài đặt LLM/Embedder thật: Gemini và Anthropic (chọn bằng biến môi trường).

Nguyên tắc giữ nguyên từ PROMPT GỐC: LLM chỉ sinh giải thích theo JSON schema,
không tự quyết định nghĩa vụ; lỗi mạng/HTTP/JSON đều ném RuntimeError rõ ràng
để tầng trên từ chối trả lời thay vì bịa nội dung. Không có API key thật trong
repo: key đọc từ LLM_API_KEY / EMBED_API_KEY qua `app.core.config.settings`.

`transport` (httpx) cho phép test bằng MockTransport mà không gọi API thật.
"""

import asyncio
import json
from typing import Any

import httpx
from pydantic import BaseModel

from app.core.config import settings
from app.llm.interface import Embedder, LLMClient

_RETRYABLE_STATUS = {429, 500, 502, 503, 504}
_ANTHROPIC_VERSION = "2023-06-01"
_GEMINI_SCHEMA_KEYS = {
    "type",
    "properties",
    "items",
    "required",
    "enum",
    "description",
    "format",
    "allOf",
    "anyOf",
}


def _resolve_schema(
    schema: dict[str, Any] | type[BaseModel] | None,
) -> tuple[dict[str, Any] | None, type[BaseModel] | None]:
    if schema is None:
        return None, None
    if isinstance(schema, type) and issubclass(schema, BaseModel):
        return schema.model_json_schema(), schema
    return dict(schema), None


def _sanitize_gemini_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Giữ lại phần JSON Schema mà Gemini chấp nhận (bỏ title/$defs/...)."""
    cleaned: dict[str, Any] = {}
    for key, value in schema.items():
        if key not in _GEMINI_SCHEMA_KEYS:
            continue
        if key == "properties" and isinstance(value, dict):
            cleaned[key] = {
                prop: _sanitize_gemini_schema(sub) if isinstance(sub, dict) else sub
                for prop, sub in value.items()
            }
        elif key == "items" and isinstance(value, dict):
            cleaned[key] = _sanitize_gemini_schema(value)
        elif key in ("allOf", "anyOf") and isinstance(value, list):
            cleaned[key] = [
                _sanitize_gemini_schema(sub) if isinstance(sub, dict) else sub for sub in value
            ]
        else:
            cleaned[key] = value
    return cleaned


def _extract_json(text: str) -> dict[str, Any]:
    """Tách JSON khỏi văn bản LLM (kể cả khi bị bọc trong code fence)."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.lower().startswith("json"):
            stripped = stripped[4:].strip()
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        start, end = stripped.find("{"), stripped.rfind("}")
        if start == -1 or end <= start:
            raise RuntimeError("LLM không trả về JSON hợp lệ.") from None
        parsed = json.loads(stripped[start : end + 1])
    if not isinstance(parsed, dict):
        raise RuntimeError("LLM không trả về JSON object.")
    return parsed


def _validate(parsed: dict[str, Any], model_cls: type[BaseModel] | None) -> dict[str, Any]:
    if model_cls is None:
        return parsed
    try:
        return model_cls.model_validate(parsed).model_dump()
    except Exception as exc:
        raise RuntimeError(f"JSON của LLM không khớp schema yêu cầu: {exc}") from exc


class _HttpJsonClient:
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None, timeout: float, attempts: int):
        self._transport = transport
        self._timeout = timeout
        self._attempts = max(1, attempts)

    async def _post_json(self, url: str, headers: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(1, self._attempts + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout, transport=self._transport
                ) as client:
                    response = await client.post(url, headers=headers, json=payload)
            except httpx.TransportError as exc:
                last_error = exc
            else:
                if response.status_code < 400:
                    data = response.json()
                    if not isinstance(data, dict):
                        raise RuntimeError("API trả về JSON không phải object.")
                    return data
                if response.status_code not in _RETRYABLE_STATUS or attempt == self._attempts:
                    raise RuntimeError(
                        f"API lỗi HTTP {response.status_code}: {response.text[:300]}"
                    )
                last_error = RuntimeError(f"HTTP {response.status_code}")
            if attempt < self._attempts:
                await asyncio.sleep(0.2 * attempt)
        raise RuntimeError(f"Gọi API thất bại sau {self._attempts} lần thử: {last_error}")


class GeminiLLMClient(_HttpJsonClient, LLMClient):
    """Gemini generateContent với responseMimeType JSON + responseSchema."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float | None = None,
        temperature: float | None = None,
        attempts: int = 2,
    ):
        super().__init__(
            transport=transport,
            timeout=timeout if timeout is not None else settings.LLM_TIMEOUT_SECONDS,
            attempts=attempts,
        )
        self._api_key = api_key if api_key is not None else settings.LLM_API_KEY
        self._model = model or settings.GEMINI_MODEL
        self._base_url = (base_url or settings.GEMINI_API_BASE_URL).rstrip("/")
        self._temperature = settings.LLM_TEMPERATURE if temperature is None else temperature

    async def complete_json(
        self,
        system: str,
        user: str,
        schema: dict[str, Any] | type[BaseModel] | None = None,
    ) -> dict[str, Any]:
        if not self._api_key:
            raise RuntimeError("Thiếu LLM_API_KEY cho Gemini (đặt qua biến môi trường).")
        schema_dict, model_cls = _resolve_schema(schema)
        generation_config: dict[str, Any] = {
            "temperature": self._temperature,
            "responseMimeType": "application/json",
        }
        if schema_dict is not None:
            generation_config["responseSchema"] = _sanitize_gemini_schema(schema_dict)
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": generation_config,
        }
        data = await self._post_json(
            f"{self._base_url}/models/{self._model}:generateContent",
            headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
            payload=payload,
        )
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(part.get("text", "") for part in parts)
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("Phản hồi Gemini thiếu candidates/content hợp lệ.") from exc
        return _validate(_extract_json(text), model_cls)


class AnthropicLLMClient(_HttpJsonClient, LLMClient):
    """Anthropic Messages API; schema được đưa vào system prompt và ép bằng validate."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float | None = None,
        temperature: float | None = None,
        attempts: int = 2,
        max_tokens: int = 4096,
    ):
        super().__init__(
            transport=transport,
            timeout=timeout if timeout is not None else settings.LLM_TIMEOUT_SECONDS,
            attempts=attempts,
        )
        self._api_key = api_key if api_key is not None else settings.LLM_API_KEY
        self._model = model or settings.ANTHROPIC_MODEL
        self._base_url = (base_url or settings.ANTHROPIC_API_BASE_URL).rstrip("/")
        self._temperature = settings.LLM_TEMPERATURE if temperature is None else temperature
        self._max_tokens = max_tokens

    async def complete_json(
        self,
        system: str,
        user: str,
        schema: dict[str, Any] | type[BaseModel] | None = None,
    ) -> dict[str, Any]:
        if not self._api_key:
            raise RuntimeError("Thiếu LLM_API_KEY cho Anthropic (đặt qua biến môi trường).")
        schema_dict, model_cls = _resolve_schema(schema)
        effective_system = system
        if schema_dict is not None:
            effective_system += (
                "\nTrả về duy nhất một JSON object theo đúng schema sau, không thêm "
                f"văn bản ngoài JSON:\n{json.dumps(schema_dict, ensure_ascii=False)}"
            )
        payload = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "temperature": self._temperature,
            "system": effective_system,
            "messages": [{"role": "user", "content": user}],
        }
        data = await self._post_json(
            f"{self._base_url}/v1/messages",
            headers={
                "x-api-key": self._api_key,
                "anthropic-version": _ANTHROPIC_VERSION,
                "Content-Type": "application/json",
            },
            payload=payload,
        )
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise RuntimeError("Phản hồi Anthropic thiếu content hợp lệ.")
        text = "".join(
            str(block.get("text", "")) for block in blocks if isinstance(block, dict)
        )
        return _validate(_extract_json(text), model_cls)


class GeminiEmbedder(_HttpJsonClient, Embedder):
    """Gemini batchEmbedContents. EMBED_DIM phải khớp số chiều model trả về."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        dim: int | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float | None = None,
        attempts: int = 2,
    ):
        super().__init__(
            transport=transport,
            timeout=timeout if timeout is not None else settings.LLM_TIMEOUT_SECONDS,
            attempts=attempts,
        )
        self._api_key = (
            api_key
            if api_key is not None
            else (settings.EMBED_API_KEY or settings.LLM_API_KEY)
        )
        self._model = model or settings.GEMINI_EMBED_MODEL
        self._base_url = (base_url or settings.GEMINI_API_BASE_URL).rstrip("/")
        self._dim = dim if dim is not None else settings.EMBED_DIM

    @property
    def dimension(self) -> int:
        return self._dim

    @property
    def model_name(self) -> str:
        return self._model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self._api_key:
            raise RuntimeError(
                "Thiếu EMBED_API_KEY/LLM_API_KEY cho Gemini Embedder (đặt qua biến môi trường)."
            )
        # gemini-embedding-001/2 xuất mặc định 3072 chiều và cắt bằng
        # outputDimensionality (khuyến nghị 768/1536/3072); bản cắt phải chuẩn hoá
        # lại về vector đơn vị (tài liệu embeddings của Gemini). Model cũ
        # text-embedding-004 không nhận tham số này nên chỉ gửi khi phù hợp.
        send_dim = self._model.startswith("gemini-embedding")
        payload = {
            "requests": [
                {
                    "model": f"models/{self._model}",
                    "content": {"parts": [{"text": text}]},
                    **({"outputDimensionality": self._dim} if send_dim else {}),
                }
                for text in texts
            ]
        }
        data = await self._post_json(
            f"{self._base_url}/models/{self._model}:batchEmbedContents",
            headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
            payload=payload,
        )
        embeddings = data.get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise RuntimeError("Phản hồi Gemini Embedder thiếu embeddings hoặc lệch số lượng.")
        vectors: list[list[float]] = []
        for item in embeddings:
            values = item.get("values") if isinstance(item, dict) else None
            if not isinstance(values, list) or len(values) != self._dim:
                raise RuntimeError(
                    f"Gemini trả vector {len(values) if isinstance(values, list) else 'không hợp lệ'} "
                    f"chiều, EMBED_DIM đang cấu hình {self._dim}; hãy khớp EMBED_DIM với model."
                )
            vector = [float(v) for v in values]
            norm = sum(v * v for v in vector) ** 0.5
            if norm > 0:
                vector = [v / norm for v in vector]
            vectors.append(vector)
        return vectors
