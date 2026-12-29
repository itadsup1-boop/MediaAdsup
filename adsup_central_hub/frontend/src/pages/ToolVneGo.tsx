import ToolTabs from '../components/ui/ToolTabs';
import { History, Sliders, Workflow } from 'lucide-react';
import ToolPageHeader from '../components/ui/ToolPageHeader';
import NewsVideosConfigTab from '../features/news_videos/components/NewsVideosConfigTab';
import NewsVideosHistoryTab from '../features/news_videos/components/NewsVideosHistoryTab';
import NewsVideosPipelineTab from '../features/news_videos/components/NewsVideosPipelineTab';
import { getSourceStyle } from '../features/news_videos/types';
import { useNewsVideosController } from '../features/news_videos/useNewsVideosController';

export default function ToolVneGo() {
  const ctrl = useNewsVideosController();

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
      <ToolPageHeader
        title="Video nhà báo"
        description="Quét video theo chuyên mục và phân phối đến từng kênh."
        status={
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '6px 12px',
              borderRadius: 999,
              fontSize: 12,
              fontWeight: 700,
              background: ctrl.status.is_running ? '#dcfce7' : '#f1f5f9',
              color: ctrl.status.is_running ? '#15803d' : '#475569',
              border: '1px solid #e2e8f0',
            }}
          >
            <span
              style={{
                width: 8,
                height: 8,
                borderRadius: '50%',
                background: ctrl.status.is_running ? '#16a34a' : '#94a3b8',
              }}
            />
            {ctrl.status.is_running ? `Đang chạy (PID ${ctrl.status.pid})` : 'Đang chờ'}
          </span>
        }
      />

      <ToolTabs ariaLabel="Video nhà báo" activeTab={ctrl.activeTab}
        onChange={(id)=>{ctrl.setActiveTab(id);if(id==='history')void ctrl.fetchHistory()}}
        tabs={[
          {id:'pipeline',label:'Sản xuất',icon:Workflow},
          {id:'config',label:'Nguồn và phân kênh',icon:Sliders},
          {id:'history',label:`Lịch sử (${ctrl.historyItems.length})`,icon:History},
        ]}/>
      {/* Thanh bật/tắt nhanh nguồn báo điện tử */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          flexWrap: 'wrap',
          padding: '10px 14px',
          background: '#ffffff',
          border: '1px solid var(--border)',
          borderRadius: 12,
        }}
      >
        <span style={{ fontSize: 12, fontWeight: 700, color: '#475569', textTransform: 'uppercase', letterSpacing: '0.03em' }}>
          Nguồn nhà báo:
        </span>
        {ctrl.allSources.map((src) => {
          const active = (ctrl.config.enabled_sources || []).includes(src.id);
          const st = getSourceStyle(src.id);
          return (
            <button
              key={src.id}
              type="button"
              onClick={() => ctrl.quickToggleSourceAndSave(src.id)}
              title={`Bấm để bật/tắt nguồn ${src.label} (${src.url})`}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '5px 12px',
                borderRadius: 999,
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                background: active ? st.bg : '#f8fafc',
                color: active ? st.color : '#94a3b8',
                border: active ? `1px solid ${st.border}` : '1px solid #e2e8f0',
                transition: 'all 0.15s ease',
              }}
            >
              {active ? '●' : '○'} {src.label}
            </button>
          );
        })}
        <span style={{ fontSize: 12, color: '#94a3b8' }}>
          (Bấm vào từng nguồn để bật/tắt trực tiếp)
        </span>
      </div>

      {ctrl.activeTab === 'pipeline' && (
        <NewsVideosPipelineTab
          config={ctrl.config}
          status={ctrl.status}
          previewItems={ctrl.previewItems}
          previewLoading={ctrl.previewLoading}
          onPreview={ctrl.handlePreview}
          onStart={ctrl.handleStart}
          onStop={ctrl.handleStop}
          onRefreshStatus={ctrl.fetchStatus}
        />
      )}

      {ctrl.activeTab === 'config' && (
        <NewsVideosConfigTab
          config={ctrl.config}
          setConfig={ctrl.setConfig}
          allSources={ctrl.allSources}
          allCategories={ctrl.allCategories}
          allChannels={ctrl.allChannels}
          saving={ctrl.saving}
          onSave={ctrl.handleSaveConfig}
          onToggleSource={ctrl.toggleSource}
          onToggleCategory={ctrl.toggleCategory}
          onToggleChannel={ctrl.toggleChannel}
        />
      )}

      {ctrl.activeTab === 'history' && (
        <NewsVideosHistoryTab historyItems={ctrl.historyItems} onRefresh={ctrl.fetchHistory} />
      )}
    </div>
  );
}
