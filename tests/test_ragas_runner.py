import google.generativeai as genai
from ragas.embeddings import LangchainEmbeddingsWrapper

from backend.evaluation import ragas_runner


def test_gemini_backends_build_and_embed_without_langchain_google_genai(monkeypatch):
    calls = []

    def fake_embed_content(model, content, task_type):
        calls.append((model, content, task_type))
        return {"embedding": [float(len(content)), 1.0]}

    monkeypatch.setattr(genai, "embed_content", fake_embed_content)
    monkeypatch.setattr(ragas_runner.settings, "google_api_key", "test-key-not-used")

    _, embeddings = ragas_runner._build_gemini_backends()
    wrapped = LangchainEmbeddingsWrapper(embeddings)

    assert wrapped.embed_query("abc") == [3.0, 1.0]
    assert wrapped.embed_documents(["a", "ab"]) == [[1.0, 1.0], [2.0, 1.0]]
    assert [c[2] for c in calls] == ["retrieval_query", "retrieval_document", "retrieval_document"]
    assert {c[0] for c in calls} == {"models/gemini-embedding-001"}
