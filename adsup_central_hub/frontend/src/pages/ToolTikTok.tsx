import TikTokAccountsTab from '../features/tiktok/components/TikTokAccountsTab';
import TikTokApiTab from '../features/tiktok/components/TikTokApiTab';
import TikTokChannelsTab from '../features/tiktok/components/TikTokChannelsTab';
import TikTokContentTab from '../features/tiktok/components/TikTokContentTab';
import TikTokDashboardTab from '../features/tiktok/components/TikTokDashboardTab';
import TikTokTabs from '../features/tiktok/components/TikTokTabs';
import type { TikTokTabId } from '../features/tiktok/components/TikTokTabs';
import { useTikTokController } from '../features/tiktok/useTikTokController';
import { useAuth } from '../context/AuthContext';
import ToolPageHeader from '../components/ui/ToolPageHeader';
import '../features/tiktok/tiktok.css';

export default function ToolTikTok() {
  const { isAdmin } = useAuth();
  const controller = useTikTokController();

  return (
    <div className="tiktok-page">
      <ToolPageHeader
        title="TikTok"
        description="Theo dõi hoạt động và phân phối video theo kênh."
        status={
          isAdmin ? (
            <span className={`tiktok-page__status ${controller.isRunning ? 'is-running' : ''}`}>
              <span aria-hidden="true" />
              {controller.isRunning ? 'Đang vận hành' : 'Đang dừng'}
            </span>
          ) : undefined
        }
      />

      {controller.accountsError && <div role="alert" className="hub-error">
        {controller.accountsError} <button onClick={controller.fetchAccounts}>Thử lại</button>
      </div>}
      <TikTokTabs
        activeTab={controller.activeTab}
        showApiTab={isAdmin}
        onChange={(tab: TikTokTabId) => controller.setActiveTab(tab)}
      />

      {controller.activeTab === 'dashboard' && <TikTokDashboardTab controller={controller} />}
      {controller.activeTab === 'accounts' && <TikTokAccountsTab controller={controller} />}
      {controller.activeTab === 'channels' && <TikTokChannelsTab controller={controller} />}
      {controller.activeTab === 'content' && <TikTokContentTab controller={controller} />}
      {isAdmin && controller.activeTab === 'api' && <TikTokApiTab controller={controller} />}
    </div>
  );
}
