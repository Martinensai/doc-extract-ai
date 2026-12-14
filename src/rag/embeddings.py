"""Embedding service using Gemini Embeddings with a deterministic local fallback."""

import hashlib
import logging
import math
import re
from typing import List, Tuple

from src.config import get_settings

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 768


def _local_deterministic_embedding(text: str, dim: int = EMBEDDING_DIM) -> List[float]:
    """Deterministic normalized hash-projection embedding (used only when API key is absent)."""
    vec = [0.0] * dim
    tokens = re.findall(r"\w+", text.lower())
    if not tokens:
        vec[0] = 1.0
        return vec

    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class EmbeddingService:
    """Computes dense embeddings via Google Gemini API or local deterministic fallback."""

    def __init__(self, api_key: str | None = None, model_name: str | None = None):
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model_name = model_name or settings.gemini_embedding_model
        self._client = None

        if self.api_key and "votre_cle" not in self.api_key:
            try:
                from google import genai

                self._client = genai.Client(api_key=self.api_key)
            except Exception as exc:
                logger.warning("Impossible d'initialiser google-genai (%s). Mode fallback actif.", exc)

    @property
    def backend_name(self) -> str:
        return f"gemini:{self.model_name}" if self._client is not None else "local-hash-fallback"

    def embed_texts(self, texts: List[str], batch_size: int = 32) -> Tuple[List[List[float]], str]:
        """Embed a list of texts and return (vectors, backend_name)."""
        if not texts:
            return [], self.backend_name

        if self._client is None:
            return [_local_deterministic_embedding(t) for t in texts], self.backend_name

        vectors: List[List[float]] = []
        try:
            from google.genai import types

            for i in range(0, len(texts), batch_size):
                batch = texts[i : i + batch_size]
                result = self._client.models.embed_content(
                    model=self.model_name,
                    contents=batch,
                    config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_DIM),
                )
                for emb in result.embeddings:
                    vectors.append(list(emb.values))
            return vectors, self.backend_name
        except Exception as exc:
            logger.warning("Erreur API Gemini Embeddings (%s). Fallback local utilisé.", exc)
            return [_local_deterministic_embedding(t) for t in texts], "local-hash-fallback"

    def embed_query(self, query: str) -> Tuple[List[float], str]:
        """Embed a single query string."""
        vecs, backend = self.embed_texts([query])
        return vecs[0], backend
