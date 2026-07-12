import os
import json
import hashlib
import shutil
import uuid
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
from rag_chain import stream_response, check_ollama, DEFAULT_MODEL, condense_query

app = FastAPI(title="Document Intelligence & RAG Clustering Platform")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
SESSIONS_DIR = os.path.join(os.path.dirname(__file__), "sessions")
os.makedirs(SESSIONS_DIR, exist_ok=True)

# In-memory state
_cluster_cache: list[dict] = []
_doc_vectors: list[list[float]] = []    # preserved for re-clustering
_doc_names: list[str] = []              # preserved for re-clustering
_uploaded_hashes: set[str] = set()      # SHA-256 hashes of uploaded PDFs
_current_model: str = DEFAULT_MODEL     # swappable model name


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


def rebuild_state_from_storage():
    """Rebuild in-memory states (hashes, vectors, names, clusters) from storage."""
    global _cluster_cache, _doc_vectors, _doc_names, _uploaded_hashes
    
    if not os.path.exists(UPLOAD_DIR):
        return

    filenames = [f for f in os.listdir(UPLOAD_DIR) if f.lower().endswith(".pdf")]
    if not filenames:
        return

    collection = get_collection()
    import numpy as np

    print(f"[STARTUP] Rebuilding state for {len(filenames)} files...")
    
    for filename in filenames:
        file_path = os.path.join(UPLOAD_DIR, filename)
        # 1. Compute hash to restore session cache
        try:
            h = _file_hash(file_path)
            _uploaded_hashes.add(h)
        except Exception as e:
            print(f"[STARTUP ERROR] Hash failed for {filename}: {e}")
            continue

        # 2. Get embeddings from ChromaDB for this document to calculate mean vector
        try:
            db_res = collection.get(where={"source": filename}, include=["embeddings"])
            embeddings = db_res.get("embeddings", [])
            if embeddings and len(embeddings) > 0:
                arr = np.array(embeddings)
                mean_vec = arr.mean(axis=0).tolist()
                _doc_vectors.append(mean_vec)
                _doc_names.append(filename)
                print(f"[STARTUP] Loaded document vector from Chroma for: {filename} ({len(embeddings)} chunks)")
            else:
                print(f"[STARTUP WARNING] No database chunks found for: {filename}")
        except Exception as e:
            print(f"[STARTUP ERROR] Failed to load embeddings for {filename}: {e}")

    # 3. Recalculate clusters
    if len(_doc_vectors) > 0:
        _cluster_cache = cluster_documents(_doc_vectors, _doc_names)


@app.on_event("startup")
async def startup():
    get_embedding_model()
    init_collection()
    rebuild_state_from_storage()


@app.post("/upload")
async def upload_pdfs(files: list[UploadFile] = File(...), session_id: str | None = None):
    """Upload PDFs → extract, chunk, embed, cluster, index.

    Skips re-embedding if the same PDF was already uploaded in this session.
    """
    global _doc_vectors, _doc_names

    if not files:
        raise HTTPException(status_code=400, detail="No files provided.")
    
    if len(files) > 5:
        raise HTTPException(status_code=400, detail="You can only upload up to 5 files at a time.")

    # Load session files to prevent duplicate uploads in the same session
    session_files = []
    if session_id:
        session_path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
        if os.path.exists(session_path):
            try:
                with open(session_path, "r", encoding="utf-8") as sf:
                    sdata = json.load(sf)
                session_files = sdata.get("files", [])
            except Exception as e:
                print(f"Failed to read session file list: {e}")

    all_chunks = []
    new_doc_vectors = []
    new_doc_names = []
    skipped = []

    embedding_model = get_embedding_model()

    for f in files:
        if not f.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail=f"{f.filename} is not a PDF.")

        # Check session-specific cache
        if f.filename in session_files:
            skipped.append(f.filename)
            continue

        # Save uploaded file
        save_path = os.path.join(UPLOAD_DIR, f.filename)
        with open(save_path, "wb") as buf:
            shutil.copyfileobj(f.file, buf)

        # Check if hash already exists in _uploaded_hashes to skip global re-indexing
        file_hash = _file_hash(save_path)
        _uploaded_hashes.add(file_hash)

        # Extract & chunk
        pages = extract_text(save_path)
        if not pages:
            skipped.append(f.filename)
            continue

        chunks = chunk_documents(pages, f.filename)

        # Embed chunks
        chunk_texts = [c["text"] for c in chunks]
        chunk_embeddings = embed_chunks(chunk_texts, embedding_model)

        # Document-level vector
        doc_vec = compute_document_vector(chunk_embeddings)
        new_doc_vectors.append(doc_vec)
        new_doc_names.append(f.filename)

        for chunk, emb in zip(chunks, chunk_embeddings):
            meta = chunk["metadata"].copy()
            if session_id:
                meta["session_id"] = session_id
            all_chunks.append({
                "id": str(uuid.uuid4()),
                "text": chunk["text"],
                "embedding": emb,
                "metadata": meta,
            })

    # Merge with existing doc vectors
    _doc_vectors.extend(new_doc_vectors)
    _doc_names.extend(new_doc_names)

    # Record files in session JSON on disk
    if session_id and new_doc_names:
        session_path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
        if os.path.exists(session_path):
            try:
                with open(session_path, "r", encoding="utf-8") as sf:
                    sdata = json.load(sf)
                sdata.setdefault("files", [])
                for fname in new_doc_names:
                    if fname not in sdata["files"]:
                        sdata["files"].append(fname)
                with open(session_path, "w", encoding="utf-8") as sf:
                    json.dump(sdata, sf, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f"Failed to save uploaded files to session JSON: {e}")

    # Index new chunks into ChromaDB
    if all_chunks:
        index_chunks(all_chunks)

    # Get clusters dynamically for this session
    session_clusters = []
    if session_id:
        session_path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
        if os.path.exists(session_path):
            try:
                with open(session_path, "r", encoding="utf-8") as sf:
                    sdata = json.load(sf)
                active_files = sdata.get("files", [])
                subset_vectors = []
                subset_names = []
                for vec, name in zip(_doc_vectors, _doc_names):
                    if name in active_files:
                        subset_vectors.append(vec)
                        subset_names.append(name)
                if subset_vectors:
                    session_clusters = cluster_documents(subset_vectors, subset_names)
            except Exception as e:
                print(f"Failed to generate dynamic clusters: {e}")

    return JSONResponse(content={
        "clusters": session_clusters,
        "total_chunks": len(all_chunks),
        "skipped": skipped,
    })


@app.get("/clusters")
async def get_clusters(session_id: str | None = None):
    """Return cluster data filtered dynamically by session_id."""
    if not session_id:
        return JSONResponse(content={"clusters": []})

    session_path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
    if not os.path.exists(session_path):
        return JSONResponse(content={"clusters": []})

    try:
        with open(session_path, "r", encoding="utf-8") as sf:
            sdata = json.load(sf)
        active_files = sdata.get("files", [])
    except Exception as e:
        print(f"Failed to read session file list for clusters: {e}")
        return JSONResponse(content={"clusters": []})

    subset_vectors = []
    subset_names = []
    for vec, name in zip(_doc_vectors, _doc_names):
        if name in active_files:
            subset_vectors.append(vec)
            subset_names.append(name)

    if not subset_vectors:
        return JSONResponse(content={"clusters": []})

    clusters = cluster_documents(subset_vectors, subset_names)
    return JSONResponse(content={"clusters": clusters})


@app.post("/recluster")
async def recluster(req: ReclusterRequest, session_id: str | None = None):
    """Re-run clustering with a different K value for the active session."""
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required for reclustering.")

    session_path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
    if not os.path.exists(session_path):
        raise HTTPException(status_code=404, detail="Session not found.")

    try:
        with open(session_path, "r", encoding="utf-8") as sf:
            sdata = json.load(sf)
        active_files = sdata.get("files", [])
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read session files: {e}")

    subset_vectors = []
    subset_names = []
    for vec, name in zip(_doc_vectors, _doc_names):
        if name in active_files:
            subset_vectors.append(vec)
            subset_names.append(name)

    if not subset_vectors:
        raise HTTPException(status_code=400, detail="No documents uploaded in this session yet.")

    k = max(1, min(req.k, len(subset_vectors)))
    clusters = cluster_documents(subset_vectors, subset_names, k=k)
    return JSONResponse(content={"clusters": clusters})


@app.post("/chat")
async def chat(req: ChatRequest):
    """RAG chat: retrieve chunks, stream LLM response via SSE."""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    ollama_ok, ollama_msg = check_ollama()
    if not ollama_ok:
        raise HTTPException(status_code=503, detail=ollama_msg)

    # Rephrase the user query using history if conversational context exists
    search_query = req.query
    if req.history:
        search_query = condense_query(req.query, req.history, model_name=_current_model)

    results = search(search_query, k=6, session_id=req.session_id)
    if not results:
        raise HTTPException(status_code=404, detail="No documents indexed yet. Upload PDFs first.")

    return EventSourceResponse(stream_response(req.query, results, model_name=_current_model, history=req.history, session_id=req.session_id))


@app.get("/settings")
async def get_settings():
    """Return current settings."""
    return JSONResponse(content={"model_name": _current_model})


@app.post("/settings")
async def update_settings(req: SettingsRequest):
    """Update the LLM model name."""
    global _current_model
    _current_model = req.model_name.strip()
    return JSONResponse(content={"model_name": _current_model, "status": "updated"})


@app.post("/reset")
async def reset():
    """Clear all data and start fresh."""
    global _cluster_cache, _doc_vectors, _doc_names, _uploaded_hashes
    _cluster_cache = []
    _doc_vectors = []
    _doc_names = []
    _uploaded_hashes = set()
    clear_collection()
    
    # Delete physical uploaded files
    if os.path.exists(UPLOAD_DIR):
        for filename in os.listdir(UPLOAD_DIR):
            file_path = os.path.join(UPLOAD_DIR, filename)
            try:
                if os.path.isfile(file_path) or os.path.islink(file_path):
                    os.unlink(file_path)
                elif os.path.isdir(file_path):
                    shutil.rmtree(file_path)
            except Exception as e:
                print(f"Failed to delete {file_path}. Reason: {e}")
                
    # Delete physical sessions
    if os.path.exists(SESSIONS_DIR):
        for filename in os.listdir(SESSIONS_DIR):
            file_path = os.path.join(SESSIONS_DIR, filename)
            try:
                if os.path.isfile(file_path) or os.path.islink(file_path):
                    os.unlink(file_path)
                elif os.path.isdir(file_path):
                    shutil.rmtree(file_path)
            except Exception as e:
                print(f"Failed to delete session {file_path}. Reason: {e}")
                
    return JSONResponse(content={"status": "reset complete"})


@app.get("/files")
async def get_uploaded_files(session_id: str | None = None):
    """Return list of uploaded PDF files for the active session along with chunk counts."""
    import json
    if not os.path.exists(UPLOAD_DIR):
        return JSONResponse(content={"files": []})

    active_files = []
    if session_id:
        session_path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
        if os.path.exists(session_path):
            try:
                with open(session_path, "r", encoding="utf-8") as sf:
                    sdata = json.load(sf)
                active_files = sdata.get("files", [])
            except Exception as e:
                print(f"Failed to read session file list: {e}")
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
    global _cluster_cache, _doc_vectors, _doc_names, _uploaded_hashes
    import json
    
    # 1. Remove filename from the session JSON files list
    if session_id:
        session_path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
        if os.path.exists(session_path):
            try:
                with open(session_path, "r", encoding="utf-8") as sf:
                    sdata = json.load(sf)
                if "files" in sdata:
                    sdata["files"] = [f for f in sdata["files"] if f != filename]
                with open(session_path, "w", encoding="utf-8") as sf:
                    json.dump(sdata, sf, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f"Failed to remove file from session JSON: {e}")

    # 2. Only delete physical file if no other session references it
    other_references = False
    if os.path.exists(SESSIONS_DIR):
        for fname in os.listdir(SESSIONS_DIR):
            if fname.endswith(".json") and fname != f"{session_id}.json":
                try:
                    with open(os.path.join(SESSIONS_DIR, fname), "r", encoding="utf-8") as sf:
                        sdata = json.load(sf)
                    if filename in sdata.get("files", []):
                        other_references = True
                        break
                except Exception:
                    pass

    if not other_references:
        file_path = os.path.join(UPLOAD_DIR, filename)
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception as e:
                print(f"Failed to delete file from disk: {e}")

    # 3. Delete chunks from ChromaDB
    try:
        collection = get_collection()
        if session_id:
            collection.delete(where={"$and": [{"source": filename}, {"session_id": session_id}]})
        else:
            collection.delete(where={"source": filename})
    except Exception as e:
        print(f"Failed to delete Chroma chunks for {filename}: {e}")

    # 4. Rebuild in-memory vectors, names, hashes, and clusters
    _cluster_cache = []
    _doc_vectors = []
    _doc_names = []
    _uploaded_hashes = set()
    rebuild_state_from_storage()
    
    # 5. Get new clusters dynamically for this session
    session_clusters = []
    if session_id:
        session_path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
        if os.path.exists(session_path):
            try:
                with open(session_path, "r", encoding="utf-8") as sf:
                    sdata = json.load(sf)
                active_files = sdata.get("files", [])
                subset_vectors = []
                subset_names = []
                for vec, name in zip(_doc_vectors, _doc_names):
                    if name in active_files:
                        subset_vectors.append(vec)
                        subset_names.append(name)
                if subset_vectors:
                    session_clusters = cluster_documents(subset_vectors, subset_names)
            except Exception as e:
                print(f"Failed to re-cluster: {e}")
    
    return JSONResponse(content={"status": "success", "clusters": session_clusters})


@app.get("/sessions")
async def get_sessions():
    """Return a list of all active chat sessions."""
    import json
    if not os.path.exists(SESSIONS_DIR):
        return JSONResponse(content={"sessions": []})
    
    sessions = []
    for filename in os.listdir(SESSIONS_DIR):
        if filename.endswith(".json"):
            path = os.path.join(SESSIONS_DIR, filename)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    sessions.append({
                        "id": data.get("id"),
                        "title": data.get("title", "Untitled Chat")
                    })
            except Exception as e:
                print(f"Failed to read session file {filename}: {e}")
                
    return JSONResponse(content={"sessions": sessions})


@app.get("/sessions/{session_id}")
async def get_session(session_id: str):
    """Return full message history for a single chat session."""
    import json
    path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Session not found.")
        
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return JSONResponse(content=data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read session: {e}")


@app.post("/sessions")
async def create_session():
    """Create a new chat session on disk."""
    import json
    session_id = str(uuid.uuid4())
    session_data = {
        "id": session_id,
        "title": "New Chat",
        "messages": []
    }
    path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(session_data, f, ensure_ascii=False, indent=2)
        return JSONResponse(content=session_data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create session: {e}")


@app.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    """Delete a chat session file from disk."""
    path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
    if os.path.exists(path):
        try:
            os.remove(path)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to delete session file: {e}")
    else:
        raise HTTPException(status_code=404, detail="Session not found.")
        
    return JSONResponse(content={"status": "success"})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
