import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowRight,
  Check,
  ExternalLink,
  Play,
  RefreshCw,
  Shuffle,
  Sparkles,
} from 'lucide-react';
import {
  youtubeApi,
  type YouTubeRepurposeCandidate,
  type YouTubeRepurposePreviewResponse,
} from '../../../api/youtubeApi';
import type { YouTubeController } from '../useYouTubeController';

interface YouTubeRepurposeTabProps {
  ctrl: YouTubeController;
}

const EDIT_MODE_OPTIONS = [
  {
    id: 'intro_frame_body_clean_ai_voice',
    label: 'Intro Frame + Body sạch Voice AI mới (Khuyên dùng — tránh trùng tiếng gốc)',
  },
  {
    id: 'full_ai_voiceover',
    label: 'Full Frame + Kịch bản Voice AI mới (Làm mới toàn bộ)',
  },
  {
    id: 'hook_then_original',
    label: 'Hook giọng AI + Video & âm thanh gốc (Nhanh)',
  },
] as const;

const MIN_AGE_OPTIONS = [
  { days: 0, label: 'Không giới hạn (đảo ngay)' },
  { days: 3, label: 'Cách cũ >= 3 ngày' },
  { days: 5, label: 'Cách cũ >= 5 ngày' },
  { days: 7, label: 'Cách cũ >= 7 ngày' },
] as const;

export default function YouTubeRepurposeTab({ ctrl }: YouTubeRepurposeTabProps) {
  const [targetChannels, setTargetChannels] = useState<string[]>([]);
  const [minAgeDays, setMinAgeDays] = useState<number>(0);
  const [strictNicheOnly, setStrictNicheOnly] = useState<boolean>(true);
  const [editMode, setEditMode] = useState<string>('intro_frame_body_clean_ai_voice');
  const [runLimit, setRunLimit] = useState<number>(10);

  const [scanning, setScanning] = useState<boolean>(false);
  const [starting, setStarting] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string>('');
  const [lastScannedAt, setLastScannedAt] = useState<string>('');
  const [preview, setPreview] = useState<YouTubeRepurposePreviewResponse | null>(null);
  const [selectedVideoIds, setSelectedVideoIds] = useState<string[]>([]);

  const repurposeWorkerRunning = Boolean(ctrl.workerBySourceId.get('__repurpose__')?.is_running);
  const scanAbortRef = useRef<AbortController | null>(null);
  const scanSeqRef = useRef<number>(0);
  const runLimitRef = useRef<number>(runLimit);
  runLimitRef.current = runLimit;

  const runScan = useCallback(async (forceRefresh = false) => {
    scanAbortRef.current?.abort();
    const controller = new AbortController();
    scanAbortRef.current = controller;
    const seq = ++scanSeqRef.current;

    let timedOut = false;
    const timeoutId = window.setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, 25_000);

    setScanning(true);
    setErrorMsg('');
    try {
      const { ok, data } = await youtubeApi.previewRepurpose({
        targetChannels,
        minAgeDays,
        strictNicheOnly,
        forceRefresh,
        limit: 120,
        signal: controller.signal,
      });
      if (seq !== scanSeqRef.current) return;
      if (!ok) {
        setErrorMsg(data?.detail || 'Không quét được danh sách video YouTube cũ.');
        return;
      }
      setPreview(data);
      setLastScannedAt(
        new Date().toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
      );
      setSelectedVideoIds((data.items || []).slice(0, runLimitRef.current).map((item) => item.video_id));
    } catch (err: unknown) {
      if (seq !== scanSeqRef.current) return;
      const isAbort =
        (err instanceof DOMException || err instanceof Error) && err.name === 'AbortError';
      if (isAbort) {
        if (timedOut) {
          setErrorMsg('Quét danh sách quá thời gian chờ (25s). Hãy bấm "Quét lại".');
        }
        return;
      }
      setErrorMsg(err instanceof Error ? err.message : 'Lỗi kết nối khi quét video cũ.');
    } finally {
      window.clearTimeout(timeoutId);
      if (seq === scanSeqRef.current) {
        setScanning(false);
      }
    }
  }, [targetChannels, minAgeDays, strictNicheOnly]);

  useEffect(() => {
    void runScan();
    return () => {
      scanAbortRef.current?.abort();
    };
  }, [runScan]);

  const toggleTargetChannel = (ch: string) => {
    setTargetChannels((prev) => (prev.includes(ch) ? prev.filter((c) => c !== ch) : [...prev, ch]));
  };

  const items: YouTubeRepurposeCandidate[] = useMemo(() => preview?.items || [], [preview]);
  const selectedSet = useMemo(() => new Set(selectedVideoIds), [selectedVideoIds]);
  const allChecked = items.length > 0 && selectedVideoIds.length === items.length;

  const toggleVideo = (vid: string) => {
    setSelectedVideoIds((prev) => (prev.includes(vid) ? prev.filter((v) => v !== vid) : [...prev, vid]));
  };

  const toggleAllVideos = () => {
    if (allChecked) {
      setSelectedVideoIds([]);
    } else {
      setSelectedVideoIds(items.map((item) => item.video_id));
    }
  };

  const handleStart = async () => {
    if (starting || repurposeWorkerRunning) return;
    setStarting(true);
    setErrorMsg('');
    try {
      const chosenIds = selectedVideoIds.length > 0 ? selectedVideoIds : undefined;
      const effectiveLimit = chosenIds ? Math.min(runLimit, chosenIds.length) : runLimit;
      const res = await youtubeApi.startRepurpose({
        targetChannels,
        videoIds: chosenIds,
        minAgeDays,
        strictNicheOnly,
        limit: effectiveLimit,
        editMode,
      });
      if (res?.status === 'error') {
        setErrorMsg(res.message || 'Không khởi chạy được luồng đảo kênh.');
        return;
      }
      ctrl.setActiveLogSourceId('__repurpose__');
      await ctrl.fetchStatus();
      ctrl.switchTab('pipeline');
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Lỗi khi khởi chạy đảo kênh.');
    } finally {
      setStarting(false);
    }
  };

  const byTargetEntries = useMemo(
    () => Object.entries(preview?.by_target || {}).sort((a, b) => b[1] - a[1]),
    [preview],
  );

  return (
    <section className="yt-card">
      <div className="yt-card__head">
        <div>
          <h2 className="yt-card__title">
            <Shuffle size={17} color="#4f46e5" /> Đảo video YouTube cũ sang kênh đúng ngách
          </h2>
          <p className="yt-card__sub">
            Lọc các video YTB đã dựng ở kênh khác nhưng khớp đúng chủ đề &amp; tệp khán giả của kênh đích (tự động chặn trùng trên kênh đích và kiểm tra lại chủ đề sau Whisper + AI).
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn btn-ghost"
            disabled={scanning}
            onClick={() => void runScan(true)}
            title="Chỉ quét lại danh sách gợi ý để xem trước (không tự dựng video)"
          >
            <RefreshCw size={14} className={scanning ? 'spin' : ''} />
            {scanning ? 'Đang quét...' : 'Quét lại danh sách'}
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={starting || repurposeWorkerRunning || items.length === 0 || selectedVideoIds.length === 0}
            onClick={() => void handleStart()}
            title="Bắt đầu tải video gốc, dựng lại và lưu lên Drive & Sheet cho kênh đích"
          >
            <Play size={14} />
            {repurposeWorkerRunning
              ? 'Luồng đảo kênh đang chạy...'
              : starting
                ? 'Đang khởi chạy...'
                : `Tạo & đảo ${Math.min(runLimit, selectedVideoIds.length)} video đã chọn`}
          </button>
        </div>
      </div>

      {/* Bộ lọc cấu hình */}
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: '10px',
          padding: '12px 14px',
          borderRadius: '10px',
          background: '#f8fafc',
          border: '1px solid #e2e8f0',
          marginBottom: '12px',
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px' }}>
          <span style={{ fontSize: '12.5px', fontWeight: 700, color: '#334155' }}>Kênh đích nhận video:</span>
          <button
            type="button"
            className={`yt-choice-pill ${targetChannels.length === 0 ? 'active' : ''}`}
            onClick={() => setTargetChannels([])}
          >
            Tất cả kênh
          </button>
          {ctrl.allChannels.map((ch) => {
            const active = targetChannels.includes(ch);
            return (
              <button
                key={ch}
                type="button"
                className={`yt-src-chip ${active ? 'selected' : ''}`}
                onClick={() => toggleTargetChannel(ch)}
              >
                {active && <Check size={11} />} @{ch}
              </button>
            );
          })}
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '12px' }}>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12.5px', fontWeight: 700, color: '#334155' }}>
            Chế độ dựng:
            <select
              className="form-input"
              value={editMode}
              onChange={(e) => setEditMode(e.target.value)}
              style={{ width: 'auto', minWidth: '280px', padding: '5px 8px', fontSize: '12.5px' }}
            >
              {EDIT_MODE_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12.5px', fontWeight: 700, color: '#334155' }}>
            Giãn cách:
            <select
              className="form-input"
              value={minAgeDays}
              onChange={(e) => setMinAgeDays(Number(e.target.value) || 0)}
              style={{ width: 'auto', padding: '5px 8px', fontSize: '12.5px' }}
            >
              {MIN_AGE_OPTIONS.map((opt) => (
                <option key={opt.days} value={opt.days}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12.5px', fontWeight: 700, color: '#334155' }}>
            Tối đa:
            <input
              type="number"
              min={1}
              max={100}
              value={runLimit}
              onChange={(e) => setRunLimit(Math.max(1, Math.min(100, Number(e.target.value) || 10)))}
              className="form-input"
              style={{ width: '70px', padding: '4px 8px', fontWeight: 800 }}
            />
            bài
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12.5px', fontWeight: 600, color: '#334155', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={strictNicheOnly}
              onChange={(e) => setStrictNicheOnly(e.target.checked)}
            />
            Chỉ lấy bài khớp từ khóa ngách chặt (không lấy bài chung mặc định)
          </label>
        </div>

        {preview && (
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '8px', fontSize: '12px', color: '#475569' }}>
            <span>
              Đã quét <strong>{preview.total_scanned}</strong> video YTB cũ → tìm thấy{' '}
              <strong style={{ color: '#4f46e5' }}>{preview.total_candidates}</strong> bài đúng ngách kênh khác
              {lastScannedAt ? ` (lúc ${lastScannedAt})` : ''}:
            </span>
            {byTargetEntries.map(([ch, cnt]) => (
              <span key={ch} className="yt-badge yt-badge--blue">
                @{ch}: {cnt}
              </span>
            ))}
          </div>
        )}
      </div>

      {errorMsg && (
        <div role="alert" className="yt-notice yt-notice--err" style={{ marginBottom: '10px' }}>
          <span>{errorMsg}</span>
        </div>
      )}

      {scanning && !preview ? (
        <div style={{ padding: '1.5rem', textAlign: 'center', color: '#64748b' }}>
          Đang phân tích lịch sử video YouTube cũ theo từng ngách...
        </div>
      ) : items.length === 0 ? (
        <div style={{ padding: '1.5rem', textAlign: 'center', color: '#64748b' }}>
          Không tìm thấy video YouTube cũ nào phù hợp bộ lọc hiện tại. Thử đổi kênh đích hoặc giảm số ngày giãn cách.
        </div>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table className="yt-history-table">
            <thead>
              <tr>
                <th style={{ width: '36px' }}>
                  <input type="checkbox" checked={allChecked} onChange={toggleAllVideos} aria-label="Chọn tất cả" />
                </th>
                <th>Video YouTube (tiêu đề VN)</th>
                <th>Đã đăng ở</th>
                <th>Đảo sang kênh</th>
                <th>Lý do khớp ngách</th>
                <th>Cách đây</th>
              </tr>
            </thead>
            <tbody>
              {items.map((row) => {
                const checked = selectedSet.has(row.video_id);
                return (
                  <tr key={`${row.video_id}-${row.target_channel}`}>
                    <td>
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleVideo(row.video_id)}
                        aria-label={`Chọn ${row.title_vi}`}
                      />
                    </td>
                    <td>
                      <a
                        href={row.url}
                        target="_blank"
                        rel="noreferrer"
                        style={{ fontWeight: 700, color: '#0f172a', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: '4px' }}
                      >
                        {row.title_vi} <ExternalLink size={11} />
                      </a>
                      <div style={{ fontSize: '11px', color: '#64748b' }}>
                        {row.source_name || 'YouTube'} · <code>{row.video_id}</code>
                      </div>
                    </td>
                    <td>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px' }}>
                        {row.from_channels.map((fc) => (
                          <span key={fc} className="yt-badge" style={{ background: '#f1f5f9', color: '#475569' }}>
                            @{fc}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td>
                      <span
                        className="yt-badge yt-badge--blue"
                        style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', fontWeight: 700 }}
                      >
                        <ArrowRight size={11} /> @{row.target_channel}
                      </span>
                    </td>
                    <td style={{ fontSize: '12px', color: '#334155', maxWidth: '280px' }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                        <Sparkles size={11} color="#4f46e5" />
                        {row.reason}
                      </span>
                    </td>
                    <td style={{ fontSize: '12px', color: '#64748b', whiteSpace: 'nowrap' }}>
                      {row.age_days !== null ? `${row.age_days} ngày` : '—'}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
