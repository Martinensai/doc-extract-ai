"""Tests for ChromaDB VectorStore and HybridRetriever (Dense + BM25 + RRF)."""

from pathlib import Path

from src.ingestion.legal_chunker import chunk_legal_document
from src.rag.embeddings import EmbeddingService
from src.rag.hybrid_retriever import HybridRetriever
from src.rag.vector_store import VectorStore


def test_hybrid_retriever_finds_exact_and_semantic_matches(tmp_path: Path):
    store = VectorStore(
        persist_dir=tmp_path / "chroma",
        registry_path=tmp_path / "registry.json",
    )
    emb = EmbeddingService(api_key="")  # deterministic local fallback

    text = """--- PAGE 1 ---
DÉCRET N° 2025-652
Article premier
Sont nommées membres : Roch Célestin HOUNDIJE, Martin ALOUKOU.
--- PAGE 2 ---
Article 2
Monsieur Roch Célestin HOUNDIJE est nommé président du Conseil d'administration.
Article 3
Les membres sont nommés pour un mandat de trois (03) ans renouvelable.
"""
    chunks = chunk_legal_document(
        raw_text=text,
        doc_id="decret/2025-652",
        type_doc="decret",
        numero_doc="2025-652",
        source_url="https://sgg.gouv.bj/doc/decret-2025-652/download",
    )
    vectors, backend = emb.embed_texts([c.text for c in chunks])
    store.upsert_chunks(chunks, vectors, {"type_doc": "decret", "numero_doc": "2025-652"})

    assert store.is_document_indexed("decret/2025-652")
    assert backend == "local-hash-fallback"

    retriever = HybridRetriever(store, emb)
    hits = retriever.retrieve("Quelle est la durée du mandat ?", doc_id="decret/2025-652", top_k_final=2)

    assert len(hits) == 2
    assert any("trois (03) ans" in h.text for h in hits)
    assert all(h.rrf_score > 0 for h in hits)
