import os
import json
import httpx
from langchain_ollama import ChatOllama
from langchain_core.prompts import ChatPromptTemplate

DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "ashish-gemma-4")
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")

SYSTEM_PROMPT = """You are a helpful research assistant. Answer the user's question strictly using the context provided below. If the answer is not in the context, say "I don't have enough information in the uploaded documents to answer that please ask from document."

Structure your response clearly using bullet points, numbered lists, and bold headers where appropriate to make it highly readable and understandable for humans. Always cite your sources inline by referencing the filename and page number (e.g. [2405.01608v1.pdf, Page 1])."""

RAG_TEMPLATE = """Context:
{context}

Question: {question}

Instruction: Answer strictly using the context provided. Cite the source filename and page number for each piece of information you use."""


def check_ollama() -> tuple[bool, str]:
    """Check if Ollama is running and accessible."""
    try:
        resp = httpx.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
        if resp.status_code == 200:
            return True, "Ollama is running."
        return False, f"Ollama returned status {resp.status_code}."
    except httpx.ConnectError:
        return False, (
            "Cannot connect to Ollama. Please make sure Ollama is running "
            f"(expected at {OLLAMA_BASE_URL}). "
            f"Install it from https://ollama.com, then run: ollama pull {DEFAULT_MODEL}"
        )
    except Exception as e:
        return False, f"Error checking Ollama: {e}"


def get_llm(model_name: str | None = None) -> ChatOllama:
    """Create a ChatOllama instance for the specified model."""
    return ChatOllama(
        model=model_name or DEFAULT_MODEL,
        base_url=OLLAMA_BASE_URL,
        temperature=0.1,
    )


def _format_context(chunks: list[dict]) -> str:
    """Format retrieved chunks into a context string with source attribution."""
    parts = []
    for i, chunk in enumerate(chunks, 1):
        source = chunk["metadata"].get("source", "unknown")
        page = chunk["metadata"].get("page", "?")
        parts.append(f"[Source {i}: {source}, Page {page}]\n{chunk['text']}")
    return "\n\n---\n\n".join(parts)


def _format_sources(chunks: list[dict]) -> list[dict]:
    """Extract source metadata for citation badges."""
    seen = set()
    sources = []
    for chunk in chunks:
        key = (chunk["metadata"].get("source", ""), chunk["metadata"].get("page", ""))
        if key not in seen:
            seen.add(key)
            sources.append({"source": key[0], "page": key[1]})
    return sources


def condense_query(query: str, history: list[dict], model_name: str | None = None) -> str:
    """Rephrase the follow-up query and history into a standalone search query."""
    if not history:
        return query

    # Format history into text (limit to last 5 turns to be fast and compact)
    history_parts = []
    for msg in history[-5:]:
        role = "User" if msg["role"] == "user" else "Assistant"
        history_parts.append(f"{role}: {msg['content']}")
    history_text = "\n".join(history_parts)

    condense_prompt = f"""Given the following chat history and a follow-up question, rephrase the follow-up question to be a standalone question that can be used for semantic search. The standalone question must include necessary context (like terms or topic being discussed) from the history.
Do NOT answer the question. Return ONLY the standalone question itself and nothing else.

Chat History:
{history_text}

Follow-up Question: {query}
Standalone Question:"""

    try:
        llm = get_llm(model_name)
        response = llm.invoke(condense_prompt)
        condensed = response.content.strip()
        print(f"[RAG] Rephrased '{query}' -> '{condensed}'")
        return condensed
    except Exception as e:
        print(f"[RAG ERROR] Failed to condense query: {e}")
        return query


async def stream_response(query: str, retrieved_chunks: list[dict], model_name: str | None = None, history: list[dict] = None, session_id: str | None = None):
    """Async generator that yields SSE events: tokens + final sources."""
    context = _format_context(retrieved_chunks)
    sources = _format_sources(retrieved_chunks)
    full_response_tokens = []

    try:
        llm = get_llm(model_name)

        # Build conversation history message list
        prompt_messages = [("system", SYSTEM_PROMPT)]
        if history:
            for msg in history:
                role = "human" if msg["role"] == "user" else "ai"
                prompt_messages.append((role, msg["content"]))
        
        # Add final human message with retrieved context
        prompt_messages.append(("human", RAG_TEMPLATE))

        prompt = ChatPromptTemplate.from_messages(prompt_messages)
        messages = prompt.format_messages(context=context, question=query)

        # Stream tokens
        async for chunk in llm.astream(messages):
            token = chunk.content
            if token:
                full_response_tokens.append(token)
                yield {
                    "event": "token",
                    "data": json.dumps({"token": token}),
                }

        # Send sources as final event
        yield {
            "event": "sources",
            "data": json.dumps({"sources": sources}),
        }

        # Accumulate the final answer text
        assistant_text = "".join(full_response_tokens)

        # 1. Update session JSON file on disk
        if session_id:
            try:
                BACKEND_DIR = os.path.dirname(__file__)
                sessions_dir = os.path.join(BACKEND_DIR, "sessions")
                session_path = os.path.join(sessions_dir, f"{session_id}.json")
                if os.path.exists(session_path):
                    with open(session_path, "r", encoding="utf-8") as sf:
                        sdata = json.load(sf)
                    
                    is_first_msg = len(sdata.get("messages", [])) == 0
                    
                    sdata.setdefault("messages", []).append({
                        "role": "user",
                        "content": query
                    })
                    sdata.setdefault("messages", []).append({
                        "role": "assistant",
                        "content": assistant_text,
                        "sources": sources
                    })
                    
                    # Auto update title if first message
                    if is_first_msg:
                        raw_title = query.strip()
                        if len(raw_title) > 35:
                            sdata["title"] = raw_title[:35] + "..."
                        else:
                            sdata["title"] = raw_title
                            
                    with open(session_path, "w", encoding="utf-8") as sf:
                        json.dump(sdata, sf, ensure_ascii=False, indent=2)
                    print(f"[SESSIONS] Saved message turn to session: {session_id}")
            except Exception as se:
                print(f"[SESSIONS ERROR] Failed to save message turn to disk: {se}")

        # 2. Index this chat turn into ChromaDB for long-term episodic RAG memory!
        try:
            from embeddings import get_embedding_model
            from vectorstore import index_chunks
            import uuid
            
            mem_text = f"User Question: {query}\nAI Answer: {assistant_text}"
            emb_model = get_embedding_model()
            emb = emb_model.embed_query(mem_text)
            
            # Find the title of this session for metadata referencing
            session_title = "Chat History"
            if session_id:
                sessions_dir = os.path.join(os.path.dirname(__file__), "sessions")
                session_path = os.path.join(sessions_dir, f"{session_id}.json")
                if os.path.exists(session_path):
                    with open(session_path, "r", encoding="utf-8") as sf:
                        sdata = json.load(sf)
                        session_title = sdata.get("title", "Chat History")

            chunk = {
                "id": f"chat-{uuid.uuid4()}",
                "text": mem_text,
                "embedding": emb,
                "metadata": {
                    "source": f"Chat Session: {session_title}",
                    "type": "chat",
                    "session_id": session_id,
                    "page": 1
                }
            }
            index_chunks([chunk])
            print(f"[MEMORY] Indexed chat turn for long-term memory. Title: '{session_title}'")
        except Exception as me:
            print(f"[MEMORY ERROR] Failed to index chat turn: {me}")

    except Exception as e:
        error_msg = str(e)
        print(f"[RAG ERROR] {error_msg}")
        yield {
            "event": "error",
            "data": json.dumps({"error": error_msg}),
        }

    yield {
        "event": "done",
        "data": json.dumps({"status": "complete"}),
    }
