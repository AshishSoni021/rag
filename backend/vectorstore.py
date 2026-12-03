import os

os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

import chromadb
from chromadb.config import Settings
from embeddings import get_embedding_model

CHROMA_DIR = os.path.join(os.path.dirname(__file__), "chroma_store")
COLLECTION_NAME = "document_chunks"

_client = None
_collection = None


def init_collection():
    """Initialize or load the persistent ChromaDB collection (offline, telemetry disabled)."""
    global _client, _collection
    os.makedirs(CHROMA_DIR, exist_ok=True)
    _client = chromadb.PersistentClient(
        path=CHROMA_DIR,
        settings=Settings(anonymized_telemetry=False),
    )
    _collection = _client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def get_collection():
    """Return the active ChromaDB collection."""
    if _collection is None:
        init_collection()
    return _collection


def index_chunks(chunks: list[dict]):
    """Index chunks into ChromaDB.

    Each chunk dict has: id, text, embedding, metadata.
    """
    collection = get_collection()
    if not chunks:
        return

    collection.upsert(
        ids=[c["id"] for c in chunks],
        documents=[c["text"] for c in chunks],
        embeddings=[c["embedding"] for c in chunks],
        metadatas=[c["metadata"] for c in chunks],
    )


def search(query_text: str, k: int = 4, session_id: str | None = None) -> list[dict]:
    """Similarity search: embed query, find top-k chunks.

    Returns list of {text, metadata} dicts.
    """
    collection = get_collection()
    total_count = collection.count()
    if total_count == 0:
        return []

    where_clause = {"session_id": session_id} if session_id else None
    if where_clause:
        matching = collection.get(where=where_clause, include=[])
        available = len(matching.get("ids", []))
    else:
        available = total_count

    if available == 0:
        return []

    model = get_embedding_model()
    query_embedding = model.embed_query(query_text)

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=min(k, available),
        where=where_clause,
        include=["documents", "metadatas"],
    )

    docs = (results.get("documents") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    output = []
    for doc, meta in zip(docs, metas):
        if meta and meta.get("type") == "chat":
            continue
        output.append({"text": doc, "metadata": meta})
    return output


def clear_collection():
    """Delete all data from the collection (used for re-uploads)."""
    global _collection
    if _client is None:
        init_collection()
    _client.delete_collection(COLLECTION_NAME)
    _collection = _client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )
