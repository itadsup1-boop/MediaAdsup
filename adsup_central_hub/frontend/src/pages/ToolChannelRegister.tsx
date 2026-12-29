import { useState } from 'react';
import { useToolTab } from '../components/ui/useToolTab';
import { ArrowLeft, ArrowRight, Hash, Layers, ListChecks, UserPlus } from 'lucide-react';
import { useChannelRegisterController } from '../features/channels/useChannelRegisterController';
import type { WizardStepId } from '../features/channels/types';
import StepIdentityEditorial from '../features/channels/components/StepIdentityEditorial';
import StepVoiceVisuals from '../features/channels/components/StepVoiceVisuals';
import StepMultiSources from '../features/channels/components/StepMultiSources';
import StepReviewAndResult from '../features/channels/components/StepReviewAndResult';
import RegisteredChannelsTab from '../features/channels/components/RegisteredChannelsTab';
import ChannelHashtagsTab from '../features/channels/components/ChannelHashtagsTab';
import '../features/channels/channels.css';

const STEPS: Array<{ id: WizardStepId; num: number; title: string; subtitle: string }> = [
  { id: 'identity', num: 1, title: 'Định danh & Biên tập', subtitle: 'ID kênh, Profile AI, Auto-Router' },
  { id: 'voice_visuals', num: 2, title: 'Voice & Khung hình', subtitle: 'TTS 4 tone, Frame, Chữ & Sub' },
  { id: 'sources', num: 3, title: 'Gắn nhiều Nguồn', subtitle: 'TikTok, Facebook, Báo, VNE-GO' },
  { id: 'review', num: 4, title: 'Kiểm tra & Khởi tạo', subtitle: 'Đồng bộ 1 chạm tất cả nguồn' },
];

export default function ToolChannelRegister() {
  const [activeTab, switchTab] = useToolTab(['register', 'list', 'hashtags'] as const);
  const [focusHashtagChannel, setFocusHashtagChannel] = useState('');
  const controller = useChannelRegisterController();

  const currentIdx = STEPS.findIndex((s) => s.id === controller.step);

  const handleSelectExistingForEdit = (channelId: string) => {
    controller.setIdentity((prev) => ({
      ...prev,
      channel_id: channelId,
      email: controller.options?.channel_presets?.[channelId]?.account_email || prev.email,
    }));
    controller.applyTemplateChannel(channelId);
    controller.setStep('identity');
    switchTab('register');
  };

  const handleOpenHashtagsForChannel = (channelId: string) => {
    setFocusHashtagChannel(channelId);
    switchTab('hashtags');
  };

  return (
    <section className="ch-page">
      <header className="ch-hero">
        <div>
          <h1><UserPlus size={22} /> Quản lý kênh</h1>
          <p>Thiết lập nội dung, giọng đọc, hình ảnh, hashtag và nguồn cho từng kênh.</p>
        </div>
        <div className="ch-mode-tabs">
          <button
            type="button"
            className={`ch-mode-tab ${activeTab === 'register' ? 'is-active' : ''}`}
            onClick={() => switchTab('register')}
          >
            <Layers size={15} /> Thêm kênh
          </button>
          <button
            type="button"
            className={`ch-mode-tab ${activeTab === 'list' ? 'is-active' : ''}`}
            onClick={() => switchTab('list')}
          >
            <ListChecks size={15} /> Danh sách kênh ({controller.registered.length})
          </button>
          <button
            type="button"
            className={`ch-mode-tab ${activeTab === 'hashtags' ? 'is-active' : ''}`}
            onClick={() => {
              setFocusHashtagChannel('');
              switchTab('hashtags');
            }}
          >
            <Hash size={15} /> Quản lý Hashtag
          </button>
        </div>
      </header>

      {activeTab === 'hashtags' ? (
        <ChannelHashtagsTab focusChannelId={focusHashtagChannel} />
      ) : activeTab === 'list' ? (
        <RegisteredChannelsTab
          controller={controller}
          onSelectForEdit={handleSelectExistingForEdit}
          onOpenHashtags={handleOpenHashtagsForChannel}
        />
      ) : (
        <>
          <nav className="ch-stepper" aria-label="Các bước đăng ký kênh">
            {STEPS.map((s) => (
              <button
                key={s.id}
                type="button"
                className={`ch-step-btn ${controller.step === s.id ? 'is-active' : ''}`}
                onClick={() => controller.setStep(s.id)}
              >
                <span className="ch-step-num">{s.num}</span>
                <div>
                  <strong>{s.title}</strong>
                  <small>{s.subtitle}</small>
                </div>
              </button>
            ))}
          </nav>

          {controller.step === 'identity' && <StepIdentityEditorial controller={controller} />}
          {controller.step === 'voice_visuals' && <StepVoiceVisuals controller={controller} />}
          {controller.step === 'sources' && <StepMultiSources controller={controller} />}
          {controller.step === 'review' && <StepReviewAndResult controller={controller} />}

          <div className="ch-footer-nav">
            <button
              type="button"
              className="ch-btn ch-btn--outline"
              disabled={currentIdx <= 0}
              onClick={() => controller.setStep(STEPS[Math.max(0, currentIdx - 1)].id)}
            >
              <ArrowLeft size={16} /> Bước trước
            </button>

            {currentIdx < STEPS.length - 1 && (
              <button
                type="button"
                className="ch-btn ch-btn--primary"
                onClick={() => controller.setStep(STEPS[Math.min(STEPS.length - 1, currentIdx + 1)].id)}
              >
                Tiếp theo: {STEPS[currentIdx + 1].title} <ArrowRight size={16} />
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
