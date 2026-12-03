import { useState, useRef, useEffect, useCallback } from 'react';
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

const formatInlineMarkdown = (text) => {
  let out = text.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  out = out.replace(/(^|[^*])\*([^*]+)\*/g, '$1<em>$2</em>');
  out = out.replace(/`([^`]+)`/g, '<code style="background:rgba(124,92,252,0.15);padding:1px 6px;border-radius:4px;font-size:0.82em;font-family:monospace;">$1</code>');
  return out;
};

const formatMessageContent = (text) => {
  if (!text) return '';

  const html = escapeHTML(text);
  const lines = html.split(/\r?\n/);
  let inUl = false;
  let inOl = false;
  let inCodeBlock = false;
  let codeLines = [];
  const out = [];

  const closeLists = () => {
    if (inUl) { out.push('</ul>'); inUl = false; }
    if (inOl) { out.push('</ol>'); inOl = false; }
  };

  for (const line of lines) {
    const trimmed = line.trim();

    if (trimmed.startsWith('```')) {
      closeLists();
      if (!inCodeBlock) {
        inCodeBlock = true;
        codeLines = [];
      } else {
        out.push(`<pre style="background:rgba(15,23,42,0.75);padding:10px 12px;border-radius:8px;overflow-x:auto;font-size:0.8em;margin:0.4rem 0;border:1px solid var(--border-color);"><code>${codeLines.join('\n')}</code></pre>`);
        inCodeBlock = false;
        codeLines = [];
      }
      continue;
    }

    if (inCodeBlock) {
      codeLines.push(line);
      continue;
    }

    // Headers: # through ######
    if (/^#{1,6}\s+/.test(trimmed)) {
      closeLists();
      const content = formatInlineMarkdown(trimmed.replace(/^#{1,6}\s+/, ''));
      out.push(`<p style="font-weight:600;font-size:0.95em;margin:0.6rem 0 0.3rem;color:var(--text-primary);">${content}</p>`);
      continue;
    }

    // Unordered list: * or -
    if (/^[*-]\s+/.test(trimmed)) {
      if (inOl) { out.push('</ol>'); inOl = false; }
      if (!inUl) { inUl = true; out.push('<ul style="margin:0.25rem 0 0.5rem 1.25rem;list-style:disc;">'); }
      out.push(`<li style="margin-bottom:0.2rem;">${formatInlineMarkdown(trimmed.replace(/^[*-]\s+/, ''))}</li>`);
      continue;
    }

    // Ordered list: 1. 2. etc.
    if (/^\d+\.\s+/.test(trimmed)) {
      if (inUl) { out.push('</ul>'); inUl = false; }
      if (!inOl) { inOl = true; out.push('<ol style="margin:0.25rem 0 0.5rem 1.25rem;">'); }
      out.push(`<li style="margin-bottom:0.2rem;">${formatInlineMarkdown(trimmed.replace(/^\d+\.\s+/, ''))}</li>`);
      continue;
    }

    // Regular line — close any open lists
    closeLists();

    if (trimmed === '') {
      out.push('<div style="height:6px;"></div>');
    } else {
      out.push(`<p style="margin-bottom:0.35rem;line-height:1.6;">${formatInlineMarkdown(line)}</p>`);
    }
  }

  if (inCodeBlock) {
    out.push(`<pre style="background:rgba(15,23,42,0.75);padding:10px 12px;border-radius:8px;overflow-x:auto;font-size:0.8em;margin:0.4rem 0;border:1px solid var(--border-color);"><code>${codeLines.join('\n')}</code></pre>`);
  }
  closeLists();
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
  const activeSessionRef = useRef(activeSessionId);
  activeSessionRef.current = activeSessionId;

  const handleCreateSession = useCallback(async () => {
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
  }, [setActiveSessionId]);

  // Load sessions list from disk
  const loadSessions = useCallback(async (selectLatest = false) => {
    try {
      const res = await fetch(`${API_URL}/sessions`);
      if (res.ok) {
        const data = await res.json();
        const loaded = data.sessions || [];
        setSessions(loaded);
        if (loaded.length > 0) {
          if (selectLatest || !activeSessionRef.current) {
            setActiveSessionId(loaded[0].id);
          }
        } else {
          await handleCreateSession();
        }
      }
    } catch (err) {
      console.error("Failed to load sessions:", err);
    }
  }, [handleCreateSession, setActiveSessionId]);

  // Initial load
  useEffect(() => {
    loadSessions();
  }, [loadSessions]);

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
      const cleanHistory = messages
        .filter(m => m.content && !m.content.startsWith('Error: '))
        .map(m => ({ role: m.role, content: m.content }));

      const response = await fetch(`${API_URL}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query,
          history: cleanHistory,
          session_id: activeSessionId
        }),
      });

      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.detail || 'Chat request failed');
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      const processLine = (line) => {
        if (!line.startsWith('data: ')) return;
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
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split(/\r?\n/);
        buffer = lines.pop() || '';
        for (const line of lines) {
          processLine(line);
        }
      }

      buffer += decoder.decode();
      if (buffer) {
        for (const line of buffer.split(/\r?\n/)) {
          processLine(line);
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
