import type { RefObject } from 'react';
import { Play, Plus, RefreshCw, Square, Trash2 } from 'lucide-react';

interface ArticlePipelineTabProps {
  uniqueChannels: string[];
  sources: any[];
  sourcesLoading?: boolean;
  isAdmin?: boolean;
  newSource: { id_tiktok: string; category_url: string };
  setNewSource: (next: { id_tiktok: string; category_url: string }) => void;
  isRunning: boolean;
  logs: string[];
  terminalRef: RefObject<HTMLDivElement | null>;
  onAddSource: () => void;
  onRefreshSources: () => void;
  onToggleActive: (id: number, currentStatus: boolean) => void;
  onToggleHideChrome: (id: number, currentStatus: boolean) => void;
  onDeleteSource: (id: number) => void;
  onStart: () => void;
  onStop: () => void;
  onStartOnce: () => void;
}

export function ArticlePipelineTab({
  uniqueChannels,
  sources,
  sourcesLoading = false,
  isAdmin = true,
  newSource,
  setNewSource,
  isRunning,
  logs,
  terminalRef,
  onAddSource,
  onRefreshSources,
  onToggleActive,
  onToggleHideChrome,
  onDeleteSource,
  onStart,
  onStop,
  onStartOnce,
}: ArticlePipelineTabProps) {
  return (
    <div className="hub-pipeline">
      <div className="card">
        <h3>Thêm nguồn tin</h3>
        <div className="form-row" style={{ marginTop: '1rem' }}>
          <div className="form-group">
            <label className="form-label">Kênh TikTok</label>
            <select
              className="form-select"
              value={newSource.id_tiktok}
              onChange={(e) => setNewSource({ ...newSource, id_tiktok: e.target.value })}
            >
              <option>-- Chọn kênh --</option>
              {uniqueChannels.map((ch) => (
                <option key={ch} value={ch}>
                  {ch}
                </option>
              ))}
            </select>
          </div>
          <div className="form-group" style={{ flex: 1 }}>
            <label className="form-label">Đường dẫn chuyên mục</label>
            <input
              type="text"
              className="form-input"
              placeholder="https://…"
              value={newSource.category_url}
              onChange={(e) => setNewSource({ ...newSource, category_url: e.target.value })}
            />
          </div>
          <div className="form-group">
            <button className="btn btn-primary" onClick={onAddSource}>
              <Plus size={18} /> Thêm
            </button>
          </div>
        </div>
      </div>

      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h3>Nguồn theo kênh</h3>
          <button className="btn btn-ghost" onClick={onRefreshSources}>
            <RefreshCw size={16} /> Làm mới
          </button>
        </div>

        <div style={{ marginTop: '1rem' }}>
          {sourcesLoading && uniqueChannels.length === 0 ? (
            <p style={{ color: 'var(--text-secondary)' }}>
              ⏳ Đang tải danh sách kênh và nguồn tin...
            </p>
          ) : uniqueChannels.length === 0 ? (
            <p style={{ color: 'var(--text-secondary)' }}>
              {isAdmin
                ? 'Chưa có nguồn tin. Chọn kênh và thêm đường dẫn chuyên mục ở trên.'
                : 'Bạn chưa có kênh riêng nào. Hãy vào mục Quản lý kênh để tạo kênh đầu tiên.'}
            </p>
          ) : (
            uniqueChannels.map((channel) => (
              <div key={channel} className="channel-group">
                <h4>Kênh: {channel}</h4>
                {sources
                  .filter((s) => s.id_tiktok === channel)
                  .map((source) => (
                    <div key={source.id} className="source-item">
                      <label>
                        <input
                          type="checkbox"
                          checked={source.is_active}
                          onChange={() => onToggleActive(source.id, source.is_active)}
                        />
                        <span>📄 {source.category_url}</span>
                      </label>
                      <label
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: '0.35rem',
                          fontSize: '0.8rem',
                          color: 'var(--text-secondary)',
                          cursor: 'pointer',
                        }}
                        title="Chrome chạy ngầm ẩn khi tạo kịch bản ChatGPT/Gemini"
                      >
                        <input
                          type="checkbox"
                          checked={!!source.hide_chrome}
                          onChange={() => onToggleHideChrome(source.id, source.hide_chrome)}
                        />
                        <span>Ẩn Chrome</span>
                      </label>
                      <button
                        className="btn"
                        style={{ background: 'transparent', color: 'var(--danger)', padding: '0.25rem' }}
                        onClick={() => onDeleteSource(source.id)}
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  ))}
              </div>
            ))
          )}
        </div>
      </div>

      <div className="card">
        <h3>Nhật ký hoạt động</h3>
        <div className="controls-bar" style={{ justifyContent: 'space-between' }}>
          {!isRunning ? (
            <button
              className="btn btn-primary"
              style={{ padding: '0.85rem 1.75rem', fontSize: '1rem' }}
              onClick={onStart}
            >
              <Play size={22} /> Chạy tự động
            </button>
          ) : (
            <button
              className="btn btn-danger"
              style={{ padding: '0.85rem 1.75rem', fontSize: '1rem' }}
              onClick={onStop}
            >
              <Square size={22} /> Dừng
            </button>
          )}
          <button className="btn btn-ghost" onClick={onStartOnce}>
            <Play size={18} /> Chạy một lần
          </button>
        </div>

        <div ref={terminalRef} className="terminal" style={{ maxHeight: '300px', overflowY: 'auto' }}>
          {!logs.length && <p>Chưa có hoạt động.</p>}
          {logs.map((log, idx) => (
            <p key={idx}>{log}</p>
          ))}
          {isRunning && <p className="animate-pulse">_</p>}
        </div>
      </div>
    </div>
  );
}
