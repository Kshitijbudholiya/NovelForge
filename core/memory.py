from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import chromadb

STORY_INDEX = "story_memory"
CHARACTER_INDEX = "character_memory"
LORE_INDEX = "lore_memory"
SUMMARY_INDEX = "summary_memory"

# Chroma persists to a local folder (no server or Docker needed). Override
# with NOVELFORGE_CHROMA_DIR. Like the novels/ folder, the default is
# relative to the directory NovelForge is launched from.
CHROMA_DIR = Path(os.environ.get("NOVELFORGE_CHROMA_DIR", "chroma-data"))


@lru_cache(maxsize=None)
def _client() -> chromadb.ClientAPI:
    return chromadb.PersistentClient(path=str(CHROMA_DIR))


@lru_cache(maxsize=None)
def _collection(name: str):
    # No embedding function is passed, so Chroma uses its built-in local
    # embedder (all-MiniLM-L6-v2 via ONNX). It downloads ~80 MB on first use,
    # then runs offline on CPU. Cosine is set once at creation.
    return _client().get_or_create_collection(
        name=name, metadata={"hnsw:space": "cosine"}
    )


def _story_index():
    return _collection(STORY_INDEX)


def _character_index():
    return _collection(CHARACTER_INDEX)


def _lore_index():
    return _collection(LORE_INDEX)


def _summary_index():
    return _collection(SUMMARY_INDEX)


def chunk_text(text: str, chunk_size: int = 400) -> list[str]:
    words = text.split()
    return [
        " ".join(words[i : i + chunk_size]) for i in range(0, len(words), chunk_size)
    ]


def _upsert(
    collection, novel_id: str, doc_type: str, chapter_number: int, text: str
) -> None:
    chunks = chunk_text(text)
    if not chunks:
        return
    collection.upsert(
        ids=[f"{novel_id}_{doc_type}_{chapter_number}_{i}" for i in range(len(chunks))],
        documents=chunks,
        metadatas=[
            {
                "novel_id": novel_id,
                "doc_type": doc_type,
                "chapter": chapter_number,
            }
        ]
        * len(chunks),
    )


def save_story(novel_id: str, chapter_number: int, text: str) -> None:
    _upsert(_story_index(), novel_id, "story", chapter_number, text)


def save_summary(novel_id: str, chapter_number: int, text: str) -> None:
    _upsert(_summary_index(), novel_id, "summary", chapter_number, text)


def save_characters(novel_id: str, chapter_number: int, text: str) -> None:
    _upsert(_character_index(), novel_id, "characters", chapter_number, text)


def save_lore(novel_id: str, chapter_number: int, text: str) -> None:
    _upsert(_lore_index(), novel_id, "lore", chapter_number, text)


def search_index(collection, novel_id: str, query: str, top_k: int = 5) -> str:
    total = collection.count()
    if total == 0:
        return ""
    results = collection.query(
        query_texts=[query],
        n_results=min(top_k, total),
        where={"novel_id": novel_id},
    )
    documents = (results.get("documents") or [[]])[0]
    return "\n\n".join(d for d in documents if d)


def retrieve_story_memory(novel_id: str, query: str, top_k: int = 5) -> str:
    return search_index(_story_index(), novel_id, query, top_k)


def retrieve_character_memory(novel_id: str, query: str, top_k: int = 5) -> str:
    return search_index(_character_index(), novel_id, query, top_k)


def retrieve_lore_memory(novel_id: str, query: str, top_k: int = 5) -> str:
    return search_index(_lore_index(), novel_id, query, top_k)


def retrieve_summary_memory(novel_id: str, query: str, top_k: int = 5) -> str:
    return search_index(_summary_index(), novel_id, query, top_k)


def retrieve_all_memory(novel_id: str, query: str) -> str:
    story = retrieve_story_memory(novel_id, query, top_k=8)
    characters = retrieve_character_memory(novel_id, query, top_k=6)
    lore = retrieve_lore_memory(novel_id, query, top_k=6)
    summaries = retrieve_summary_memory(novel_id, query, top_k=8)
    return f"""
=== STORY ===
{story}

=== CHARACTERS ===
{characters}

=== LORE ===
{lore}

=== SUMMARIES ===
{summaries}
"""
