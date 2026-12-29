import ToolTabs from '../components/ui/ToolTabs';
import {
  AlertCircle,
  CheckCircle2,
  History,
  KeyRound,
  PlaySquare,
  Shuffle,
  Terminal,
} from 'lucide-react';
import ToolPageHeader from '../components/ui/ToolPageHeader';
import YouTubeCookiesPanel from '../features/youtube/components/YouTubeCookiesPanel';
import YouTubeHistoryTab from '../features/youtube/components/YouTubeHistoryTab';
import YouTubePipelineTab from '../features/youtube/components/YouTubePipelineTab';
import YouTubeRepurposeTab from '../features/youtube/components/YouTubeRepurposeTab';
import YouTubeSourcesTab from '../features/youtube/components/YouTubeSourcesTab';
import { useYouTubeController } from '../features/youtube/useYouTubeController';
import './ToolYouTube.css';

export default function ToolYouTube() {
  const ctrl = useYouTubeController();

  return (
    <div className="yt-page">
      <ToolPageHeader
        title="YouTube Shorts"
        description="Chọn nguồn YouTube và kênh TikTok nhận video."
        status={
          <span className={`status-pill ${ctrl.isRunning ? 'status-pill--success' : 'status-pill--info'}`}>
            <PlaySquare size={13} />{' '}
            {ctrl.runningCount > 1
              ? `Đang chạy ${ctrl.runningCount} luồng song song`
              : ctrl.isRunning
                ? 'Đang chạy 1 luồng...'
                : `${ctrl.sources.length} nguồn YouTube`}
          </span>
        }
      />

      <div className="hub-tab-line">
        <ToolTabs ariaLabel="YouTube Shorts" activeTab={ctrl.activeTab} onChange={ctrl.switchTab}
          tabs={[
            {id:'sources',label:'Nguồn và phân kênh',icon:PlaySquare},
            {id:'repurpose',label:'Đảo kênh cũ',icon:Shuffle},
            {id:'pipeline',label:'Sản xuất và nhật ký',icon:Terminal},
            {id:'history',label:'Lịch sử',icon:History},
          ]}/>
        <button
          type="button"
          className={`yt-tab-btn ${ctrl.showCookiePanel ? 'active' : ''}`}
          style={{
            marginLeft: 'auto',
            color: ctrl.cookieStatus?.has_cookies ? '#047857' : '#b45309',
            borderColor: ctrl.cookieStatus?.has_cookies ? '#a7f3d0' : '#fde68a',
            background: ctrl.cookieStatus?.has_cookies ? '#ecfdf5' : '#fffbeb',
          }}
          aria-expanded={ctrl.showCookiePanel}
          onClick={() => ctrl.setShowCookiePanel((prev) => !prev)}
          title="Dán Cookie YouTube (dự phòng cho video giới hạn đăng nhập/độ tuổi)"
        >
          <KeyRound size={14} />{' '}
          {ctrl.cookieStatus?.has_cookies
            ? `Cookie YT (${ctrl.cookieStatus.cookie_count})`
            : 'Chưa có Cookie YT'}
        </button>

      </div>

      {ctrl.showCookiePanel && (
        <YouTubeCookiesPanel
          cookieStatus={ctrl.cookieStatus}
          rawCookieText={ctrl.rawCookieText}
          savingCookies={ctrl.savingCookies}
          onChangeText={ctrl.setRawCookieText}
          onSave={() => void ctrl.handleSaveCookies()}
          onDelete={() => void ctrl.handleDeleteCookies()}
          onClose={() => ctrl.setShowCookiePanel(false)}
        />
      )}

      {ctrl.notice && (
        <div
          role={ctrl.notice.type === 'err' ? 'alert' : 'status'}
          className={`yt-notice ${ctrl.notice.type === 'ok' ? 'yt-notice--ok' : 'yt-notice--err'}`}
        >
          {ctrl.notice.type === 'ok' ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
          <span>{ctrl.notice.text}</span>
        </div>
      )}

      {ctrl.activeTab === 'sources' && <YouTubeSourcesTab ctrl={ctrl} />}
      {ctrl.activeTab === 'repurpose' && <YouTubeRepurposeTab ctrl={ctrl} />}
      {ctrl.activeTab === 'pipeline' && <YouTubePipelineTab ctrl={ctrl} />}
      {ctrl.activeTab === 'history' && (
        <YouTubeHistoryTab
          history={ctrl.history}
          loadingHistory={ctrl.loadingHistory}
          onRefresh={() => void ctrl.fetchHistory()}
        />
      )}
    </div>
  );
}
