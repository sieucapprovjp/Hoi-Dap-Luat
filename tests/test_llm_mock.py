import math
import pytest
from app.llm.interface import MockLLMClient, MockEmbedder


@pytest.mark.asyncio
async def test_mock_llm_deterministic_output():
    client = MockLLMClient()
    prompt = "Thuế khoán đối với doanh thu 800 triệu"

    res1 = await client.complete_json(system="System prompt", user=prompt)
    res2 = await client.complete_json(system="System prompt", user=prompt)

    # Cùng prompt phải cho cùng kết quả tất định
    assert res1 == res2
    assert "answer" in res1
    assert "citations" in res1


@pytest.mark.asyncio
async def test_mock_llm_canned_response():
    client = MockLLMClient()
    canned = {"answer": "Được miễn thuế GTGT", "citations": [], "insufficient": False}
    client.set_canned_response("doanh thu dưới 100", canned)

    res = await client.complete_json(system="", user="Hộ kinh doanh doanh thu dưới 100 triệu")
    assert res == canned


@pytest.mark.asyncio
async def test_mock_embedder_deterministic_and_normalized():
    dim = 128
    embedder = MockEmbedder(dim=dim)

    texts = ["Hộ kinh doanh cá thể", "Hóa đơn điện tử"]
    vecs1 = await embedder.embed(texts)
    vecs2 = await embedder.embed(texts)

    # Tính tất định
    assert vecs1 == vecs2
    assert len(vecs1) == 2
    assert len(vecs1[0]) == dim

    # Độ dài vector (L2 norm) xấp xỉ 1.0 (vector đơn vị)
    norm = math.sqrt(sum(x * x for x in vecs1[0]))
    assert abs(norm - 1.0) < 1e-4
