import { Link } from 'react-router-dom';
import ToolPageHeader from '../components/ui/ToolPageHeader';
import ToolTabs from '../components/ui/ToolTabs';
import { PlusCircle, Workflow, FileJson, Monitor, History, Type, Target, Image, BrainCircuit } from 'lucide-react';
import ImportJsonPanel from '../features/article/components/importJson/ImportJsonPanel';
import { useAuth } from '../context/AuthContext';
import { ArticleChromeTab } from '../features/article/components/ArticleChromeTab';
import {
  ArticleAssetsTab,
  ArticlePromptTab,
  ArticleVisualTab,
} from '../features/article/components/ArticleConfigTabs';
import { ArticleHistoryTab } from '../features/article/components/ArticleHistoryTab';
import { ArticlePipelineTab } from '../features/article/components/ArticlePipelineTab';
import { ArticleProfileTab } from '../features/article/components/ArticleProfileTab';
import { useArticleController } from '../features/article/useArticleController';

export default function ToolArticle() {
  const { isAdmin } = useAuth();
  const ctrl = useArticleController();

  return (
    <div>
      <ToolPageHeader title="Bài báo" description="Quản lý nguồn tin và dựng video từ bài viết hoặc JSON." status={
        isAdmin && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', background: 'rgba(255,255,255,0.06)', borderRadius: '8px', padding: '4px 10px' }}>
            <span style={{ fontSize: '13px', fontWeight: 600, color: 'var(--text-secondary)' }}>Trợ lý AI</span>
            <button
              type="button"
              className={`btn ${ctrl.aiProvider === 'chatgpt' ? 'btn-primary' : 'btn-ghost'}`}
              style={{ padding: '3px 10px', fontSize: '12px', borderRadius: '6px' }}
              onClick={() => ctrl.handleSetAiProvider('chatgpt')}
            >
              ChatGPT
            </button>
            <button
              type="button"
              className={`btn ${ctrl.aiProvider === 'gemini' ? 'btn-primary' : 'btn-ghost'}`}
              style={{ padding: '3px 10px', fontSize: '12px', borderRadius: '6px' }}
              onClick={() => ctrl.handleSetAiProvider('gemini')}
            >
              Gemini
            </button>
          </div>
        )
      }/>

      {!isAdmin && !ctrl.sourcesLoading && ctrl.uniqueChannels.length === 0 && (
        <div style={{ background: '#eff6ff', border: '1px solid #bfdbfe', marginBottom: '1rem', padding: '0.85rem 1rem', borderRadius: '10px', color: '#1e40af', fontSize: '0.88rem', display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '10px' }}>
          <span>Bạn chưa có kênh riêng nào. Hãy tạo kênh đầu tiên để bắt đầu quản lý nguồn báo và tự động dựng video.</span>
          <Link to="/channels" className="btn btn-primary" style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: '6px', padding: '0.45rem 0.9rem', fontSize: '0.84rem' }}>
            <PlusCircle size={15} /> Đăng Ký Kênh Mới
          </Link>
        </div>
      )}

      <ToolTabs ariaLabel="Công cụ bài báo" activeTab={ctrl.activeTab} onChange={ctrl.setActiveTab}
        tabs={[
          {id:'pipeline',label:'Sản xuất',icon:Workflow},
          {id:'import',label:'Nhập JSON',icon:FileJson},
          {id:'history',label:'Lịch sử',icon:History},
          {id:'profile',label:'Nội dung',icon:Target},
          {id:'visual',label:'Chữ trên video',icon:Type},
          {id:'assets',label:'Khung và logo',icon:Image},
          {id:'chrome',label:'Trình duyệt',icon:Monitor},
          ...(isAdmin ? [{id:'prompt' as const,label:'Prompt',icon:BrainCircuit}] : []),
        ]}/>
      <div className="tabs-container">
        {ctrl.activeTab === 'pipeline' && (
          <ArticlePipelineTab
            uniqueChannels={ctrl.uniqueChannels}
            sources={ctrl.sources}
            sourcesLoading={ctrl.sourcesLoading}
            isAdmin={isAdmin}
            newSource={ctrl.newSource}
            setNewSource={ctrl.setNewSource}
            isRunning={ctrl.isRunning}
            logs={ctrl.logs}
            terminalRef={ctrl.terminalRef}
            onAddSource={ctrl.handleAddSource}
            onRefreshSources={() => ctrl.fetchSources()}
            onToggleActive={ctrl.handleToggleSourceActive}
            onToggleHideChrome={ctrl.handleToggleSourceHideChrome}
            onDeleteSource={ctrl.handleDeleteSource}
            onStart={ctrl.handleStart}
            onStop={ctrl.handleStop}
            onStartOnce={ctrl.handleStartOnce}
          />
        )}

        {ctrl.activeTab === 'import' && <ImportJsonPanel channels={ctrl.uniqueChannels} />}

        {ctrl.activeTab === 'history' && (
          <ArticleHistoryTab
            processedLinks={ctrl.processedLinks}
            processedCount={ctrl.processedCount}
            processedSearch={ctrl.processedSearch}
            setProcessedSearch={ctrl.setProcessedSearch}
            processedLoading={ctrl.processedLoading}
            processedDuplicates={ctrl.processedDuplicates}
            onFetchProcessedLinks={() => ctrl.fetchProcessedLinks()}
          />
        )}

        {ctrl.activeTab === 'chrome' && (
          <ArticleChromeTab
            uniqueChannels={ctrl.uniqueChannels}
            onOpenGeminiChrome={ctrl.handleOpenGeminiChrome}
            onOpenChrome={ctrl.handleOpenChrome}
            onImportCookies={ctrl.handleImportArticleCookies}
          />
        )}

        {ctrl.activeTab === 'visual' && (
          <ArticleVisualTab
            selectedChannel={ctrl.selectedChannel}
            uniqueChannels={ctrl.uniqueChannels}
            config={ctrl.config}
            onChannelChange={ctrl.handleChannelChange}
            onConfigUpdate={ctrl.handleConfigUpdate}
            onSaveConfig={ctrl.handleSaveConfig}
          />
        )}

        {ctrl.activeTab === 'profile' && (
          <ArticleProfileTab
            selectedChannel={ctrl.selectedChannel}
            uniqueChannels={ctrl.uniqueChannels}
            contentProfile={ctrl.contentProfile}
            onChannelChange={ctrl.handleChannelChange}
            onProfileUpdate={ctrl.handleProfileUpdate}
            onSaveConfig={ctrl.handleSaveConfig}
          />
        )}

        {ctrl.activeTab === 'assets' && (
          <ArticleAssetsTab
            selectedChannel={ctrl.selectedChannel}
            uniqueChannels={ctrl.uniqueChannels}
            config={ctrl.config}
            library={ctrl.library}
            onChannelChange={ctrl.handleChannelChange}
          />
        )}

        {isAdmin && ctrl.activeTab === 'prompt' && (
          <ArticlePromptTab
            promptContent={ctrl.promptContent}
            setPromptContent={ctrl.setPromptContent}
            onSavePrompt={ctrl.handleSavePrompt}
          />
        )}
      </div>
    </div>
  );
}
