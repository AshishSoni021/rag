import os
import json
import httpx
from langchain_ollama import ChatOllama
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "ashish-gemma-4")
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
_thinking_cache: dict[str, bool] = {}

SYSTEM_PROMPT = """You are a helpful research assistant. Answer the user's question strictly using the context provided below. If the answer is not in the context, say "I don't have enough information in the uploaded documents to answer that please ask from document."

Structure your response clearly using bullet points, numbered lists, and bold headers where appropriate to make it highly readable and understandable for humans. Always cite your sources inline by referencing the filename and page number (e.g. [2405.01608v1.pdf, Page 1])."""

RAG_TEMPLATE = """Context:
{context}

Question: {question}

Instruction: Answer strictly using the context provided. Cite the source filename and page number for each piece of information you use."""


def get_installed_models() -> list[str]:
    """Return installed Ollama model names, or an empty list if unreachable."""
    try:
        resp = httpx.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
        if resp.status_code == 200:
            return [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
    except Exception:
        pass
    return []


def _is_model_installed(model_name: str, installed_models: list[str]) -> bool:
    """Match exact model name or implicit ':latest' tag."""
    return model_name in installed_models or f"{model_name}:latest" in installed_models


def resolve_default_model() -> str:
    """Resolve DEFAULT_MODEL against installed Ollama models, falling back to first available."""
    installed = get_installed_models()
    if not installed:
        return DEFAULT_MODEL
    if DEFAULT_MODEL in installed:
        return DEFAULT_MODEL
    if f"{DEFAULT_MODEL}:latest" in installed:
        return f"{DEFAULT_MODEL}:latest"
    return installed[0]


def _model_supports_thinking(model_name: str) -> bool:
    """Check and cache whether an Ollama model advertises the 'thinking' capability."""
    if model_name in _thinking_cache:
        return _thinking_cache[model_name]
    supports = False
    try:
        resp = httpx.post(f"{OLLAMA_BASE_URL}/api/show", json={"model": model_name}, timeout=5)
        if resp.status_code == 200:
            supports = "thinking" in resp.json().get("capabilities", [])
    except Exception:
        pass
    _thinking_cache[model_name] = supports
    return supports


def check_ollama(model_name: str | None = None) -> tuple[bool, str]:
    """Check if Ollama is running and optionally verify that model_name is installed."""
    try:
        resp = httpx.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
        if resp.status_code != 200:
            return False, f"Ollama returned status {resp.status_code}."
        models = [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
        if model_name and models and not _is_model_installed(model_name, models):
            return False, (
                f"Model '{model_name}' is not installed in Ollama. "
                f"Available models: {', '.join(models)}"
            )
        return True, "Ollama is running."
    except httpx.ConnectError:
        return False, (
            "Cannot connect to Ollama. Please make sure Ollama is running "
            f"(expected at {OLLAMA_BASE_URL}). "
            f"Install it from https://ollama.com, then run: ollama pull {model_name or DEFAULT_MODEL}"
        )
    except Exception as e:
        return False, f"Error checking Ollama: {e}"


def get_llm(model_name: str | None = None) -> ChatOllama:
    """Create a ChatOllama instance for the specified model."""
    target_model = model_name or DEFAULT_MODEL
    kwargs = {
        "model": target_model,
        "base_url": OLLAMA_BASE_URL,
        "temperature": 0.1,
    }
    if _model_supports_thinking(target_model):
        kwargs["reasoning"] = False
    return ChatOllama(**kwargs)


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


async def condense_query(query: str, history: list[dict], model_name: str | None = None) -> str:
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
        response = await llm.ainvoke(condense_prompt)
        condensed = response.content.strip()
        if not condensed:
            return query
        print(f"[RAG] Rephrased '{query}' -> '{condensed}'")
        return condensed
    except Exception as e:
        print(f"[RAG ERROR] Failed to condense query: {e}")
        return query


async def stream_response(query: str, retrieved_chunks: list[dict], model_name: str | None = None, history: list[dict] | None = None, session_id: str | None = None):
    """Async generator that yields SSE events: tokens + final sources."""
    context = _format_context(retrieved_chunks)
    sources = _format_sources(retrieved_chunks)
    full_response_tokens = []

    try:
        llm = get_llm(model_name)

        # Build message objects directly so literal braces in code/text never trigger template formatting errors
        messages = [SystemMessage(content=SYSTEM_PROMPT)]
        if history:
            for msg in history:
                if msg.get("role") == "user":
                    messages.append(HumanMessage(content=msg.get("content", "")))
                else:
                    messages.append(AIMessage(content=msg.get("content", "")))

        final_prompt = RAG_TEMPLATE.replace("{context}", context).replace("{question}", query)
        messages.append(HumanMessage(content=final_prompt))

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

        # Accumulate the final answer text and persist to session JSON
        assistant_text = "".join(full_response_tokens)
        if session_id and assistant_text.strip():
            try:
                backend_dir = os.path.dirname(__file__)
                session_path = os.path.join(backend_dir, "sessions", f"{session_id}.json")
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

                    if is_first_msg:
                        raw_title = query.strip()
                        sdata["title"] = raw_title[:35] + "..." if len(raw_title) > 35 else raw_title

                    with open(session_path, "w", encoding="utf-8") as sf:
                        json.dump(sdata, sf, ensure_ascii=False, indent=2)
                    print(f"[SESSIONS] Saved message turn to session: {session_id}")
            except Exception as se:
                print(f"[SESSIONS ERROR] Failed to save message turn to disk: {se}")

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
