# ⚖️ DocuExtract AI — Moteur RAG Juridique & Financier avec OCR

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.40%2B-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-Vector%20Store-orange)](https://www.trychroma.com/)
[![Google Gemini](https://img.shields.io/badge/Google-Gemini%203.5-4285F4?logo=google&logoColor=white)](https://ai.google.dev/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> **Système RAG (Retrieval-Augmented Generation) de bout en bout** pour l'ingestion automatique, l'extraction OCR, l'indexation hybride et l'interrogation sourcée de documents juridiques et financiers (décrets, lois, arrêtés, ordonnances, décisions, accords).

---

## 🎯 Contexte, Problématique & Solution

À la suite des **Conseils des Ministres**, de nombreux documents officiels (décrets, lois, arrêtés, ordonnances, décisions, accords) sont publiés sur le portail du Secrétariat Général du Gouvernement (`sgg.gouv.bj`) sous forme de **PDF parfois scannés ou volumineux**.

Dans la pratique, lorsqu'on souhaite obtenir rapidement un **récapitulatif des informations clés d'un décret ou d'une loi** (personnes nommées, durée de mandat, ministères concernés, signataires, délais ou dispositions d'un article précis), il faut aller chercher le document en ligne, le télécharger et le parcourir page par page.

**DocuExtract AI** propose un moteur **RAG (Retrieval-Augmented Generation)** autonome pour interroger directement les documents concernés en langage naturel et en extraire instantanément les informations vérifiées, sans risque d'hallucination :

1. **Auto-Téléchargement à la demande** : si l'utilisateur pose une question sur un document non présent en interne (ex. `decret/2025-652` ou `loi/2025-18`), le moteur le télécharge automatiquement depuis `https://sgg.gouv.bj/doc/{type}-{numero}/download` (ou une URL PDF personnalisée).
2. **Extraction Hybride PDF + OCR** : extraction native rapide via **PyMuPDF (`fitz`)**, avec bascule automatique par page vers un prétraitement **OpenCV** (niveaux de gris, débruitage, seuillage Otsu) + **Tesseract OCR** pour les pages scannées.
3. **Chunking Juridique Hiérarchique** : découpage respectant la structure des textes (`Préambule`, `Article premier`, `Article 2`, `Article 29-1`, etc.) avec conservation des métadonnées (`doc_id`, `article`, `page_start`, `page_end`, `source_url`).
4. **Retrieval Hybride (Dense + Sparse + RRF)** :
   - **Recherche Dense** : embeddings Gemini (`gemini-embedding-001`) stockés dans **ChromaDB** (similarité cosinus).
   - **Recherche Lexicale** : **BM25 (`BM25Okapi`)** avec normalisation des accents français pour capturer les références exactes (`Article 29-1`, `DCC 25-244`, noms propres).
   - **Fusion** : **Reciprocal Rank Fusion (RRF)** combinant les rangs denses et lexicaux.
5. **Génération Contrôlée & Citations** : **Gemini 3.5 Flash-Lite** répond uniquement à partir des Top-K passages récupérés, avec citations explicites `[DECRET 2025-652 | Article 2 | p.2]` et affichage des scores dans l'interface.

---

## 🏗️ Architecture du Pipeline RAG

```mermaid
flowchart TD
    U[Utilisateur : Question + Référence Document] --> E{Document déjà indexé ?}
    E -- Non --> DL[Téléchargement PDF\nsgg.gouv.bj / URL]
    DL --> OCR[Extraction PyMuPDF\n+ Fallback OpenCV & Tesseract OCR]
    OCR --> CHK[Chunking Juridique\nArticles, Préambule, Pages]
    CHK --> EMB[Embeddings Gemini\n+ Index ChromaDB]
    E -- Oui --> RET
    EMB --> RET[Retrieval Hybride]

    subgraph Retrieval Hybride & RRF
        RET --> D[ChromaDB Dense Search]
        RET --> S[BM25 Sparse Search]
        D --> RRF[Reciprocal Rank Fusion]
        S --> RRF
    end

    RRF --> TOPK[Top-K Chunks + Métadonnées]
    TOPK --> LLM[Gemini 3.5 Flash-Lite\nPrompt Anti-Hallucination]
    LLM --> OUT[Réponse Sourcée + Passages & Scores]
```

---

## 📁 Structure du Projet

```text
doc-extract-ai/
├── src/
│   ├── config.py                  # Configuration centralisée (.env, modèles, hyperparamètres RAG)
│   ├── ingestion/
│   │   ├── downloader.py          # Téléchargement automatique sgg.gouv.bj & validation PDF
│   │   ├── ocr_extractor.py       # Extraction PyMuPDF + fallback OpenCV / Tesseract OCR
│   │   └── legal_chunker.py       # Découpage juridique par Articles & suivi des pages
│   ├── rag/
│   │   ├── embeddings.py          # Service d'embeddings Gemini (avec fallback déterministe local)
│   │   ├── vector_store.py        # Persistance ChromaDB + registre JSON des documents
│   │   ├── hybrid_retriever.py    # Recherche hybride Dense + BM25 + fusion RRF
│   │   ├── generator.py           # Génération Gemini sourcée avec garde-fous anti-hallucination
│   │   └── engine.py              # Orchestrateur RAG de bout en bout (LegalRAGEngine)
│   ├── api/
│   │   └── main.py                # API REST FastAPI (/health, /documents, /ingest, /ask)
│   └── chatbot/
│       └── app.py                 # Interface interactive Streamlit avec suivi d'étapes et sources
├── scripts/
│   └── index_existing_docs.py     # Indexation en lot des documents locaux (data/raw & data/extracted)
├── tests/
│   ├── test_chunker.py            # Tests du découpage juridique & suivi des pages
│   ├── test_retriever.py          # Tests du retrieval hybride ChromaDB + BM25 + RRF
│   └── test_api.py                # Tests des endpoints FastAPI & résolution d'URL
├── data/
│   ├── raw/                       # PDFs sources téléchargés
│   └── extracted/                 # Textes extraits annotés par page
├── .env.template
├── requirements.txt
└── README.md
```

---

## 🚀 Démarrage Rapide

### 1. Cloner et installer les dépendances

```bash
git clone https://github.com/Martinensai/doc-extract-ai.git
cd doc-extract-ai

python -m venv .venv
# Windows :
.venv\Scripts\activate
# Linux / macOS :
# source .venv/bin/activate

pip install -r requirements.txt
```

> **Note OCR (optionnel pour PDFs scannés)** : installez [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) (`tesseract-ocr` + `tesseract-ocr-fra` sous Linux, ou l'installeur Windows) pour activer l'OCR sur les documents purement image.

### 2. Configurer la clé API Gemini

```bash
cp .env.template .env
# Éditez .env et renseignez :
# GEMINI_API_KEY="votre_cle_api_google"
```

### 3. Lancer l'interface Streamlit

```bash
streamlit run src/chatbot/app.py
```

### 4. (Optionnel) Lancer l'API REST FastAPI

```bash
uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload
```

Documentation interactive Swagger disponible sur `http://localhost:8000/docs`.

Exemple d'appel `/ask` :
```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{
    "question": "Quelle est la durée du mandat des membres du Conseil d administration ?",
    "type_doc": "decret",
    "numero_doc": "2025-652"
  }'
```

### 5. Indexer les documents déjà présents & lancer les tests

```bash
python scripts/index_existing_docs.py
pytest -v
```

---

## 👨‍💻 Auteur

**Martin AHOUETOGNON** — Ingénieur Data Science & IA (ENSAI)  
Portfolio & Projets : [GitHub Martinensai](https://github.com/Martinensai)
