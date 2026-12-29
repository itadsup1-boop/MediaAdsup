import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  ExternalLink,
  RefreshCw,
  XCircle,
} from 'lucide-react';
import { apiRequestJson } from '../../../api/http';
import { useAuth } from '../../../context/AuthContext';
import type { ProductionStatsResponse } from '../types';

const SOURCE_LABELS: Record<string, string> = {
  article: 'Bài báo',
  facebook_page: 'Facebook Page',
  facebook_group: 'Facebook Group',
  youtube: 'YouTube Shorts',
  vnego: 'Video nhà báo',
  tiktok: 'TikTok',
  unknown: 'Chưa phân loại',
};

const SOURCE_ORDER = ['article', 'facebook_page', 'facebook_group', 'youtube', 'vnego', 'tiktok'];

function formatAlertName(raw: string): { label: string; href?: string } {
  const text = String(raw || '').trim();
  if (!text) return { label: '(không rõ nguồn)' };
  if (/^https?:\/\//i.test(text)) {
    try {
      const u = new URL(text);
      const parts = u.pathname.split('/').filter(Boolean);
      const handle = parts.find((p) => p.startsWith('@')) || parts[parts.length - 1] || u.hostname;
      return { label: handle, href: text };
    } catch {
      return { label: text, href: text };
    }
  }
  return { label: text };
}

export default function ProductionHealth({
  health,
  refresh,
}: {
  refresh: () => void;
  health: NonNullable<ProductionStatsResponse['health']>;
}) {
  const { isAdmin } = useAuth();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [showAlerts, setShowAlerts] = useState(false);
  const [alertFilter, setAlertFilter] = useState<string>('all');

  async function check() {
    setBusy(true);
    setMessage('');
    try {
      const { ok, data } = await apiRequestJson('/api/stats/production/check', { method: 'POST' });
      if (ok) {
        setMessage(`Đã khớp ${data.verified ?? 0} video · Cần kiểm tra ${data.check_required ?? 0} video.`);
        refresh();
      } else {
        setMessage(data?.detail || 'Chưa thể đối chiếu.');
      }
    } catch {
      setMessage('Không kết nối được máy chủ.');
    } finally {
      setBusy(false);
    }
  }

  const rows = useMemo(() => {
    const entries = Object.entries(health.sources || {}).filter(
      ([key, s]) => !(key === 'unknown' && !Object.keys(s || {}).length),
    );
    entries.sort(([a], [b]) => {
      const ia = SOURCE_ORDER.indexOf(a);
      const ib = SOURCE_ORDER.indexOf(b);
      return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
    });
    return entries;
  }, [health.sources]);

  const totals = useMemo(() => {
    let uploaded = 0;
    let failed = 0;
    let reviewOrRejected = 0;
    let verified = 0;
    let checkRequired = 0;
    for (const [, s] of rows) {
      uploaded += s.uploaded ?? 0;
      failed += s.failed ?? 0;
      reviewOrRejected += (s.review ?? 0) + (s.rejected ?? 0);
      verified += s.verified ?? 0;
      checkRequired += s.check_required ?? 0;
    }
    return { uploaded, failed, reviewOrRejected, verified, checkRequired };
  }, [rows]);

  const alertGroups = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const a of health.alerts || []) {
      counts[a.source] = (counts[a.source] || 0) + 1;
    }
    return Object.entries(counts).sort((a, b) => b[1] - a[1]);
  }, [health.alerts]);

  const filteredAlerts = useMemo(() => {
    const list = (health.alerts || []).filter(
      (a) => alertFilter === 'all' || a.source === alertFilter,
    );
    return [...list].sort((a, b) => (b.runs || 0) - (a.runs || 0));
  }, [health.alerts, alertFilter]);

  const checkedLabel = health.checked_at
    ? `Đối chiếu lúc ${new Date(health.checked_at).toLocaleTimeString('vi-VN', {
        timeZone: 'Asia/Ho_Chi_Minh',
        hour: '2-digit',
        minute: '2-digit',
      })}`
    : 'Chưa đối chiếu hôm nay';

  return (
    <section className="card ph-card">
      <div className="ph-head">
        <div className="ph-head-left">
          <h3 className="ph-title">Tình trạng sản xuất hôm nay</h3>
          <span className={`ph-sync-pill ${health.checked_at ? 'is-ok' : ''}`}>
            <Clock size={12} />
            {checkedLabel}
          </span>
        </div>
        {isAdmin && (
          <button className="btn btn-primary ph-check-btn" type="button" disabled={busy} onClick={check}>
            <RefreshCw size={13} className={busy ? 'spin' : ''} />
            {busy ? 'Đang kiểm tra…' : 'Kiểm tra Drive & Sheet'}
          </button>
        )}
      </div>

      {message && (
        <div role="status" className="ph-status-msg">
          {message}
        </div>
      )}

      {/* 4 ô tóm tắt nhanh */}
      <div className="ph-kpi-row">
        <div className="ph-kpi ph-kpi--ok">
          <span className="ph-kpi-label">Video hoàn thành</span>
          <strong className="ph-kpi-value">{totals.uploaded}</strong>
        </div>
        <div className={`ph-kpi ${totals.failed > 0 ? 'ph-kpi--err' : ''}`}>
          <span className="ph-kpi-label">Video bị lỗi</span>
          <strong className="ph-kpi-value">{totals.failed}</strong>
        </div>
        <div className="ph-kpi">
          <span className="ph-kpi-label">Chờ duyệt / Bị loại</span>
          <strong className="ph-kpi-value">{totals.reviewOrRejected}</strong>
        </div>
        <button
          type="button"
          className={`ph-kpi ph-kpi--btn ${health.alerts.length > 0 ? 'ph-kpi--warn' : ''}`}
          onClick={() => health.alerts.length > 0 && setShowAlerts((v) => !v)}
          disabled={health.alerts.length === 0}
          aria-expanded={showAlerts}
        >
          <span className="ph-kpi-label">Nguồn chưa ra video</span>
          <strong className="ph-kpi-value">
            {health.alerts.length}
            {health.alerts.length > 0 && (
              <span className="ph-kpi-toggle">
                {showAlerts ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
              </span>
            )}
          </strong>
        </button>
      </div>

      {/* Bảng gọn theo từng nguồn */}
      <div className="ph-table-wrap">
        <table className="ph-table">
          <thead>
            <tr>
              <th className="is-left">Nguồn</th>
              <th>Hoàn thành</th>
              <th>Bị lỗi</th>
              <th>Chờ duyệt / Loại</th>
              <th className="is-left">Drive &amp; Sheet</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([key, s]) => {
              const uploaded = s.uploaded ?? 0;
              const failed = s.failed ?? 0;
              const review = s.review ?? 0;
              const rejected = s.rejected ?? 0;
              const verified = s.verified ?? 0;
              const checkReq = s.check_required ?? 0;
              const unchecked = s.unchecked ?? 0;

              return (
                <tr key={key}>
                  <td className="is-left ph-source-name">{SOURCE_LABELS[key] || key}</td>
                  <td>
                    <span className={uploaded > 0 ? 'ph-num ph-num--ok' : 'ph-num ph-num--zero'}>
                      {uploaded || '—'}
                    </span>
                  </td>
                  <td>
                    <span className={failed > 0 ? 'ph-num ph-num--err' : 'ph-num ph-num--zero'}>
                      {failed || '—'}
                    </span>
                  </td>
                  <td>
                    {review + rejected > 0 ? (
                      <span className="ph-num ph-num--muted">
                        {review > 0 ? `${review} chờ` : ''}
                        {review > 0 && rejected > 0 ? ' · ' : ''}
                        {rejected > 0 ? `${rejected} loại` : ''}
                      </span>
                    ) : (
                      <span className="ph-num ph-num--zero">—</span>
                    )}
                  </td>
                  <td className="is-left">
                    {uploaded === 0 ? (
                      <span className="ph-badge ph-badge--idle">Chưa có video</span>
                    ) : checkReq > 0 ? (
                      <span className="ph-badge ph-badge--err">
                        <XCircle size={12} /> Lệch {checkReq} video
                      </span>
                    ) : unchecked > 0 ? (
                      <span className="ph-badge ph-badge--muted">
                        Chưa kiểm tra ({unchecked})
                      </span>
                    ) : (
                      <span className="ph-badge ph-badge--ok">
                        <CheckCircle2 size={12} /> Khớp đủ {verified}/{uploaded}
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Thanh cảnh báo thu gọn — chỉ bung khi người dùng bấm xem */}
      {health.alerts.length > 0 && (
        <div className="ph-alerts-box">
          <button
            type="button"
            className="ph-alerts-summary"
            onClick={() => setShowAlerts((v) => !v)}
            aria-expanded={showAlerts}
          >
            <span className="ph-alerts-summary-left">
              <AlertTriangle size={15} />
              <span>
                <strong>{health.alerts.length} nguồn</strong> nhiều lượt liên tiếp chưa có video mới
                <span className="ph-alerts-breakdown">
                  {' '}
                  ({alertGroups.map(([src, cnt]) => `${SOURCE_LABELS[src] || src}: ${cnt}`).join(' · ')})
                </span>
              </span>
            </span>
            <span className="ph-alerts-toggle">
              {showAlerts ? 'Thu gọn' : 'Xem chi tiết'}
              {showAlerts ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
            </span>
          </button>

          {showAlerts && (
            <div className="ph-alerts-body">
              {alertGroups.length > 1 && (
                <div className="ph-alerts-filters">
                  <button
                    type="button"
                    className={`ph-filter-chip ${alertFilter === 'all' ? 'is-active' : ''}`}
                    onClick={() => setAlertFilter('all')}
                  >
                    Tất cả ({health.alerts.length})
                  </button>
                  {alertGroups.map(([src, cnt]) => (
                    <button
                      key={src}
                      type="button"
                      className={`ph-filter-chip ${alertFilter === src ? 'is-active' : ''}`}
                      onClick={() => setAlertFilter(src)}
                    >
                      {SOURCE_LABELS[src] || src} ({cnt})
                    </button>
                  ))}
                </div>
              )}

              <div className="ph-alerts-list">
                {filteredAlerts.map((a) => {
                  const fmt = formatAlertName(a.name);
                  return (
                    <div key={`${a.source}:${a.name}:${a.channel}`} className="ph-alert-row">
                      <span className="ph-alert-src">{SOURCE_LABELS[a.source] || a.source}</span>
                      <span className="ph-alert-name">
                        {fmt.href ? (
                          <a href={fmt.href} target="_blank" rel="noreferrer">
                            {fmt.label}
                            <ExternalLink size={11} />
                          </a>
                        ) : (
                          fmt.label
                        )}
                      </span>
                      {a.channel && <span className="ph-alert-ch">@{a.channel.replace(/^@/, '')}</span>}
                      <span className="ph-alert-runs">{a.runs} lượt trống</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
