import os

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

import numpy as np
from langchain_huggingface import HuggingFaceEmbeddings

_model = None
DEFAULT_MODEL = "all-MiniLM-L6-v2"


def get_embedding_model(model_name: str = DEFAULT_MODEL) -> HuggingFaceEmbeddings:
    """Return a singleton HuggingFace embedding model (runs locally on CPU, offline)."""
    global _model
    if _model is None:
        _model = HuggingFaceEmbeddings(
            model_name=model_name,
            model_kwargs={"device": "cpu", "local_files_only": True},
            encode_kwargs={"normalize_embeddings": True},
        )
    return _model


def embed_chunks(texts: list[str], model: HuggingFaceEmbeddings) -> list[list[float]]:
    """Embed a list of text chunks. Returns list of embedding vectors."""
    return model.embed_documents(texts)


def compute_document_vector(chunk_embeddings: list[list[float]]) -> list[float]:
    """Compute mean embedding across all chunks for one document."""
    arr = np.array(chunk_embeddings)
    mean_vec = arr.mean(axis=0)
    return mean_vec.tolist()
