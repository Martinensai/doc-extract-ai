"""Tests for legal-aware hierarchical document chunking."""

from pathlib import Path

from src.ingestion.legal_chunker import chunk_legal_document


SAMPLE_DECRET = """--- PAGE 1 ---

RÉPUBLIQUE DU BÉNIN
DÉCRET N° 2025-652 DU 22 OCTOBRE 2025
portant nomination des membres du Conseil d'administration.
Vu la Constitution ;
DÉCRÈTE
Article premier
Sont nommées membres du Conseil d'administration :
- M. Roch Célestin HOUNDIJE

--- PAGE 2 ---

Article 2
Monsieur Roch Célestin HOUNDIJE est nommé président du Conseil d'administration.
Article 3
Le mandat est de trois (03) ans renouvelable.
"""


def test_chunk_legal_document_preserves_articles_and_pages():
    chunks = chunk_legal_document(
        raw_text=SAMPLE_DECRET,
        doc_id="decret/2025-652",
        type_doc="decret",
        numero_doc="2025-652",
        source_url="https://sgg.gouv.bj/doc/decret-2025-652/download",
        max_chars=500,
        overlap=50,
    )

    assert len(chunks) >= 4
    articles = [c.article for c in chunks]
    assert any("Préambule" in a for a in articles)
    assert any("Article premier" in a for a in articles)
    assert any("Article 2" in a for a in articles)
    assert any("Article 3" in a for a in articles)

    art2 = next(c for c in chunks if "Article 2" in c.article)
    assert art2.page_start == 2
    assert "HOUNDIJE" in art2.text


def test_chunk_real_extracted_loi_if_present():
    loi_path = Path(__file__).resolve().parents[1] / "data" / "extracted" / "loi" / "2025-18.txt"
    if not loi_path.exists():
        return
    raw = loi_path.read_text(encoding="utf-8")
    chunks = chunk_legal_document(
        raw_text=raw,
        doc_id="loi/2025-18",
        type_doc="loi",
        numero_doc="2025-18",
        source_url="https://sgg.gouv.bj/doc/loi-2025-18/download",
    )
    assert len(chunks) >= 5
    assert all(c.page_start >= 1 for c in chunks)
