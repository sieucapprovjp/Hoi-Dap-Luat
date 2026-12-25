"""Test M4 theo nghiệm thu: trích dẫn hợp lệ, bịa chunk_id/quote/con số, ngoài phạm vi."""

from datetime import date

import pytest
from httpx import AsyncClient

from app.core.textnorm import normalize_no_diacritics
from app.llm.interface import Embedder, MockLLMClient
from app.retrieval.hybrid import ChunkRecord
from app.retrieval.service import ask_question

DIM = 4


class FixedEmbedder(Embedder):
    """Embedding cố định: chunk liên quan dùng [1,0,0,0], còn lại [0,1,0,0]."""

    @property
    def dimension(self) -> int:
        return DIM

    @property
    def model_name(self) -> str:
        return "fixed-test-embedder"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0, 0.0, 0.0] for _ in texts]


class CountingLLM(MockLLMClient):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.calls = 0

    async def complete_json(self, system, user, schema=None):
        self.calls += 1
        return await super().complete_json(system, user, schema)


def make_chunk(cid, content, *, effective_from=date(2026, 1, 1), effective_to=None,
               verified=True, embedding=(1.0, 0.0, 0.0, 0.0), so_hieu="01/2026"):
    return ChunkRecord(
        id=cid,
        so_hieu=so_hieu,
        article="1",
        clause="2",
        content=content,
        content_norm=normalize_no_diacritics(content),
        embedding=embedding,
        effective_from=effective_from,
        effective_to=effective_to,
        verified=verified,
        source_url="https://example.invalid/van-ban",
    )


CONTENT = "Hộ kinh doanh có doanh thu đến 1 tỷ đồng được miễn thuế theo quy định hiện hành."
QUOTE = "được miễn thuế theo quy định hiện hành"
QUESTION = "Hộ kinh doanh doanh thu bao nhiêu thì được miễn thuế?"


def valid_llm(**overrides):
    payload = {
        "answer": "Theo quy định hiện hành, hộ có doanh thu đến 1 tỷ đồng được miễn thuế.",
        "citations": [{"chunk_id": 1, "quote": QUOTE}],
        "insufficient": False,
    }
    payload.update(overrides)
    llm = CountingLLM(default_response=payload)
    return llm


async def ask(question=QUESTION, chunks=None, llm=None, as_of=date(2026, 6, 1)):
    return await ask_question(
        question=question,
        records=chunks if chunks is not None else [make_chunk(1, CONTENT)],
        llm=llm or valid_llm(),
        embedder=FixedEmbedder(),
        as_of=as_of,
    )


@pytest.mark.asyncio
async def test_valid_citation_answered():
    outcome = await ask()
    assert outcome["status"] == "answered"
    assert outcome["citations"][0]["chunk_id"] == 1
    assert outcome["citations"][0]["so_hieu"] == "01/2026"
    assert outcome["citations"][0]["verified"] is True


@pytest.mark.asyncio
async def test_fabricated_chunk_id_refused():
    llm = valid_llm(citations=[{"chunk_id": 9999, "quote": QUOTE}])
    outcome = await ask(llm=llm)
    assert outcome["status"] == "refused"
    assert outcome["reason"] == "insufficient_evidence"
    assert any("unknown_chunk_id" in e for e in outcome["errors"])
    assert llm.calls == 2  # thử sinh lại một lần rồi mới từ chối


@pytest.mark.asyncio
async def test_quote_not_in_chunk_refused():
    llm = valid_llm(citations=[{"chunk_id": 1, "quote": "nội dung bịa không hề có trong văn bản"}])
    outcome = await ask(llm=llm)
    assert outcome["status"] == "refused"
    assert any("quote_not_in_chunk" in e for e in outcome["errors"])


@pytest.mark.asyncio
async def test_foreign_number_refused():
    llm = valid_llm(
        answer="Theo quy định hiện hành, ngưỡng miễn thuế là 500 triệu đồng."
    )
    outcome = await ask(llm=llm)
    assert outcome["status"] == "refused"
    assert any("foreign_numbers" in e for e in outcome["errors"])


@pytest.mark.asyncio
async def test_out_of_scope_refused_without_llm():
    llm = valid_llm()
    outcome = await ask(question="Ngày mai thời tiết Hà Nội thế nào?", llm=llm)
    assert outcome["status"] == "refused"
    assert outcome["reason"] == "out_of_scope"
    assert llm.calls == 0


@pytest.mark.asyncio
async def test_local_regulation_refused_with_suggestion():
    outcome = await ask(question="Quy định của tỉnh về thuế hộ kinh doanh như thế nào?")
    assert outcome["status"] == "refused"
    assert outcome["reason"] == "local_regulation"
    assert "địa phương" in outcome["suggestion"]


@pytest.mark.asyncio
async def test_insufficient_llm_output_refused():
    llm = CountingLLM(default_response={"answer": "", "citations": [], "insufficient": True})
    outcome = await ask(llm=llm)
    assert outcome["status"] == "refused"


@pytest.mark.asyncio
async def test_effective_date_switches_basis():
    old = make_chunk(
        1, "Ngưỡng cũ là 500 triệu đồng theo quy định cũ.",
        effective_from=date(2026, 1, 1), effective_to=date(2026, 7, 1),
    )
    new = make_chunk(
        2, "Ngưỡng mới là 1000 triệu đồng theo quy định mới.",
        effective_from=date(2026, 7, 1),
    )
    llm_old = CountingLLM(default_response={
        "answer": "Ngưỡng cũ là 500 triệu đồng.",
        "citations": [{"chunk_id": 1, "quote": "Ngưỡng cũ là 500 triệu đồng"}],
        "insufficient": False,
    })
    before = await ask_question(
        question="Ngưỡng doanh thu theo quy định hiện hành là bao nhiêu?",
        records=[old, new], llm=llm_old, embedder=FixedEmbedder(), as_of=date(2026, 3, 1),
    )
    assert before["status"] == "answered"
    assert before["citations"][0]["chunk_id"] == 1

    llm_new = CountingLLM(default_response={
        "answer": "Ngưỡng mới là 1000 triệu đồng.",
        "citations": [{"chunk_id": 2, "quote": "Ngưỡng mới là 1000 triệu đồng"}],
        "insufficient": False,
    })
    after = await ask_question(
        question="Ngưỡng doanh thu theo quy định hiện hành là bao nhiêu?",
        records=[old, new], llm=llm_new, embedder=FixedEmbedder(), as_of=date(2026, 9, 1),
    )
    assert after["status"] == "answered"
    assert after["citations"][0]["chunk_id"] == 2


@pytest.mark.asyncio
async def test_ask_endpoint_with_client(client: AsyncClient, monkeypatch):
    from app.api.v1 import ask as ask_module

    monkeypatch.setattr(ask_module, "load_records", lambda as_of, **_kw: [make_chunk(1, CONTENT)])
    monkeypatch.setattr(ask_module, "get_llm_client", lambda: valid_llm())
    monkeypatch.setattr(ask_module, "get_embedder", lambda: FixedEmbedder())

    response = await client.post("/v1/ask", json={"question": QUESTION, "as_of": "2026-06-01"})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "answered"
    assert data["citations"][0]["quote"] == QUOTE
    assert data["data_status"] == "current"
    assert "không thay thế tư vấn" in data["disclaimer"]
