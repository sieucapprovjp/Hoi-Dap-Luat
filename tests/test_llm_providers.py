"""Test provider LLM/Embedder thật bằng httpx.MockTransport — không gọi API thật."""

import json

import httpx
import pytest
from pydantic import BaseModel

from app.core.config import settings
from app.llm.interface import get_embedder, get_llm_client
from app.llm.providers import AnthropicLLMClient, GeminiEmbedder, GeminiLLMClient


class AnswerSchema(BaseModel):
    answer: str
    insufficient: bool


def _transport(handler):
    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_gemini_complete_json_parses_response():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["api_key_header"] = request.headers.get("x-goog-api-key")
        seen["body"] = json.loads(request.content)
        payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": '{"answer": "Theo quy định hiện hành, được miễn.", "insufficient": false}'}
                        ]
                    }
                }
            ]
        }
        return httpx.Response(200, json=payload)

    client = GeminiLLMClient(api_key="test-key", transport=_transport(handler))
    result = await client.complete_json("system", "user", schema={"type": "object"})

    assert result["answer"] == "Theo quy định hiện hành, được miễn."
    assert seen["api_key_header"] == "test-key"
    assert ":generateContent" in seen["url"]
    generation = seen["body"]["generationConfig"]
    assert generation["responseMimeType"] == "application/json"
    assert generation["temperature"] == 0.0
    assert generation["responseSchema"] == {"type": "object"}


@pytest.mark.asyncio
async def test_gemini_validates_pydantic_schema():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": '{"answer": "x", "insufficient": true}'}]}}
                ]
            },
        )

    client = GeminiLLMClient(api_key="k", transport=_transport(handler))
    result = await client.complete_json("s", "u", schema=AnswerSchema)
    assert result == {"answer": "x", "insufficient": True}


@pytest.mark.asyncio
async def test_anthropic_complete_json_parses_fenced_json():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content)
        text = '```json\n{"answer": "Được miễn thuế.", "insufficient": false}\n```'
        return httpx.Response(200, json={"content": [{"type": "text", "text": text}]})

    client = AnthropicLLMClient(api_key="ak", transport=_transport(handler))
    result = await client.complete_json("sys", "usr", schema=AnswerSchema)

    assert result["answer"] == "Được miễn thuế."
    assert seen["headers"]["x-api-key"] == "ak"
    assert seen["headers"]["anthropic-version"] == "2023-06-01"
    assert "schema" in seen["body"]["system"]


@pytest.mark.asyncio
async def test_missing_api_key_raises_clear_error():
    client = GeminiLLMClient(api_key="", transport=_transport(lambda r: httpx.Response(200)))
    with pytest.raises(RuntimeError, match="LLM_API_KEY"):
        await client.complete_json("s", "u")


@pytest.mark.asyncio
async def test_http_error_retries_then_raises():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(503, text="service unavailable")

    client = GeminiLLMClient(api_key="k", transport=_transport(handler), attempts=2)
    with pytest.raises(RuntimeError, match="503"):
        await client.complete_json("s", "u")
    assert calls["n"] == 2


@pytest.mark.asyncio
async def test_gemini_embedder_batch():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "embeddings": [
                    {"values": [0.1, 0.2, 0.3]},
                    {"values": [0.4, 0.5, 0.6]},
                ]
            },
        )

    embedder = GeminiEmbedder(api_key="k", dim=3, transport=_transport(handler))
    vectors = await embedder.embed(["một", "hai"])
    # Vector được chuẩn hoá đơn vị (yêu cầu với bản cắt chiều của gemini-embedding).
    assert [round(v, 6) for v in vectors[0]] == [0.267261, 0.534522, 0.801784]
    assert embedder.dimension == 3
    assert len(seen["body"]["requests"]) == 2
    assert seen["body"]["requests"][0]["outputDimensionality"] == 3


@pytest.mark.asyncio
async def test_gemini_embedder_dim_mismatch_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [{"values": [1.0, 2.0]}]})

    embedder = GeminiEmbedder(api_key="k", dim=384, transport=_transport(handler))
    with pytest.raises(RuntimeError, match="EMBED_DIM"):
        await embedder.embed(["x"])


def test_factories_return_real_providers(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    assert isinstance(get_llm_client(), GeminiLLMClient)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "anthropic")
    assert isinstance(get_llm_client(), AnthropicLLMClient)

    monkeypatch.setattr(settings, "EMBED_PROVIDER", "gemini")
    assert isinstance(get_embedder(), GeminiEmbedder)


def test_anthropic_embedder_rejected_at_factory(monkeypatch):
    monkeypatch.setattr(settings, "EMBED_PROVIDER", "anthropic")
    with pytest.raises(RuntimeError, match="embeddings API"):
        get_embedder()
