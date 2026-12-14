"""Batch-index all locally available documents in data/extracted/ or data/raw/."""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import EXTRACTED_DIR, RAW_DIR, VALID_DOC_TYPES
from src.rag.engine import LegalRAGEngine


def main() -> None:
    engine = LegalRAGEngine()
    discovered: set[tuple[str, str]] = set()

    for base_dir in (EXTRACTED_DIR, RAW_DIR):
        if not base_dir.exists():
            continue
        for type_dir in base_dir.iterdir():
            if not type_dir.is_dir() or type_dir.name not in VALID_DOC_TYPES:
                continue
            for file_path in type_dir.iterdir():
                if file_path.suffix in (".txt", ".pdf"):
                    discovered.add((type_dir.name, file_path.stem))

    print(f"Documents locaux découverts : {len(discovered)}")
    for type_doc, numero in sorted(discovered):
        try:
            info = engine.ensure_document_indexed(type_doc=type_doc, numero_doc=numero)
            print(f"  ✅ {info.get('doc_id')} -> {info.get('status')} ({info.get('chunk_count', 0)} chunks)")
        except Exception as exc:
            print(f"  ❌ {type_doc}/{numero} -> erreur : {exc}")


if __name__ == "__main__":
    main()
