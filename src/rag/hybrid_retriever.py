"""Hybrid retriever combining Dense Vector Search (ChromaDB) and Sparse BM25 with RRF fusion."""

from dataclasses import dataclass
import re
import unicodedata
from typing import Any, Dict, List, Optional

from rank_bm25 import BM25Okapi

from src.rag.embeddings import EmbeddingService
from src.rag.vector_store import VectorStore


def _tokenize_french(text: str) -> List[str]:
    """Normalize accents and tokenize text for BM25 lexical matching."""
    normalized = unicodedata.normalize("NFKD", text.lower())
    ascii_text = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return re.findall(r"[a-z0-9]+", ascii_text)


@dataclass
class RetrievedChunk:
    """A retrieved chunk with dense, sparse, and fused RRF scores."""

    chunk_id: str
    text: str
    metadata: Dict[str, Any]
    rrf_score: float
    dense_score: float = 0.0
    bm25_score: float = 0.0
    dense_rank: Optional[int] = None
    bm25_rank: Optional[int] = None


class HybridRetriever:
    """Combines ChromaDB dense search and BM25 sparse search via Reciprocal Rank Fusion."""

    def __init__(self, vector_store: VectorStore, embedding_service: EmbeddingService):
        self.vector_store = vector_store
        self.embedding_service = embedding_service

    def retrieve(
        self,
        query: str,
        doc_id: Optional[str] = None,
        top_k_dense: int = 10,
        top_k_bm25: int = 10,
        top_k_final: int = 5,
        rrf_k: int = 60,
    ) -> List[RetrievedChunk]:
        """Retrieve top_k_final chunks using Dense + BM25 + RRF."""
        corpus_chunks = self.vector_store.get_all_chunks(doc_id=doc_id)
        if not corpus_chunks:
            return []

        # 1. Dense retrieval via ChromaDB
        query_vec, _ = self.embedding_service.embed_query(query)
        dense_hits = self.vector_store.query_dense(
            query_embedding=query_vec,
            top_k=top_k_dense,
            doc_id=doc_id,
        )

        # 2. Sparse retrieval via BM25Okapi
        tokenized_corpus = [_tokenize_french(c["text"]) for c in corpus_chunks]
        tokenized_query = _tokenize_french(query)
        bm25_scores = (
            BM25Okapi(tokenized_corpus).get_scores(tokenized_query)
            if tokenized_query
            else [0.0] * len(corpus_chunks)
        )

        bm25_ranked = sorted(
            zip(corpus_chunks, bm25_scores),
            key=lambda item: float(item[1]),
            reverse=True,
        )[:top_k_bm25]

        # 3. Reciprocal Rank Fusion (RRF)
        fused: Dict[str, RetrievedChunk] = {}

        for rank, hit in enumerate(dense_hits, start=1):
            cid = hit["chunk_id"]
            fused[cid] = RetrievedChunk(
                chunk_id=cid,
                text=hit["text"],
                metadata=hit["metadata"],
                rrf_score=1.0 / (rrf_k + rank),
                dense_score=hit["dense_score"],
                dense_rank=rank,
            )

        for rank, (chunk, score) in enumerate(bm25_ranked, start=1):
            cid = chunk["chunk_id"]
            b_score = float(score)
            if cid in fused:
                fused[cid].rrf_score += 1.0 / (rrf_k + rank)
                fused[cid].bm25_score = b_score
                fused[cid].bm25_rank = rank
            else:
                fused[cid] = RetrievedChunk(
                    chunk_id=cid,
                    text=chunk["text"],
                    metadata=chunk["metadata"],
                    rrf_score=1.0 / (rrf_k + rank),
                    bm25_score=b_score,
                    bm25_rank=rank,
                )

        ranked = sorted(fused.values(), key=lambda c: c.rrf_score, reverse=True)
        return ranked[:top_k_final]
