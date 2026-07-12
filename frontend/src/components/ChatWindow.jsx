import { useState, useRef, useEffect } from 'react';
import { MessageSquare, Send, FileText, Bot, User, Upload, Search, Zap, Plus, Trash2, FolderOpen, Edit3 } from 'lucide-react';

const API_URL = 'http://localhost:8000';

const escapeHTML = (str) => {
  if (!str) return '';
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
};

const formatMessageContent = (text) => {
  if (!text) return '';
  
  let html = escapeHTML(text);
  
  // 1. Bold: **text**
  html = html.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
  
  // 2. Inline code: `text`
  html = html.replace(/`([^`]+)`/g, '<code style="background:rgba(124,92,252,0.15);padding:1px 6px;border-radius:4px;font-size:0.82em;font-family:monospace;">$1</code>');

  // 3. Parse line-by-line for lists and headers
  const lines = html.split('\n');
  let inUl = false;
  let inOl = false;
  const out = [];

  for (const line of lines) {
    const trimmed = line.trim();

    // Headers: ### or ##
    if (/^#{1,3}\s+/.test(trimmed)) {
      if (inUl) { out.push('</ul>'); inUl = false; }
      if (inOl) { out.push('</ol>'); inOl = false; }
      const content = trimmed.replace(/^#{1,3}\s+/, '');
      out.push(`<p style="font-weight:600;font-size:0.95em;margin:0.6rem 0 0.3rem;color:var(--text-primary);">${content}</p>`);
      continue;
    }

    // Unordered list: * or -
    if (/^[*-]\s+/.test(trimmed)) {
      if (inOl) { out.push('</ol>'); inOl = false; }
      if (!inUl) { inUl = true; out.push('<ul style="margin:0.25rem 0 0.5rem 1.25rem;list-style:disc;">'); }
      out.push(`<li style="margin-bottom:0.2rem;">${trimmed.replace(/^[*-]\s+/, '')}</li>`);
      continue;
    }

    // Ordered list: 1. 2. etc.
    if (/^\d+\.\s+/.test(trimmed)) {
      if (inUl) { out.push('</ul>'); inUl = false; }
      if (!inOl) { inOl = true; out.push('<ol style="margin:0.25rem 0 0.5rem 1.25rem;">'); }
      out.push(`<li style="margin-bottom:0.2rem;">${trimmed.replace(/^\d+\.\s+/, '')}</li>`);
      continue;
    }

    // Regular line — close any open lists
    if (inUl) { out.push('</ul>'); inUl = false; }
    if (inOl) { out.push('</ol>'); inOl = false; }

    if (trimmed === '') {
      out.push('<div style="height:6px;"></div>');
    } else {
      out.push(`<p style="margin-bottom:0.35rem;line-height:1.6;">${line}</p>`);
    }
  }

  if (inUl) out.push('</ul>');
  if (inOl) out.push('</ol>');
  return out.join('');
};

export default function ChatWindow({ hasDocuments, activeSessionId, setActiveSessionId }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [sessions, setSessions] = useState([]);
  const [editingSessionId, setEditingSessionId] = useState(null);
  const [renameTitle, setRenameTitle] = useState('');
  const [showSidebar, setShowSidebar] = useState(true);
  const messagesEndRef = useRef(null);

  // Load sessions list from disk
  const loadSessions = async (selectLatest = false) => {
    try {
      const res = await fetch(`${API_URL}/sessions`);
      if (res.ok) {
        const data = await res.json();
        const loaded = data.sessions || [];
        setSessions(loaded);
        if (loaded.length > 0) {
          if (selectLatest || !activeSessionId) {
            setActiveSessionId(loaded[0].id);
          }
        } else {
          handleCreateSession();
        }
      }
    } catch (err) {
      console.error("Failed to load sessions:", err);
    }
  };

  // Initial load
  useEffect(() => {
    loadSessions();
  }, []);

  // Fetch message log when active session changes
  useEffect(() => {
    if (activeSessionId) {
      fetch(`${API_URL}/sessions/${activeSessionId}`)
        .then(res => {
          if (res.ok) return res.json();
          throw new Error("Failed to load session messages");
        })
        .then(data => {
          setMessages(data.messages || []);
        })
        .catch(err => {
          console.error(err);
          setMessages([]);
        });
    } else {
      setMessages([]);
    }
  }, [activeSessionId]);

  const handleCreateSession = async () => {
    try {
      const res = await fetch(`${API_URL}/sessions`, { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        setSessions(prev => [data, ...prev]);
        setActiveSessionId(data.id);
      }
    } catch (err) {
      console.error("Failed to create session:", err);
    }
  };

  const handleDeleteSession = async (e, id) => {
    e.stopPropagation();
    if (!window.confirm("Delete this chat session? All its messages and file associations will be removed.")) return;
    try {
      const res = await fetch(`${API_URL}/sessions/${id}`, { method: 'DELETE' });
      if (res.ok) {
        const updated = sessions.filter(s => s.id !== id);
        setSessions(updated);
        if (activeSessionId === id) {
          if (updated.length > 0) {
            setActiveSessionId(updated[0].id);
          } else {
            setActiveSessionId(null);
            handleCreateSession();
          }
        }
      }
    } catch (err) {
      console.error("Failed to delete session:", err);
    }
  };

  const handleRenameClick = (e, session) => {
    e.stopPropagation();
    setEditingSessionId(session.id);
    setRenameTitle(session.title);
  };

  const handleRenameSave = async (id) => {
    const trimmed = renameTitle.trim();
    if (!trimmed || trimmed === "") {
      setEditingSessionId(null);
      return;
    }
    try {
      const res = await fetch(`${API_URL}/sessions/${id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: trimmed }),
      });
      if (res.ok) {
        const data = await res.json();
        setSessions(prev => prev.map(s => s.id === id ? data : s));
      }
    } catch (err) {
      console.error("Failed to rename session:", err);
    } finally {
      setEditingSessionId(null);
    }
  };

  const handleRenameKeyDown = (e, id) => {
    if (e.key === "Enter") {
      handleRenameSave(id);
    } else if (e.key === "Escape") {
      setEditingSessionId(null);
    }
  };

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const handleSend = async () => {
    const query = input.trim();
    if (!query || streaming) return;

    setInput('');
    const isFirstMsg = messages.length === 0;
    setMessages(prev => [...prev, { role: 'user', content: query }]);
    setStreaming(true);

    // Add empty assistant message for streaming
    setMessages(prev => [...prev, { role: 'assistant', content: '', sources: [] }]);

    try {
      const response = await fetch(`${API_URL}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query,
          history: messages.map(m => ({ role: m.role, content: m.content })),
          session_id: activeSessionId
        }),
      });

      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.detail || 'Chat request failed');
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            try {
              const payload = JSON.parse(line.slice(6));

              if (payload.token) {
                setMessages(prev => {
                  const updated = [...prev];
                  const idx = updated.length - 1;
                  if (idx >= 0 && updated[idx].role === 'assistant') {
                    updated[idx] = {
                      ...updated[idx],
                      content: updated[idx].content + payload.token
                    };
                  }
                  return updated;
                });
              }

              if (payload.sources) {
                setMessages(prev => {
                  const updated = [...prev];
                  const idx = updated.length - 1;
                  if (idx >= 0 && updated[idx].role === 'assistant') {
                    updated[idx] = {
                      ...updated[idx],
                      sources: payload.sources
                    };
                  }
                  return updated;
                });
              }

              if (payload.error) {
                setMessages(prev => {
                  const updated = [...prev];
                  const idx = updated.length - 1;
                  if (idx >= 0 && updated[idx].role === 'assistant') {
                    updated[idx] = {
                      ...updated[idx],
                      content: `Error: ${payload.error}`
                    };
                  }
                  return updated;
                });
              }
            } catch {
              // skip malformed data lines
            }
          }
        }
      }
    } catch (err) {
      setMessages(prev => {
        const updated = [...prev];
        const idx = updated.length - 1;
        if (idx >= 0 && updated[idx].role === 'assistant') {
          updated[idx] = {
            ...updated[idx],
            content: `Error: ${err.message}`
          };
        }
        return updated;
      });
    } finally {
      setStreaming(false);
      if (isFirstMsg) {
        setTimeout(() => loadSessions(false), 600);
      }
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div className="chat-window-layout">
      {/* Chat Feed */}
      <div className="chat-feed">
        <div className="panel-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <MessageSquare style={{ width: 16, height: 16 }} />
            Chat with Documents
          </div>
          <button
            className="sidebar-toggle-btn"
            onClick={() => setShowSidebar(!showSidebar)}
            title="Toggle Sessions Sidebar"
            style={{
              background: 'none',
              border: 'none',
              color: 'var(--text-secondary)',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              padding: 4,
              borderRadius: 4
            }}
          >
            <FolderOpen style={{ width: 16, height: 16 }} />
          </button>
        </div>

        <div className="chat-messages">
          {messages.length === 0 ? (
            <div className="chat-welcome">
              <div className="welcome-icon-wrapper">
                <MessageSquare />
              </div>
              <h3>Ask your documents</h3>
              <p>
                {hasDocuments
                  ? 'Your documents are indexed. Ask any question and get answers with source citations.'
                  : 'Upload PDFs first, then ask questions about their content.'}
              </p>
              <div className="welcome-features">
                <div className="welcome-feature-card">
                  <Upload style={{ width: 20, height: 20 }} />
                  <span>Upload PDFs</span>
                </div>
                <div className="welcome-feature-card">
                  <Search style={{ width: 20, height: 20 }} />
                  <span>Semantic Search</span>
                </div>
                <div className="welcome-feature-card">
                  <Zap style={{ width: 20, height: 20 }} />
                  <span>AI Answers</span>
                </div>
              </div>
            </div>
          ) : (
            messages.map((msg, i) => (
              <div key={i} className={`message ${msg.role}`}>
                <div className="message-avatar">
                  {msg.role === 'user' ? <User style={{ width: 14, height: 14 }} /> : <Bot style={{ width: 14, height: 14 }} />}
                </div>
                <div>
                  <div className="message-content">
                    {msg.role === 'assistant' && msg.content === '' && streaming && i === messages.length - 1 ? (
                      <div className="thinking-dots">
                        <span /><span /><span />
                      </div>
                    ) : msg.role === 'assistant' ? (
                      <>
                        <div dangerouslySetInnerHTML={{ __html: formatMessageContent(msg.content) }} />
                        {streaming && i === messages.length - 1 && (
                          <span className="cursor-blink">▊</span>
                        )}
                      </>
                    ) : (
                      msg.content
                    )}
                  </div>
                  {msg.sources && msg.sources.length > 0 && (
                    <div className="citations">
                      {msg.sources.map((s, j) => (
                        <span key={j} className="citation-badge">
                          <FileText />
                          {s.source} · p.{s.page}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))
          )}
          <div ref={messagesEndRef} />
        </div>

        <div className="chat-input-container">
          <div className="chat-input-wrapper">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={hasDocuments ? 'Ask about your documents...' : 'Upload PDFs first...'}
              disabled={!hasDocuments || streaming}
            />
            <button
              className="send-button"
              onClick={handleSend}
              disabled={!input.trim() || !hasDocuments || streaming}
            >
              <Send />
            </button>
          </div>
        </div>
      </div>

      {/* Sidebar (Right-side, toggleable) */}
      <div className={`chat-sidebar ${showSidebar ? 'open' : 'collapsed'}`}>
        <div className="chat-sidebar-header">
          <button className="new-chat-btn" onClick={handleCreateSession} disabled={streaming}>
            <Plus style={{ width: 14, height: 14 }} />
            New Chat
          </button>
        </div>
        <div className="session-list">
          {sessions.map(s => (
            <div
              key={s.id}
              className={`session-item ${activeSessionId === s.id ? 'active' : ''}`}
              onClick={() => !streaming && setActiveSessionId(s.id)}
            >
              {editingSessionId === s.id ? (
                <input
                  type="text"
                  value={renameTitle}
                  onChange={(e) => setRenameTitle(e.target.value)}
                  onBlur={() => handleRenameSave(s.id)}
                  onKeyDown={(e) => handleRenameKeyDown(e, s.id)}
                  autoFocus
                  className="session-rename-input"
                  onClick={(e) => e.stopPropagation()}
                />
              ) : (
                <>
                  <span className="session-title-text" title={s.title}>{s.title}</span>
                  <div className="session-actions" style={{ display: 'flex', gap: 4 }}>
                    <button
                      className="session-edit-btn"
                      onClick={(e) => handleRenameClick(e, s)}
                      disabled={streaming}
                      title="Rename Chat"
                    >
                      <Edit3 style={{ width: 12, height: 12 }} />
                    </button>
                    <button
                      className="session-delete-btn"
                      onClick={(e) => handleDeleteSession(e, s.id)}
                      disabled={streaming}
                      title="Delete Chat"
                    >
                      <Trash2 style={{ width: 12, height: 12 }} />
                    </button>
                  </div>
                </>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
