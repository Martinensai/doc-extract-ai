"""Streamlit interface for DocuExtract AI (Hybrid Legal & Financial RAG Engine)."""

import sys
from pathlib import Path

import streamlit as st

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import VALID_DOC_TYPES
from src.ingestion.downloader import DocumentDownloadError
from src.rag.engine import LegalRAGEngine

st.set_page_config(
    page_title="DocuExtract AI — Moteur RAG Juridique & OCR",
    page_icon="⚖️",
    layout="wide",
)


@st.cache_resource
def get_rag_engine() -> LegalRAGEngine:
    return LegalRAGEngine()


engine = get_rag_engine()

if "messages" not in st.session_state:
    st.session_state.messages = []

st.title("⚖️ DocuExtract AI — Moteur RAG Juridique & Financier")
st.caption(
    "Posez une question sur un document officiel : s'il n'est pas encore en base, "
    "le moteur le télécharge automatiquement, applique l'OCR, l'indexe dans ChromaDB + BM25 et répond avec citations."
)

# --- Sidebar: Configuration & Base Documentaire ---
with st.sidebar:
    st.header("📄 Document cible")
    search_scope = st.radio(
        "Périmètre de recherche",
        ["Document spécifique (auto-téléchargement)", "Tous les documents indexés"],
        index=0,
    )

    selected_type = None
    selected_numero = None
    custom_url = None

    if search_scope.startswith("Document spécifique"):
        selected_type = st.selectbox("Type de document", VALID_DOC_TYPES, index=0)
        selected_numero = st.text_input(
            "Numéro du document",
            value="2025-652",
            placeholder="ex: 2025-652, 2025-18, 2025-578",
        )
        custom_url = st.text_input(
            "URL PDF personnalisée (optionnel)",
            placeholder="Laisser vide pour sgg.gouv.bj",
        )

        if st.button("📥 Pré-indexer ce document", use_container_width=True):
            if not selected_numero.strip():
                st.error("Veuillez saisir un numéro de document.")
            else:
                with st.status(f"Indexation de {selected_type}/{selected_numero}...", expanded=True) as status:
                    try:
                        info = engine.ensure_document_indexed(
                            type_doc=selected_type,
                            numero_doc=selected_numero,
                            custom_url=custom_url or None,
                            progress_callback=lambda msg: st.write(f"• {msg}"),
                        )
                        status.update(
                            label=f"✅ {info.get('doc_id')} prêt ({info.get('chunk_count', 0)} chunks)",
                            state="complete",
                        )
                    except (ValueError, DocumentDownloadError, Exception) as exc:
                        status.update(label="❌ Échec de l'indexation", state="error")
                        st.error(str(exc))

    st.divider()
    st.subheader("⚙️ Paramètres RAG")
    top_k = st.slider("Passages récupérés (Top-K RRF)", min_value=2, max_value=10, value=5)

    if engine.generator.is_configured:
        st.success(f"Gemini LLM actif (`{engine.generator.model_name}`)")
    else:
        st.warning("`GEMINI_API_KEY` manquante dans `.env` (retrieval actif, génération désactivée).")
    st.caption(f"Embeddings : `{engine.embedding_service.backend_name}`")

    st.divider()
    st.subheader("📚 Documents indexés")
    indexed_docs = engine.vector_store.list_documents()
    if not indexed_docs:
        st.info("Aucun document indexé pour l'instant. Posez une question pour déclencher l'ingestion automatique.")
    else:
        for doc in indexed_docs:
            st.markdown(f"- **`{doc['doc_id']}`** ({doc.get('chunk_count', '?')} chunks)")

    if st.button("🗑️ Effacer la conversation", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

# --- Main Chat Interface ---
EXAMPLE_PROMPTS = [
    "Donne-moi les noms de ceux qui ont signé le décret 2025-652",
    "Qui est nommé président du Conseil d'administration et quelle est la durée du mandat ?",
    "Quels ministères sont chargés de l'application du décret 2025-652 ?",
]

if not st.session_state.messages:
    st.info(
        "👋 **Nouveau ici ?** Choisissez un type et un numéro de document dans la barre latérale "
        "(ex: `decret` / `2025-652`), puis cliquez sur un exemple ci-dessous ou posez votre propre question."
    )
    ex_cols = st.columns(len(EXAMPLE_PROMPTS))
    for idx, ex_text in enumerate(EXAMPLE_PROMPTS):
        if ex_cols[idx].button(f"💬 {ex_text}", key=f"example_btn_{idx}", use_container_width=True):
            st.session_state.pending_prompt = ex_text

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("sources"):
            with st.expander(f"🔎 Sources & Passages RAG ({len(msg['sources'])} extraits)"):
                for idx, src in enumerate(msg["sources"], start=1):
                    st.markdown(
                        f"**{idx}. `{src['doc_id']}` — {src['article']} (p.{src['page_start']})** "
                        f"| RRF: `{src['rrf_score']:.4f}` · Dense: `{src['dense_score']:.3f}` · BM25: `{src['bm25_score']:.2f}`"
                    )
                    st.code(src["excerpt"], language="text")

user_input = st.chat_input("Ex : Donne-moi les noms de ceux qui ont signé le décret 2025-652...")
prompt = st.session_state.pop("pending_prompt", None) or user_input

if prompt:
    if search_scope.startswith("Document spécifique") and not (selected_numero and selected_numero.strip()):
        st.error("Veuillez indiquer un numéro de document dans la barre latérale.")
    else:
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.status("Pipeline RAG en cours...", expanded=True) as status:
                try:
                    rag_res = engine.ask(
                        question=prompt,
                        type_doc=selected_type if search_scope.startswith("Document spécifique") else None,
                        numero_doc=selected_numero if search_scope.startswith("Document spécifique") else None,
                        custom_url=(custom_url or None) if search_scope.startswith("Document spécifique") else None,
                        chat_history=st.session_state.messages[:-1],
                        top_k=top_k,
                        progress_callback=lambda msg: st.write(f"• {msg}"),
                    )
                    status.update(
                        label=f"✅ Réponse générée en {rag_res.latency_ms} ms",
                        state="complete",
                        expanded=False,
                    )
                except (ValueError, DocumentDownloadError, Exception) as exc:
                    status.update(label="❌ Erreur lors du traitement", state="error")
                    st.error(str(exc))
                    st.stop()

            st.markdown(rag_res.answer)

            serialized_sources = [
                {
                    "doc_id": c.metadata.get("doc_id", ""),
                    "article": c.metadata.get("article", ""),
                    "page_start": c.metadata.get("page_start", 1),
                    "rrf_score": c.rrf_score,
                    "dense_score": c.dense_score,
                    "bm25_score": c.bm25_score,
                    "excerpt": c.text,
                }
                for c in rag_res.retrieved_chunks
            ]

            if serialized_sources:
                with st.expander(f"🔎 Sources & Passages RAG ({len(serialized_sources)} extraits)"):
                    for idx, src in enumerate(serialized_sources, start=1):
                        st.markdown(
                            f"**{idx}. `{src['doc_id']}` — {src['article']} (p.{src['page_start']})** "
                            f"| RRF: `{src['rrf_score']:.4f}` · Dense: `{src['dense_score']:.3f}` · BM25: `{src['bm25_score']:.2f}`"
                        )
                        st.code(src["excerpt"], language="text")

            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": rag_res.answer,
                    "sources": serialized_sources,
                }
            )
