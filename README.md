# DocIntel — Document Intelligence & RAG Clustering Platform

A local-first web app for uploading PDFs, clustering documents by topic, and chatting with your documents using RAG (Retrieval-Augmented Generation). Everything runs on your machine — no cloud APIs, no API keys.

---

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Installation](#installation)
3. [Running the App](#running-the-app)
4. [How to Use](#how-to-use)
5. [API Reference](#api-reference)
6. [Project Structure](#project-structure)
7. [Configuration](#configuration)
8. [Troubleshooting](#troubleshooting)

---

## Prerequisites

Before you start, make sure you have these installed:

| Tool | Required Version | Check Command | Install Link |
|------|-----------------|---------------|--------------|
| **Python** | 3.10+ | `python --version` | [python.org](https://python.org) |
| **Node.js** | 18+ | `node --version` | [nodejs.org](https://nodejs.org) |
| **Ollama** | Any | `ollama --version` | [ollama.com](https://ollama.com) |

### Pull an LLM Model (One-Time Setup)

Ollama needs at least one model downloaded. Run one of these:

```bash
# Recommended (good balance of quality and speed)
ollama pull llama3.1:8b

# Alternatives
ollama pull mistral        # Faster, smaller
ollama pull qwen2.5        # Good multilingual support
ollama pull phi3            # Very lightweight
```

> **Tip:** The first model download may take several minutes (4–8 GB). After that, it's cached locally.

---

## Installation

### 1. Clone / Navigate to the project

```bash
cd d:/vscode/college/5thsem/pro1
```

### 2. Install Backend Dependencies

```bash
cd backend
pip install -r requirements.txt
```

This downloads ~200 MB of packages (including PyTorch, sentence-transformers, ChromaDB). It takes 2–5 minutes on a typical connection.

### 3. Install Frontend Dependencies

```bash
cd ../frontend
npm install
```

---

## Running the App

You need **three terminals** running simultaneously:

### Terminal 1 — Start Ollama

```bash
ollama serve
```

> If Ollama is already running (e.g., system service), skip this step.

### Terminal 2 — Start the Backend

```bash
cd backend
python main.py
```

You'll see:
```
INFO:     Uvicorn running on http://0.0.0.0:8000
INFO:     Application startup complete.
```

> **First startup** takes ~30 seconds while it downloads the embedding model (~80 MB, one-time only).

### Terminal 3 — Start the Frontend

```bash
cd frontend
npm run dev
```

You'll see:
```
VITE v8.x.x  ready in XXXms
➜  Local:   http://localhost:5173/
```

### Open the App

Open your browser and go to: **http://localhost:5173**

---

## How to Use

### Step 1: Upload PDFs

1. **Drag and drop** PDF files onto the upload zone, or **click** it to browse.
2. You can upload multiple PDFs at once.
3. The system will:
   - Extract text from each PDF
   - Split text into chunks (1000 chars each)
   - Generate embeddings using a local AI model
   - Cluster documents by topic similarity
   - Index all chunks for search

4. You'll see a **progress indicator** for each file.
5. If you re-upload the same PDF, it's automatically skipped (cached by file hash).

### Step 2: View Document Clusters

After upload, the **scatter plot** on the left shows your documents positioned by topic similarity:

- **Each dot** = one document
- **Color** = cluster group (documents about similar topics share a color)
- **Hover** over a dot to see the filename
- Documents closer together are more topically similar

#### Re-Clustering

If you want to change how many groups the documents are split into:

1. Set the **K** value (number of clusters) using the input field below the plot
2. Click **Re-cluster**
3. The plot updates instantly with new cluster assignments

### Step 3: Chat with Your Documents (RAG)

This is the core feature. On the right panel:

1. **Type a question** about your uploaded documents in the chat input
2. Press **Enter** or click the send button
3. The system will:
   - Find the most relevant text chunks from your documents (top 4)
   - Send them + your question to the local LLM
   - Stream the answer token-by-token in real-time

4. **Citations** appear as badges below each answer, showing which file and page the information came from (e.g., `Paper_A.pdf · p.3`)

#### What makes this RAG (Retrieval-Augmented Generation)?

```
Your Question
     ↓
[1] Embed your question using the same embedding model
     ↓
[2] Search ChromaDB for the 4 most similar text chunks
     ↓
[3] Feed those chunks + your question to the LLM
     ↓
[4] LLM generates an answer grounded in the retrieved chunks
     ↓
Streamed Answer + Source Citations
```

The LLM only uses information from your documents. If the answer isn't in the documents, it will say so.

### Step 4: Settings (Optional)

Click the **gear icon** (⚙) in the header to:

- **Change the LLM model**: Type a different Ollama model name (e.g., `mistral`, `phi3`) and save
- The model must already be pulled via `ollama pull <name>`
- Changes take effect on the next chat message

---

## API Reference

The backend runs on `http://localhost:8000`. Interactive docs at `http://localhost:8000/docs`.

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/upload` | Upload PDFs (multipart form) → returns cluster data |
| `GET` | `/clusters` | Get cached cluster data |
| `POST` | `/recluster` | Re-run K-Means with `{"k": N}` |
| `POST` | `/chat` | Send `{"query": "..."}` → SSE stream of tokens + sources |
| `GET` | `/settings` | Get current model name |
| `POST` | `/settings` | Set model name `{"model_name": "..."}` |
| `POST` | `/reset` | Clear all data and start fresh |

### Example: Upload via curl

```bash
curl -X POST http://localhost:8000/upload \
  -F "files=@paper1.pdf" \
  -F "files=@paper2.pdf"
```

### Example: Chat via curl

```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"query": "What is the main finding?"}'
```

---

## Project Structure

```
pro1/
├── backend/
│   ├── main.py              # FastAPI app, all endpoints
│   ├── ingestion.py          # PDF parsing + text chunking
│   ├── embeddings.py         # Local embedding model (all-MiniLM-L6-v2)
│   ├── clustering.py         # K-Means + PCA → 2D scatter data
│   ├── vectorstore.py        # ChromaDB vector store
│   ├── rag_chain.py          # Ollama LLM + RAG prompt + SSE streaming
│   ├── requirements.txt      # Python dependencies
│   ├── uploads/              # Saved PDFs (auto-created)
│   └── chroma_store/         # Vector DB storage (auto-created)
├── frontend/
│   ├── src/
│   │   ├── App.jsx           # Main layout (two-panel)
│   │   ├── index.css         # Full design system
│   │   └── components/
│   │       ├── UploadZone.jsx    # PDF drag-and-drop upload
│   │       ├── ClusterPlot.jsx   # Recharts scatter plot
│   │       ├── ChatWindow.jsx    # Streaming chat + citations
│   │       └── SettingsPanel.jsx # Model swap settings
│   └── package.json
├── agent.md                  # Project specification
├── .gitignore
└── README.md                 # ← This file
```

---

## Configuration

All configuration is via environment variables or the settings panel:

| Setting | Default | How to Change |
|---------|---------|---------------|
| LLM Model | `llama3.1:8b` | Settings panel in UI, or `OLLAMA_MODEL` env var |
| Ollama URL | `http://localhost:11434` | `OLLAMA_BASE_URL` env var |
| Backend Port | `8000` | Edit `main.py` last line |
| Frontend Port | `5173` | `npm run dev -- --port 3000` |
| Chunk Size | `1000` | Edit `ingestion.py` |
| Chunk Overlap | `200` | Edit `ingestion.py` |
| Top-K Retrieval | `4` | Edit `vectorstore.py` |
| Default K (clusters) | `min(3, num_docs)` | Edit `clustering.py` |

---

## Troubleshooting

### "Cannot connect to Ollama"
```
ollama serve
```
Make sure Ollama is running before starting the backend.

### "Model not found"
```
ollama pull llama3.1:8b
```
Pull the model first. Check available models with `ollama list`.

### Backend startup is slow (~30s first time)
The embedding model (`all-MiniLM-L6-v2`, ~80 MB) is downloaded on first run. Subsequent starts are fast.

### Frontend shows CORS error
Make sure the backend is running on port 8000. The CORS config only allows `http://localhost:5173`.

### PDF upload fails with empty text
Some PDFs are image-only (scanned). This tool extracts text, not OCR. Use text-based PDFs.

### Out of memory
- Use a smaller LLM: `ollama pull phi3` (2.7 GB)
- The embedding model runs fine on 4 GB RAM
- ChromaDB storage grows with number of chunks

### Port already in use
```bash
# Kill process on port 8000 (Windows)
netstat -ano | findstr :8000
taskkill /PID <PID> /F
```
