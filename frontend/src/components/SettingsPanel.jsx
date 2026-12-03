import { useState, useEffect } from 'react';
import { X, Save, Check } from 'lucide-react';

const API_URL = 'http://localhost:8000';

export default function SettingsPanel({ onClose }) {
  const [modelName, setModelName] = useState('');
  const [availableModels, setAvailableModels] = useState([]);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    fetch(`${API_URL}/settings`)
      .then(res => res.json())
      .then(data => {
        setModelName(data.model_name || '');
        setAvailableModels(data.available_models || []);
      })
      .catch(() => {});
  }, []);

  const handleSave = async () => {
    if (!modelName.trim() || saving) return;
    setSaving(true);
    try {
      const res = await fetch(`${API_URL}/settings`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model_name: modelName.trim() }),
      });
      if (res.ok) {
        setSaved(true);
        setTimeout(() => setSaved(false), 2000);
      }
    } catch (err) {
      console.error('Failed to save settings:', err);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="settings-panel">
      <div className="settings-header">
        <span>Settings</span>
        <button className="settings-close" onClick={onClose}>
          <X style={{ width: 14, height: 14 }} />
        </button>
      </div>
      <div className="settings-body">
        <label className="settings-label">
          Ollama Model Name
          <div className="settings-input-row">
            <input
              type="text"
              list="ollama-models"
              value={modelName}
              onChange={(e) => setModelName(e.target.value)}
              placeholder="e.g. qwen3.5-9b:latest, llama3.1:8b"
              className="settings-input"
            />
            <datalist id="ollama-models">
              {availableModels.map(m => (
                <option key={m} value={m} />
              ))}
            </datalist>
            <button className="settings-save" onClick={handleSave} disabled={saving}>
              {saved ? <Check style={{ width: 14, height: 14 }} /> : <Save style={{ width: 14, height: 14 }} />}
            </button>
          </div>
          <span className="settings-hint">
            {availableModels.length > 0
              ? `Installed: ${availableModels.join(', ')}`
              : <>Must be pulled locally via <code>ollama pull model_name</code></>}
          </span>
        </label>
      </div>
    </div>
  );
}
