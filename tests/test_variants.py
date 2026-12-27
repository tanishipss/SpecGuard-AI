"""The ablation variants' retrieval steps, with search and models faked."""

import pytest

from backend.config import settings
from backend.evaluation import variants
from backend.evaluation.schemas import EvalQuestion
from backend.retrieval.schemas import RetrievedChunk

QUESTION = EvalQuestion("q1", "factual", "What is the AMF?", "Rel-17", False)


def chunk(chunk_id: str, **ranks) -> RetrievedChunk:
    return RetrievedChunk(chunk_id, "d1", "23.501", "Rel-17", "6.2.1", None, "AMF", 1, 1, "text", None, **ranks)


@pytest.fixture
def searches(monkeypatch):
    calls = []

    def dense(db, embedding, top_k, *, release=None):
        calls.append(("dense", top_k, release))
        return [chunk("a", dense_rank=1), chunk("b", dense_rank=2)]

    def sparse(db, query, top_k, *, release=None):
        calls.append(("sparse", top_k, release))
        return [chunk("c", sparse_rank=1)]

    def rerank(query, candidates, top_k):
        calls.append(("rerank", top_k, len(candidates)))
        return list(reversed(candidates))[:top_k]

    monkeypatch.setattr(variants, "embed_query", lambda query: [0.0])
    monkeypatch.setattr(variants, "dense_search", dense)
    monkeypatch.setattr(variants, "sparse_search", sparse)
    monkeypatch.setattr(variants, "rerank", rerank)
    return calls


class FakeClient:
    def generate(self, system_prompt, question):
        return "  Answer [SRC-001].  "


def test_basic_rag_is_dense_only(searches):
    output = variants.run_basic_rag(None, FakeClient(), QUESTION)

    assert searches == [("dense", variants.BASIC_RAG_TOP_K, "Rel-17")]
    assert [c.source_id for c in output.chunks] == ["SRC-001", "SRC-002"]
    assert (output.answer, output.refused) == ("Answer [SRC-001].", False)


def test_hybrid_rerank_fuses_then_reranks(searches):
    output = variants.run_hybrid_rerank(None, FakeClient(), QUESTION)

    assert searches == [
        ("dense", settings.dense_top_k, "Rel-17"),
        ("sparse", settings.sparse_top_k, "Rel-17"),
        ("rerank", settings.rerank_top_k, 3),
    ]
    assert [c.source_id for c in output.chunks] == ["SRC-001", "SRC-002", "SRC-003"]
