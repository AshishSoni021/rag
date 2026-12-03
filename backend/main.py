import os
import json
import hashlib
import shutil
import uuid
import numpy as np
from contextlib import asynccontextmanager
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse
from pydantic import BaseModel
from typing import Optional

from ingestion import extract_text, chunk_documents
from embeddings import get_embedding_model, embed_chunks, compute_document_vector
from clustering import cluster_documents
from vectorstore import init_collection, index_chunks, search, clear_collection, get_collection
from rag_chain import (
    stream_response,
    check_ollama,
    DEFAULT_MODEL,
    condense_query,
    get_installed_models,
    resolve_default_model,
)

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
SESSIONS_DIR = os.path.join(os.path.dirname(__file__), "sessions")
os.makedirs(SESSIONS_DIR, exist_ok=True)

# In-memory state
_cluster_cache: list[dict] = []
_doc_vectors: dict[str, list[float]] = {}  # filename -> mean vector
_uploaded_hashes: set[str] = set()         # SHA-256 hashes of uploaded PDFs
_current_model: str = DEFAULT_MODEL        # swappable model name


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _current_model
    get_embedding_model()
    init_collection()
    rebuild_state_from_storage()
    _current_model = resolve_default_model()
    yield


app = FastAPI(title="Document Intelligence & RAG Clustering Platform", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    query: str
    history: list[dict] = []
    session_id: Optional[str] = None


class ReclusterRequest(BaseModel):
    k: int


class SettingsRequest(BaseModel):
    model_name: str


class RenameRequest(BaseModel):
    title: str


def _file_hash(path: str) -> str:
    """Compute SHA-256 hash of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_session(session_id: str) -> dict | None:
    """Read a session JSON file by ID, returning None if missing or unreadable."""
    path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as sf:
            return json.load(sf)
    except Exception as e:
        print(f"Failed to read session {session_id}: {e}")
        return None


def _write_session(session_id: str, data: dict) -> None:
    path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
    with open(path, "w", encoding="utf-8") as sf:
        json.dump(data, sf, ensure_ascii=False, indent=2)


def _is_file_referenced_by_other_session(filename: str, exclude_session_id: str | None = None) -> bool:
    """Return True if any session (other than exclude_session_id) references filename."""
    if not os.path.exists(SESSIONS_DIR):
        return False
    exclude_file = f"{exclude_session_id}.json" if exclude_session_id else None
    for fname in os.listdir(SESSIONS_DIR):
        if fname.endswith(".json") and fname != exclude_file:
            try:
                with open(os.path.join(SESSIONS_DIR, fname), "r", encoding="utf-8") as sf:
                    sdata = json.load(sf)
                if filename in sdata.get("files", []):
                    return True
            except Exception:
                pass
    return False


def _get_session_clusters(session_id: str | None, k: int | None = None) -> list[dict]:
    """Compute clusters for the documents in session_id (or all documents if session_id is None)."""
    if session_id:
        sdata = _read_session(session_id)
        if not sdata:
            return []
        active_files = sdata.get("files", [])
        names = [name for name in active_files if name in _doc_vectors]
    else:
        names = list(_doc_vectors.keys())

    if not names:
        return []
    vectors = [_doc_vectors[name] for name in names]
    return cluster_documents(vectors, names, k=k)


def rebuild_state_from_storage():
    """Rebuild in-memory states (hashes, vectors, names, clusters) from storage."""
    global _cluster_cache, _doc_vectors, _uploaded_hashes
    _cluster_cache = []
    _doc_vectors = {}
    _uploaded_hashes = set()

    if not os.path.exists(UPLOAD_DIR):
        return

    filenames = [f for f in os.listdir(UPLOAD_DIR) if f.lower().endswith(".pdf")]
    if not filenames:
        return

    collection = get_collection()
    print(f"[STARTUP] Rebuilding state for {len(filenames)} files...")

    for filename in filenames:
        file_path = os.path.join(UPLOAD_DIR, filename)
        try:
            _uploaded_hashes.add(_file_hash(file_path))
        except Exception as e:
            print(f"[STARTUP ERROR] Hash failed for {filename}: {e}")
            continue

        try:
            db_res = collection.get(where={"source": filename}, include=["embeddings"])
            embeddings = db_res.get("embeddings")
            if embeddings is not None and len(embeddings) > 0:
                arr = np.array(embeddings)
                _doc_vectors[filename] = arr.mean(axis=0).tolist()
                print(f"[STARTUP] Loaded document vector from Chroma for: {filename} ({len(embeddings)} chunks)")
            else:
                print(f"[STARTUP WARNING] No database chunks found for: {filename}")
        except Exception as e:
            print(f"[STARTUP ERROR] Failed to load embeddings for {filename}: {e}")

    if _doc_vectors:
        _cluster_cache = cluster_documents(list(_doc_vectors.values()), list(_doc_vectors.keys()))


@app.post("/upload")
async def upload_pdfs(files: list[UploadFile] = File(...), session_id: str | None = None):
    """Upload PDFs → extract, chunk, embed, cluster, index."""
    session_id = session_id or None

    if not files:
        raise HTTPException(status_code=400, detail="No files provided.")

    if len(files) > 5:
        raise HTTPException(status_code=400, detail="You can only upload up to 5 files at a time.")

    session_data = _read_session(session_id) if session_id else None
    session_files = session_data.get("files", []) if session_data else []

    all_chunks = []
    new_doc_names = []
    skipped = []
    failed_files = []

    embedding_model = get_embedding_model()

    for f in files:
        safe_name = os.path.basename(f.filename or "").strip()
        if not safe_name or not safe_name.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail=f"{f.filename} is not a PDF.")

        if safe_name in session_files:
            skipped.append(safe_name)
            continue

        save_path = os.path.join(UPLOAD_DIR, safe_name)
        with open(save_path, "wb") as buf:
            shutil.copyfileobj(f.file, buf)

        try:
            pages = extract_text(save_path)
            chunks = chunk_documents(pages, safe_name) if pages else []
        except Exception as e:
            print(f"Failed to parse PDF {safe_name}: {e}")
            if not _is_file_referenced_by_other_session(safe_name, session_id) and os.path.exists(save_path):
                os.remove(save_path)
            failed_files.append(safe_name)
            continue

        if not pages or not chunks:
            if not _is_file_referenced_by_other_session(safe_name, session_id) and os.path.exists(save_path):
                os.remove(save_path)
            skipped.append(safe_name)
            continue

        _uploaded_hashes.add(_file_hash(save_path))

        chunk_texts = [c["text"] for c in chunks]
        chunk_embeddings = embed_chunks(chunk_texts, embedding_model)
        _doc_vectors[safe_name] = compute_document_vector(chunk_embeddings)
        new_doc_names.append(safe_name)

        for chunk, emb in zip(chunks, chunk_embeddings):
            meta = chunk["metadata"].copy()
            meta["type"] = "document"
            if session_id:
                meta["session_id"] = session_id
            all_chunks.append({
                "id": str(uuid.uuid4()),
                "text": chunk["text"],
                "embedding": emb,
                "metadata": meta,
            })

    if failed_files and not new_doc_names and not skipped:
        raise HTTPException(status_code=400, detail=f"Failed to read PDF(s): {', '.join(failed_files)}")

    if session_id and new_doc_names and session_data is not None:
        session_data.setdefault("files", [])
        for fname in new_doc_names:
            if fname not in session_data["files"]:
                session_data["files"].append(fname)
        try:
            _write_session(session_id, session_data)
        except Exception as e:
            print(f"Failed to save uploaded files to session JSON: {e}")

    if all_chunks:
        index_chunks(all_chunks)

    clusters = _get_session_clusters(session_id)

    return JSONResponse(content={
        "clusters": clusters,
        "total_chunks": len(all_chunks),
        "skipped": skipped,
    })


@app.get("/clusters")
async def get_clusters(session_id: str | None = None):
    """Return cluster data filtered dynamically by session_id."""
    session_id = session_id or None
    if not session_id:
        return JSONResponse(content={"clusters": []})
    return JSONResponse(content={"clusters": _get_session_clusters(session_id)})


@app.post("/recluster")
async def recluster(req: ReclusterRequest, session_id: str | None = None):
    """Re-run clustering with a different K value for the active session."""
    session_id = session_id or None
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required for reclustering.")

    if not _read_session(session_id):
        raise HTTPException(status_code=404, detail="Session not found.")

    clusters = _get_session_clusters(session_id, k=req.k)
    if not clusters:
        raise HTTPException(status_code=400, detail="No documents uploaded in this session yet.")

    return JSONResponse(content={"clusters": clusters})


@app.post("/chat")
async def chat(req: ChatRequest):
    """RAG chat: retrieve chunks, stream LLM response via SSE."""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    session_id = req.session_id or None

    ollama_ok, ollama_msg = check_ollama(_current_model)
    if not ollama_ok:
        raise HTTPException(status_code=503, detail=ollama_msg)

    search_query = req.query
    if req.history:
        search_query = await condense_query(req.query, req.history, model_name=_current_model)

    results = search(search_query, k=6, session_id=session_id)
    if not results:
        raise HTTPException(status_code=404, detail="No documents indexed yet. Upload PDFs first.")

    return EventSourceResponse(
        stream_response(req.query, results, model_name=_current_model, history=req.history, session_id=session_id)
    )


@app.get("/settings")
async def get_settings():
    """Return current settings and installed Ollama models."""
    return JSONResponse(content={
        "model_name": _current_model,
        "available_models": get_installed_models(),
    })


@app.post("/settings")
async def update_settings(req: SettingsRequest):
    """Update the LLM model name."""
    global _current_model
    model_name = req.model_name.strip()
    if not model_name:
        raise HTTPException(status_code=400, detail="Model name cannot be empty.")
    _current_model = model_name
    return JSONResponse(content={"model_name": _current_model, "status": "updated"})


@app.post("/reset")
async def reset():
    """Clear all data and start fresh."""
    global _cluster_cache, _doc_vectors, _uploaded_hashes
    _cluster_cache = []
    _doc_vectors = {}
    _uploaded_hashes = set()
    clear_collection()

    for directory in (UPLOAD_DIR, SESSIONS_DIR):
        if os.path.exists(directory):
            for filename in os.listdir(directory):
                file_path = os.path.join(directory, filename)
                try:
                    if os.path.isfile(file_path) or os.path.islink(file_path):
                        os.unlink(file_path)
                    elif os.path.isdir(file_path):
                        shutil.rmtree(file_path)
                except Exception as e:
                    print(f"Failed to delete {file_path}. Reason: {e}")

    return JSONResponse(content={"status": "reset complete"})


@app.get("/files")
async def get_uploaded_files(session_id: str | None = None):
    """Return list of uploaded PDF files for the active session along with chunk counts."""
    session_id = session_id or None
    if not os.path.exists(UPLOAD_DIR):
        return JSONResponse(content={"files": []})

    if session_id:
        sdata = _read_session(session_id)
        active_files = sdata.get("files", []) if sdata else []
    else:
        active_files = [f for f in os.listdir(UPLOAD_DIR) if f.lower().endswith(".pdf")]

    collection = get_collection()
    files_info = []

    for filename in active_files:
        if not os.path.exists(os.path.join(UPLOAD_DIR, filename)):
            continue
        try:
            if session_id:
                db_res = collection.get(where={"$and": [{"source": filename}, {"session_id": session_id}]})
            else:
                db_res = collection.get(where={"source": filename})
            chunk_count = len(db_res.get("ids", []))
        except Exception as e:
            print(f"Failed to query chunk count for {filename}: {e}")
            chunk_count = 0
        files_info.append({"name": filename, "chunks": chunk_count})

    return JSONResponse(content={"files": files_info})


@app.delete("/files/{filename}")
async def delete_file(filename: str, session_id: str | None = None):
    """Delete a single document from uploads directory and ChromaDB, and re-cluster."""
    session_id = session_id or None
    safe_name = os.path.basename(filename)

    if session_id:
        sdata = _read_session(session_id)
        if sdata is not None and "files" in sdata:
            sdata["files"] = [f for f in sdata["files"] if f != safe_name]
            try:
                _write_session(session_id, sdata)
            except Exception as e:
                print(f"Failed to remove file from session JSON: {e}")

    if not _is_file_referenced_by_other_session(safe_name, session_id):
        file_path = os.path.join(UPLOAD_DIR, safe_name)
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception as e:
                print(f"Failed to delete file from disk: {e}")

    try:
        collection = get_collection()
        if session_id:
            collection.delete(where={"$and": [{"source": safe_name}, {"session_id": session_id}]})
        else:
            collection.delete(where={"source": safe_name})
    except Exception as e:
        print(f"Failed to delete Chroma chunks for {safe_name}: {e}")

    rebuild_state_from_storage()
    session_clusters = _get_session_clusters(session_id)
    return JSONResponse(content={"status": "success", "clusters": session_clusters})


@app.get("/sessions")
async def get_sessions():
    """Return a list of all active chat sessions sorted newest first."""
    if not os.path.exists(SESSIONS_DIR):
        return JSONResponse(content={"sessions": []})

    entries = []
    for filename in os.listdir(SESSIONS_DIR):
        if filename.endswith(".json"):
            path = os.path.join(SESSIONS_DIR, filename)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                entries.append((
                    os.path.getmtime(path),
                    {
                        "id": data.get("id"),
                        "title": data.get("title", "Untitled Chat"),
                    },
                ))
            except Exception as e:
                print(f"Failed to read session file {filename}: {e}")

    entries.sort(key=lambda item: item[0], reverse=True)
    return JSONResponse(content={"sessions": [item[1] for item in entries]})


@app.get("/sessions/{session_id}")
async def get_session(session_id: str):
    """Return full message history for a single chat session."""
    data = _read_session(session_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    return JSONResponse(content=data)


@app.post("/sessions")
async def create_session():
    """Create a new chat session on disk."""
    session_id = str(uuid.uuid4())
    session_data = {
        "id": session_id,
        "title": "New Chat",
        "messages": [],
        "files": [],
    }
    try:
        _write_session(session_id, session_data)
        return JSONResponse(content=session_data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create session: {e}")


@app.put("/sessions/{session_id}")
async def rename_session(session_id: str, req: RenameRequest):
    """Rename an existing chat session."""
    new_title = req.title.strip()
    if not new_title:
        raise HTTPException(status_code=400, detail="Title cannot be empty.")

    data = _read_session(session_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Session not found.")

    data["title"] = new_title
    try:
        _write_session(session_id, data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to rename session: {e}")

    return JSONResponse(content={"id": data.get("id", session_id), "title": data["title"]})


@app.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    """Delete a chat session, its Chroma chunks, and unreferenced uploaded files."""
    path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Session not found.")

    sdata = _read_session(session_id)
    session_files = sdata.get("files", []) if sdata else []

    try:
        os.remove(path)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete session file: {e}")

    try:
        collection = get_collection()
        collection.delete(where={"session_id": session_id})
    except Exception as e:
        print(f"Failed to delete Chroma chunks for session {session_id}: {e}")

    for fname in session_files:
        if not _is_file_referenced_by_other_session(fname):
            fpath = os.path.join(UPLOAD_DIR, os.path.basename(fname))
            if os.path.exists(fpath):
                try:
                    os.remove(fpath)
                except Exception as e:
                    print(f"Failed to delete unreferenced file {fname}: {e}")

    rebuild_state_from_storage()
    return JSONResponse(content={"status": "success"})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
