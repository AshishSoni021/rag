import { useState, useEffect } from 'react';
import { Sparkles, Database, Cpu, Settings, RefreshCw, Trash2, Loader2 } from 'lucide-react';
import UploadZone from './components/UploadZone';
import ClusterPlot from './components/ClusterPlot';
import ChatWindow from './components/ChatWindow';
import SettingsPanel from './components/SettingsPanel';
import './App.css';

const API_URL = 'http://localhost:8000';

export default function App() {
  const [clusters, setClusters] = useState([]);
  const [totalChunks, setTotalChunks] = useState(0);
  const [hasDocuments, setHasDocuments] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [reclusterK, setReclusterK] = useState(3);
  const [reclustering, setReclustering] = useState(false);
  const [resetKey, setResetKey] = useState(0);
  const [resetting, setResetting] = useState(false);
  const [files, setFiles] = useState([]);
  const [initialLoading, setInitialLoading] = useState(true);
  const [activeSessionId, setActiveSessionId] = useState(null);

  // Load existing clusters and files when activeSessionId or resetKey changes
  useEffect(() => {
    if (!activeSessionId) {
      setClusters([]);
      setFiles([]);
      setTotalChunks(0);
      setHasDocuments(false);
      setInitialLoading(false);
      return;
    }

    const loadState = async () => {
      try {
        const [clustersRes, filesRes] = await Promise.all([
          fetch(`${API_URL}/clusters?session_id=${activeSessionId}`),
          fetch(`${API_URL}/files?session_id=${activeSessionId}`)
        ]);
        if (clustersRes.ok && filesRes.ok) {
          const clusterData = await clustersRes.json();
          const fileData = await filesRes.json();

          setClusters(clusterData.clusters || []);
          const loadedFiles = (fileData.files || []).map(f => ({ name: f.name, chunks: f.chunks, status: 'done' }));
          setFiles(loadedFiles);
          setTotalChunks(loadedFiles.reduce((sum, f) => sum + f.chunks, 0));
          setHasDocuments(loadedFiles.length > 0);
        }
      } catch (e) {
        console.error("Failed to load initial state:", e);
      } finally {
        setInitialLoading(false);
      }
    };
    loadState();
  }, [activeSessionId, resetKey]);

  // Keep reclusterK clamped within valid bounds whenever cluster count changes
  useEffect(() => {
    if (clusters.length > 0) {
      setReclusterK(prev => Math.max(1, Math.min(prev, clusters.length)));
    }
  }, [clusters.length]);

  const syncSessionFiles = async (fallbackClusters) => {
    if (!activeSessionId) return;
    try {
      const res = await fetch(`${API_URL}/files?session_id=${activeSessionId}`);
      if (res.ok) {
        const fileData = await res.json();
        const loadedFiles = (fileData.files || []).map(f => ({ name: f.name, chunks: f.chunks, status: 'done' }));
        setFiles(loadedFiles);
        setTotalChunks(loadedFiles.reduce((sum, f) => sum + f.chunks, 0));
        setHasDocuments(loadedFiles.length > 0);
        return;
      }
    } catch (err) {
      console.error("Failed to sync files:", err);
    }
    setHasDocuments((fallbackClusters || []).length > 0);
  };

  const handleUploadComplete = async (data) => {
    const nextClusters = data.clusters || [];
    setClusters(nextClusters);
    await syncSessionFiles(nextClusters);
  };

  const handleDeleteComplete = async (updatedClusters) => {
    const nextClusters = updatedClusters || [];
    setClusters(nextClusters);
    await syncSessionFiles(nextClusters);
  };

  const handleRecluster = async () => {
    if (reclustering || clusters.length === 0) return;
    setReclustering(true);
    try {
      const res = await fetch(`${API_URL}/recluster?session_id=${activeSessionId}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ k: reclusterK }),
      });
      if (res.ok) {
        const data = await res.json();
        setClusters(data.clusters || []);
      }
    } catch (err) {
      console.error('Re-cluster failed:', err);
    } finally {
      setReclustering(false);
    }
  };

  const handleReset = async () => {
    if (resetting) return;
    if (!window.confirm("Are you sure you want to delete all uploaded files and reset the application?")) return;
    setResetting(true);
    try {
      const res = await fetch(`${API_URL}/reset`, {
        method: 'POST',
      });
      if (res.ok) {
        setClusters([]);
        setFiles([]);
        setTotalChunks(0);
        setHasDocuments(false);
        setActiveSessionId(null);
        setResetKey(prev => prev + 1);
      } else {
        console.error('Reset failed');
      }
    } catch (err) {
      console.error('Reset failed:', err);
    } finally {
      setResetting(false);
    }
  };

  if (initialLoading) {
    return (
      <div className="app-container">
        <div className="loading-overlay">
          <Loader2 className="loading-spinner" />
          <p>Loading DocIntel...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="app-container">
      {/* Left Panel: Upload + Clusters */}
      <div className="left-panel">
        <div className="app-header">
          <div>
            <h1>
              <Sparkles style={{ width: 16, height: 16, display: 'inline', marginRight: 6, verticalAlign: 'middle' }} />
              DocIntel
            </h1>
            <span className="subtitle">Document Intelligence & RAG Platform</span>
          </div>
          <div className="header-actions">
            <button
              className="reset-toggle"
              onClick={handleReset}
              disabled={resetting}
              title="Reset / Clear All"
            >
              <Trash2 style={{ width: 16, height: 16 }} />
            </button>
            <button
              className="settings-toggle"
              onClick={() => setShowSettings(!showSettings)}
              title="Settings"
            >
              <Settings style={{ width: 16, height: 16 }} />
            </button>
          </div>
        </div>

        {showSettings && <SettingsPanel onClose={() => setShowSettings(false)} />}

        <div className="panel-header">
          <Database />
          Upload Documents
        </div>
        <UploadZone
          key={resetKey}
          files={files}
          setFiles={setFiles}
          onUploadComplete={handleUploadComplete}
          onDeleteComplete={handleDeleteComplete}
          session_id={activeSessionId}
        />

        <div className="panel-header">
          <Cpu />
          Document Clusters
          {clusters.length > 0 && (
            <span style={{ marginLeft: 'auto', fontWeight: 400, textTransform: 'none', letterSpacing: 0 }}>
              {clusters.length} docs · {totalChunks} chunks
            </span>
          )}
        </div>
        <ClusterPlot clusters={clusters} />

        {/* Re-cluster controls */}
        {clusters.length > 1 && (
          <div className="recluster-controls">
            <label>
              K =
              <input
                type="number"
                min={1}
                max={clusters.length}
                value={reclusterK}
                onChange={(e) => setReclusterK(Math.max(1, Math.min(clusters.length, parseInt(e.target.value) || 1)))}
                className="k-input"
              />
            </label>
            <button
              className="recluster-button"
              onClick={handleRecluster}
              disabled={reclustering}
            >
              <RefreshCw style={{ width: 13, height: 13, animation: reclustering ? 'spin 1s linear infinite' : 'none' }} />
              {reclustering ? 'Clustering...' : 'Re-cluster'}
            </button>
          </div>
        )}

        <div className="status-bar">
          <span className={`status-dot ${hasDocuments ? '' : 'offline'}`} />
          {hasDocuments ? `${clusters.length} documents indexed` : 'No documents uploaded'}
        </div>
      </div>

      {/* Right Panel: Chat */}
      <div className="right-panel">
        <ChatWindow 
          key={resetKey} 
          hasDocuments={hasDocuments} 
          activeSessionId={activeSessionId}
          setActiveSessionId={setActiveSessionId}
        />
      </div>
    </div>
  );
}
