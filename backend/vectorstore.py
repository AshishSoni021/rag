import os
import chromadb
from embeddings import get_embedding_model

CHROMA_DIR = os.path.join(os.path.dirname(__file__), "chroma_store")
COLLECTION_NAME = "document_chunks"

_client = None
_collection = None


def init_collection():
    """Initialize or load the persistent ChromaDB collection."""
    global _client, _collection
    os.makedirs(CHROMA_DIR, exist_ok=True)
    _client = chromadb.PersistentClient(path=CHROMA_DIR)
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
    if collection.count() == 0:
        return []

    model = get_embedding_model()
    query_embedding = model.embed_query(query_text)

    # Filter by session_id metadata if provided
    where_clause = None
    if session_id:
        where_clause = {"session_id": session_id}

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=min(k, collection.count()),
        where=where_clause,
        include=["documents", "metadatas"],
    )

    output = []
    for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
        output.append({"text": doc, "metadata": meta})
    return output


def clear_collection():
    """Delete all data from the collection (used for re-uploads)."""
    global _collection
    if _client is not None:
        _client.delete_collection(COLLECTION_NAME)
        _collection = _client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
