"""Grounded LLM answer generation with Gemini and strict source citation."""

import logging
from typing import Dict, List, Optional

from src.config import get_settings
from src.rag.hybrid_retriever import RetrievedChunk

logger = logging.getLogger(__name__)

RAG_SYSTEM_PROMPT = """Tu es un assistant juridique et financier expert, spécialisé dans l'analyse de textes officiels (décrets, lois, arrêtés, ordonnances, décisions, accords).
Règles strictes à respecter :
1. Réponds UNIQUEMENT à partir des extraits documentaires fournis dans le CONTEXTE.
2. Cite systématiquement tes sources entre crochets après chaque affirmation, par exemple : [DECRET 2025-652 | Article 2 | p.2].
3. Ne fabrique jamais d'informations, de dates, de noms ou de montants absents du contexte.
4. Si les extraits fournis ne permettent pas de répondre à la question, dis-le clairement et indique ce qui manque.
5. Structure ta réponse de façon claire, concise et professionnelle en français."""


def format_context(chunks: List[RetrievedChunk]) -> str:
    """Format retrieved chunks into a structured context block for the LLM."""
    blocks = []
    for idx, chunk in enumerate(chunks, start=1):
        meta = chunk.metadata
        header = (
            f"[Source {idx}] {meta.get('type_doc', '').upper()} {meta.get('numero_doc', '')} | "
            f"{meta.get('article', 'Section')} | p.{meta.get('page_start', '?')}"
        )
        blocks.append(f"{header}\n{chunk.text}")
    return "\n\n---\n\n".join(blocks)


class GeminiGenerator:
    """Generates grounded answers from retrieved RAG chunks using Google Gemini."""

    def __init__(self, api_key: str | None = None, model_name: str | None = None):
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model_name = model_name or settings.gemini_llm_model
        self._client = None

        if self.api_key and "votre_cle" not in self.api_key:
            try:
                from google import genai

                self._client = genai.Client(api_key=self.api_key)
            except Exception as exc:
                logger.warning("Impossible d'initialiser Gemini client : %s", exc)

    @property
    def is_configured(self) -> bool:
        return self._client is not None

    def generate(
        self,
        question: str,
        chunks: List[RetrievedChunk],
        chat_history: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """Generate a grounded answer citing the retrieved chunks."""
        if not chunks:
            return (
                "Aucun passage pertinent n'a été trouvé dans les documents indexés "
                "pour répondre à cette question."
            )

        if self._client is None:
            return (
                "⚠️ Clé API Gemini (`GEMINI_API_KEY`) non configurée dans `.env`. "
                "Le moteur RAG a bien récupéré les passages pertinents ci-dessous, "
                "mais la synthèse LLM nécessite une clé API Gemini valide."
            )

        context_text = format_context(chunks)
        history_lines = []
        for msg in (chat_history or [])[-6:]:
            role_label = "Utilisateur" if msg.get("role") == "user" else "Assistant"
            history_lines.append(f"{role_label}: {msg.get('content', '')}")
        history_block = "\n".join(history_lines)

        user_prompt = (
            f"CONTEXTE DOCUMENTAIRE EXTRAIT (TOP-{len(chunks)}):\n"
            f"====================================\n"
            f"{context_text}\n"
            f"====================================\n\n"
        )
        if history_block:
            user_prompt += f"HISTORIQUE RÉCENT:\n{history_block}\n\n"
        user_prompt += f"QUESTION UTILISATEUR:\n{question}"

        try:
            from google.genai import types

            response = self._client.models.generate_content(
                model=self.model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=RAG_SYSTEM_PROMPT,
                    temperature=0.1,
                ),
            )
            return response.text or "Réponse vide retournée par le modèle."
        except Exception as exc:
            logger.error("Erreur lors de l'appel à Gemini (%s): %s", self.model_name, exc)
            return f"Erreur lors de la génération Gemini : {exc}"
