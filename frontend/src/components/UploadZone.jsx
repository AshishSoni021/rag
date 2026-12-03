import { useState, useRef } from 'react';
import { Upload, FileText, CheckCircle2, AlertCircle, Loader2, Trash2 } from 'lucide-react';

const API_URL = 'http://localhost:8000';

export default function UploadZone({ files, setFiles, onUploadComplete, onDeleteComplete, session_id }) {
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState(null);
  const [deletingFile, setDeletingFile] = useState(null);
  const inputRef = useRef(null);

  const handleDragOver = (e) => {
    e.preventDefault();
    if (!uploading) setDragging(true);
  };

  const handleDragLeave = () => setDragging(false);

  const handleDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    if (uploading) return;
    const dropped = Array.from(e.dataTransfer.files).filter(f => f.name.toLowerCase().endsWith('.pdf'));
    if (dropped.length) handleUpload(dropped);
  };

  const handleFileSelect = (e) => {
    const selected = Array.from(e.target.files || []);
    e.target.value = '';
    if (selected.length && !uploading) handleUpload(selected);
  };

  const handleUpload = async (selectedFiles) => {
    if (uploading) return;
    if (!session_id) {
      setError("Please wait for the chat session to initialize before uploading.");
      return;
    }
    if (selectedFiles.length > 5) {
      setError("You can only upload up to 5 files at a time.");
      return;
    }
    setError(null);
    setUploading(true);

    const newItems = selectedFiles.map(f => ({ name: f.name, status: 'uploading' }));
    setFiles(prev => {
      const filtered = prev.filter(existing => !newItems.some(ni => ni.name === existing.name));
      return [...filtered, ...newItems];
    });

    const formData = new FormData();
    selectedFiles.forEach(f => formData.append('files', f));

    try {
      const res = await fetch(`${API_URL}/upload?session_id=${encodeURIComponent(session_id)}`, {
        method: 'POST',
        body: formData,
      });

      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail || 'Upload failed');
      }

      const data = await res.json();
      if (data.total_chunks === 0 && data.skipped?.length > 0) {
        setError(`Skipped ${data.skipped.join(', ')} (already uploaded in this session or no extractable text).`);
      }
      setFiles(prev => prev.map(f => {
        if (newItems.some(ni => ni.name === f.name) && f.status === 'uploading') {
          return { ...f, status: 'done' };
        }
        return f;
      }));
      await onUploadComplete(data);
    } catch (err) {
      setError(err.message);
      setFiles(prev => prev.map(f => {
        if (newItems.some(ni => ni.name === f.name) && f.status === 'uploading') {
          return { ...f, status: 'error' };
        }
        return f;
      }));
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteFile = async (filename) => {
    if (!window.confirm(`Delete "${filename}"? This removes the file and its indexed data.`)) return;
    setDeletingFile(filename);
    try {
      const query = session_id ? `?session_id=${encodeURIComponent(session_id)}` : '';
      const res = await fetch(`${API_URL}/files/${encodeURIComponent(filename)}${query}`, {
        method: 'DELETE',
      });
      if (res.ok) {
        const data = await res.json();
        setFiles(prev => prev.filter(f => f.name !== filename));
        await onDeleteComplete(data.clusters);
      } else {
        console.error("Delete failed");
      }
    } catch (err) {
      console.error("Failed to delete file:", err);
    } finally {
      setDeletingFile(null);
    }
  };

  return (
    <div className="upload-section">
      <div
        className={`upload-zone ${dragging ? 'dragging' : ''}`}
        style={uploading ? { opacity: 0.65, pointerEvents: 'none' } : undefined}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onClick={() => !uploading && inputRef.current?.click()}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".pdf"
          onChange={handleFileSelect}
          style={{ display: 'none' }}
        />
        <Upload className="upload-icon" />
        <p>Drop PDFs here or click to browse</p>
        <p className="upload-hint">Supports multiple PDF files</p>
      </div>

      {error && (
        <div className="error-banner">
          <AlertCircle />
          {error}
        </div>
      )}

      {files.length > 0 && (
        <div className="upload-progress">
          {files.map((f, i) => (
            <div key={i} className={`progress-item${deletingFile === f.name ? ' deleting' : ''}`}>
              <FileText style={{ width: 14, height: 14, flexShrink: 0, color: 'var(--text-muted)' }} />
              <span className="filename">{f.name}</span>
              {f.chunks > 0 && f.status === 'done' && (
                <span className="chunk-badge">{f.chunks} chunks</span>
              )}
              {f.status === 'uploading' && (
                <Loader2 style={{ width: 14, height: 14, animation: 'spin 1s linear infinite' }} />
              )}
              {f.status === 'done' && deletingFile === f.name && (
                <Loader2 style={{ width: 14, height: 14, animation: 'spin 1s linear infinite', color: 'var(--error)' }} />
              )}
              {f.status === 'done' && deletingFile !== f.name && (
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <CheckCircle2 className="check-icon" />
                  <button
                    className="delete-file-btn"
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDeleteFile(f.name);
                    }}
                    title="Delete file"
                  >
                    <Trash2 style={{ width: 13, height: 13 }} />
                  </button>
                </div>
              )}
              {f.status === 'error' && <AlertCircle style={{ width: 14, height: 14, color: 'var(--error)' }} />}
            </div>
          ))}
        </div>
      )}

      <style>{`
        @keyframes spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
      `}</style>
    </div>
  );
}
