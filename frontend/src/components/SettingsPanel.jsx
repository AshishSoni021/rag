import { useState, useEffect } from 'react';
import { X, Save, Check } from 'lucide-react';

const API_URL = 'http://localhost:8000';

export default function SettingsPanel({ onClose }) {
  const [modelName, setModelName] = useState('');
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    fetch(`${API_URL}/settings`)
      .then(res => res.json())
      .then(data => setModelName(data.model_name || ''))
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
              value={modelName}
              onChange={(e) => setModelName(e.target.value)}
              placeholder="e.g. llama3.1:8b, mistral, qwen2.5"
              className="settings-input"
            />
            <button className="settings-save" onClick={handleSave} disabled={saving}>
              {saved ? <Check style={{ width: 14, height: 14 }} /> : <Save style={{ width: 14, height: 14 }} />}
            </button>
          </div>
          <span className="settings-hint">
            Must be pulled locally via <code>ollama pull model_name</code>
          </span>
        </label>
      </div>
    </div>
  );
}
