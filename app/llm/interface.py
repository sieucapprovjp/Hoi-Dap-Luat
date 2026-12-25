import abc
import hashlib
import json
import math
import random
from typing import Any
from pydantic import BaseModel
from app.core.config import settings


class LLMClient(abc.ABC):
    """Trừu tượng hóa LLM client phục vụ sinh JSON có kiểm soát."""

    @abc.abstractmethod
    async def complete_json(
        self,
        system: str,
        user: str,
        schema: dict[str, Any] | type[BaseModel] | None = None,
    ) -> dict[str, Any]:
        """Hoàn thành prompt và trả về dict JSON phù hợp với schema."""
        pass


class Embedder(abc.ABC):
    """Trừu tượng hóa Embedder client phục vụ tạo vector embedding."""

    @property
    @abc.abstractmethod
    def dimension(self) -> int:
        """Kích thước vector embedding."""
        pass

    @property
    @abc.abstractmethod
    def model_name(self) -> str:
        """Tên mô hình embedding."""
        pass

    @abc.abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Tạo embedding cho danh sách các chuỗi văn bản."""
        pass


class MockLLMClient(LLMClient):
    """Bản mock LLMClient với đầu ra xác định (deterministic) phục vụ test."""

    def __init__(self, default_response: dict[str, Any] | None = None):
        self._default_response = default_response
        self._canned_responses: dict[str, dict[str, Any]] = {}

    def set_canned_response(self, key_substring: str, response: dict[str, Any]) -> None:
        """Đặt phản hồi định sẵn khi prompt user chứa key_substring."""
        self._canned_responses[key_substring] = response

    async def complete_json(
        self,
        system: str,
        user: str,
        schema: dict[str, Any] | type[BaseModel] | None = None,
    ) -> dict[str, Any]:
        for k, v in self._canned_responses.items():
            if k in user:
                return v

        if self._default_response is not None:
            return self._default_response

        # Đầu ra tất định dựa trên hash nội dung câu hỏi
        user_hash = hashlib.sha256(user.encode("utf-8")).hexdigest()[:8]
        return {
            "answer": f"Mock trả lời tất định cho yêu cầu: {user[:40]}... (hash: {user_hash})",
            "citations": [],
            "insufficient": False,
        }


class MockEmbedder(Embedder):
    """Bản mock Embedder với đầu ra xác định (deterministic) từ SHA256 của văn bản."""

    def __init__(self, dim: int = 384, model_name: str = "mock-embedder-v1"):
        self._dim = dim
        self._model_name = model_name

    @property
    def dimension(self) -> int:
        return self._dim

    @property
    def model_name(self) -> str:
        return self._model_name

    async def embed(self, texts: list[str]) -> list[list[float]]:
        results: list[list[float]] = []
        for text in texts:
            # Tạo seed ổn định từ hash của text
            seed_int = int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:16], 16)
            rng = random.Random(seed_int)
            vec = [rng.gauss(0.0, 1.0) for _ in range(self._dim)]
            # Chuẩn hóa vector đơn vị (L2 norm)
            norm = math.sqrt(sum(x * x for x in vec)) or 1.0
            results.append([round(x / norm, 6) for x in vec])
        return results


def get_llm_client() -> LLMClient:
    """Factory lấy LLM client theo cấu hình (mock | gemini | anthropic)."""
    if settings.LLM_PROVIDER == "mock":
        return MockLLMClient()
    from app.llm.providers import AnthropicLLMClient, GeminiLLMClient

    if settings.LLM_PROVIDER == "gemini":
        return GeminiLLMClient()
    return AnthropicLLMClient()


def get_embedder() -> Embedder:
    """Factory lấy Embedder theo cấu hình (mock | gemini).

    Anthropic không có embeddings API riêng nên EMBED_PROVIDER=anthropic bị
    từ chối rõ ràng tại factory thay vì âm thầm trả vector giả.
    """
    if settings.EMBED_PROVIDER == "mock":
        return MockEmbedder(dim=settings.EMBED_DIM)
    if settings.EMBED_PROVIDER == "gemini":
        from app.llm.providers import GeminiEmbedder

        return GeminiEmbedder()
    raise RuntimeError(
        "EMBED_PROVIDER=anthropic không khả dụng: Anthropic không cung cấp "
        "embeddings API. Hãy dùng EMBED_PROVIDER=gemini (đặt EMBED_DIM khớp "
        "model) hoặc mock khi test."
    )
