import { Camera, RefreshCw, Save, Trash2 } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';

import { articleApi } from '../../../api/articleApi';
import { tiktokSampleApi, type TikTokSourceSampleResponse } from '../../../api/tiktokSampleApi';
import TitlePositionEditor from '../../../components/editors/TitlePositionEditor';
import EditModePreviewStudio from '../../../components/editors/EditModePreviewStudio';
import {
  mapTikTokEditModeToCatalogId,
  type CustomEditModeRecord,
  type EditModeId,
  type EditModeOverrides,
} from '../../../components/editors/editModesCatalog';
import {
  DEFAULT_CONTENT_TEXT_SETTINGS,
  DEFAULT_TITLE_TEXT_SETTINGS,
} from '../contentProfiles';
import type { TikTokController } from '../useTikTokController';

type Props = { controller: TikTokController };

function channelLabel(url: string) {
  const match = String(url || '').match(/@([^/?]+)/);
  return match ? `@${match[1]}` : url || 'Kênh chưa đặt tên';
}

export default function TikTokChannelsTab({ controller }: Props) {
  const [selectedChannelIndex, setSelectedChannelIndex] = useState(0);
  const [activeFrameTab, setActiveFrameTab] = useState<'intro' | 'content'>('intro');
  const [activeSampleSlot, setActiveSampleSlot] = useState<'intro' | 'clean'>('intro');
  const [sourceNameDraft, setSourceNameDraft] = useState('');
  const [sourceNameSaveState, setSourceNameSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
  const [sourceNameError, setSourceNameError] = useState('');
  const [studioOverrides, setStudioOverrides] = useState<Record<string, EditModeOverrides>>({});
  const [studioCustomModes, setStudioCustomModes] = useState<CustomEditModeRecord[]>([]);
  const [samplesByUrl, setSamplesByUrl] = useState<Record<string, TikTokSourceSampleResponse>>({});
  const [capturingUrl, setCapturingUrl] = useState<string>('');
  const [sampleErrorByUrl, setSampleErrorByUrl] = useState<Record<string, string>>({});
  const [batchCaptureStatus, setBatchCaptureStatus] = useState<string>('');
  const account = useMemo(
    () => controller.accounts.find((item) => item.tiktok_id === controller.selectedAccountId),
    [controller.accounts, controller.selectedAccountId],
  );
  const channels = account?.channels || [];
  const channel = channels[selectedChannelIndex];
  const activeChannelUrl = String(channel?.url || '').trim();
  const channelsUrlKey = useMemo(
    () =>
      channels
        .map((item: any) => String(item?.url || '').trim())
        .filter(Boolean)
        .join('|'),
    [channels],
  );

  // Sync default preview photo with the active Frame tab (Intro -> có frame, Content -> không frame)
  useEffect(() => {
    setActiveSampleSlot(activeFrameTab === 'content' ? 'clean' : 'intro');
  }, [activeFrameTab, selectedChannelIndex]);

  // Load cached snapshots for every source channel of the selected account
  useEffect(() => {
    const urls: string[] = Array.from(
      new Set(channelsUrlKey.split('|').filter(Boolean)),
    );
    if (!urls.length) return;
    let active = true;
    Promise.all(
      urls.map(async (url) => {
        try {
          const data = await tiktokSampleApi.getCachedSample(url);
          return [url, data] as const;
        } catch {
          return null;
        }
      }),
    ).then((entries) => {
      if (!active) return;
      setSamplesByUrl((prev) => {
        const next = { ...prev };
        for (const entry of entries) {
          if (entry) next[entry[0]] = entry[1];
        }
        return next;
      });
    });
    return () => {
      active = false;
    };
  }, [controller.selectedAccountId, channelsUrlKey]);

  const handleCaptureSourceSample = useCallback(async (sourceUrl: string, force = false) => {
    const cleanUrl = sourceUrl.trim();
    if (!cleanUrl) return;
    setCapturingUrl(cleanUrl);
    setSampleErrorByUrl((prev) => ({ ...prev, [cleanUrl]: '' }));
    try {
      const { ok, status, data } = await tiktokSampleApi.captureSample(cleanUrl, force);
      if (!ok || !data?.exists) {
        throw new Error(data?.detail || `Không chụp được video mẫu (HTTP ${status}).`);
      }
      setSamplesByUrl((prev) => ({ ...prev, [cleanUrl]: data }));
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Lỗi tải video mới nhất để chụp mẫu.';
      setSampleErrorByUrl((prev) => ({ ...prev, [cleanUrl]: msg }));
    } finally {
      setCapturingUrl((prev) => (prev === cleanUrl ? '' : prev));
    }
  }, []);

  const handleBatchCaptureMissing = async () => {
    const targets = channels
      .map((item: any) => String(item?.url || '').trim())
      .filter((url: string) => Boolean(url) && !samplesByUrl[url]?.exists);
    const list = targets.length > 0
      ? targets
      : channels.map((item: any) => String(item?.url || '').trim()).filter(Boolean);
    if (!list.length || batchCaptureStatus) return;

    const forceAll = targets.length === 0;
    for (let i = 0; i < list.length; i++) {
      const url = list[i];
      setBatchCaptureStatus(`Đang chụp ${i + 1}/${list.length}...`);
      await handleCaptureSourceSample(url, forceAll);
    }
    setBatchCaptureStatus('');
  };

  useEffect(() => {
    setSelectedChannelIndex(0);
    if (!controller.selectedAccountId) {
      setStudioOverrides({});
      setStudioCustomModes([]);
      return;
    }
    let active = true;
    articleApi
      .getConfig(controller.selectedAccountId)
      .then((cfg) => {
        if (!active || !cfg) return;
        setStudioOverrides(
          cfg.edit_mode_overrides && typeof cfg.edit_mode_overrides === 'object'
            ? cfg.edit_mode_overrides
            : {},
        );
        setStudioCustomModes(Array.isArray(cfg.custom_edit_modes) ? cfg.custom_edit_modes : []);
      })
      .catch(() => {
        if (!active) return;
        setStudioOverrides({});
        setStudioCustomModes([]);
      });
    return () => {
      active = false;
    };
  }, [controller.selectedAccountId]);
  useEffect(() => {
    if (selectedChannelIndex >= channels.length) setSelectedChannelIndex(Math.max(0, channels.length - 1));
  }, [channels.length, selectedChannelIndex]);
  useEffect(() => {
    setSourceNameDraft(String(channel?.source_name || ''));
    setSourceNameSaveState('idle');
    setSourceNameError('');
  }, [controller.selectedAccountId, selectedChannelIndex, channel?.source_name, channel?.url]);

  const saveSourceName = async () => {
    setSourceNameSaveState('saving');
    setSourceNameError('');
    try {
      const savedName = await controller.handleUpdateChannelSourceName(selectedChannelIndex, sourceNameDraft);
      setSourceNameDraft(savedName);
      setSourceNameSaveState('saved');
    } catch (error) {
      setSourceNameSaveState('error');
      setSourceNameError(error instanceof Error ? error.message : 'Không lưu được tên nguồn.');
    }
  };

  const titleSettings = {
    ...DEFAULT_TITLE_TEXT_SETTINGS,
    ...(channel?.render_settings?.text_overlay_settings || {}),
  };

  const contentSettings = {
    ...DEFAULT_CONTENT_TEXT_SETTINGS,
    ...(channel?.render_settings?.text_content_settings || {}),
  };

  const contentFrameFilename = channel?.render_settings?.assets?.content_frame_filename ?? '';
  const contentFallbackUrl = controller.selectedAccountId
    ? `/api/article/channel-image/${encodeURIComponent(controller.selectedAccountId)}/frame_content.png`
    : '';

  return (
    <section className="tiktok-tab-panel" aria-label="Quản lý kênh nguồn TikTok">
      <article className="tiktok-card">
        <div className="tiktok-card__header"><div><h3>Chọn tài khoản đích và kênh nguồn</h3><p>Mỗi tài khoản có danh sách nguồn và bố cục title riêng.</p></div></div>
        <div className="channel-create-grid">
          <label><span>Tài khoản TikTok đích</span><select className="tiktok-select" value={controller.selectedAccountId} onChange={(event) => controller.setSelectedAccountId(event.target.value)}><option value="">Chọn tài khoản</option>{controller.accounts.map((item) => <option value={item.tiktok_id} key={item.tiktok_id}>{item.tiktok_id}</option>)}</select></label>
          <label><span>Tên nguồn</span><input className="tiktok-input" value={controller.newChannel.source_name} onChange={(event) => controller.setNewChannel({ ...controller.newChannel, source_name: event.target.value })} placeholder="VD: Tin nhanh 3 phút" /></label>
          <label className="channel-url-field"><span>URL kênh nguồn</span><input className="tiktok-input" value={controller.newChannel.url} onChange={(event) => controller.setNewChannel({ ...controller.newChannel, url: event.target.value })} placeholder="https://tiktok.com/@..." /></label>
          <label><span>Limit</span><input className="tiktok-input" type="number" min="1" value={controller.newChannel.limit} onChange={(event) => controller.setNewChannel({ ...controller.newChannel, limit: Number.parseInt(event.target.value) || 0 })} /></label>
          <button className="tiktok-btn tiktok-btn--primary" type="button" onClick={controller.handleAddChannel} disabled={!controller.selectedAccountId}>Thêm kênh</button>
        </div>
      </article>

      {!controller.selectedAccountId ? (
        <div className="tiktok-empty-state"><strong>Chưa chọn tài khoản</strong><span>Chọn một tài khoản TikTok để xem và chỉnh các kênh nguồn.</span></div>
      ) : (
        <div className="channel-workspace">
          <aside className="tiktok-card channel-list" aria-label={`Kênh của ${controller.selectedAccountId}`}>
            <div className="tiktok-card__header" style={{ flexDirection: 'column', alignItems: 'stretch', gap: '8px' }}>
              <div>
                <h3>Kênh của {controller.selectedAccountId}</h3>
                <p>{channels.length} nguồn</p>
              </div>
              {channels.length > 0 && (
                <button
                  type="button"
                  disabled={Boolean(batchCaptureStatus || capturingUrl)}
                  onClick={() => void handleBatchCaptureMissing()}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: '6px',
                    padding: '6px 10px',
                    borderRadius: '8px',
                    fontSize: '12px',
                    fontWeight: 700,
                    border: '1px solid #c7d2fe',
                    background: '#eef2ff',
                    color: '#3730a3',
                    cursor: batchCaptureStatus || capturingUrl ? 'wait' : 'pointer',
                  }}
                >
                  {batchCaptureStatus ? (
                    <>
                      <RefreshCw size={12} className="spin" /> {batchCaptureStatus}
                    </>
                  ) : (
                    <>
                      <Camera size={12} /> Chụp ảnh mẫu cho tất cả nguồn
                    </>
                  )}
                </button>
              )}
            </div>
            <div className="channel-list__items">
              {channels.map((item: any, index: number) => {
                const itemUrl = String(item?.url || '').trim();
                const hasSample = Boolean(samplesByUrl[itemUrl]?.exists);
                const isCapturingThis = capturingUrl === itemUrl;
                return (
                  <button
                    className={`channel-list-item ${selectedChannelIndex === index ? 'is-active' : ''}`}
                    type="button"
                    key={`${item.url}-${index}`}
                    onClick={() => setSelectedChannelIndex(index)}
                  >
                    <strong>{String(item.source_name || '').trim() || channelLabel(item.url)}</strong>
                    <span>{channelLabel(item.url)} · Limit: {item.limit} video</span>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px', marginTop: '3px' }}>
                      {isCapturingThis ? (
                        <em style={{ fontStyle: 'normal', fontSize: '10.5px', fontWeight: 700, color: '#4f46e5' }}>
                          Đang chụp video mới nhất...
                        </em>
                      ) : hasSample ? (
                        <em style={{ fontStyle: 'normal', fontSize: '10.5px', fontWeight: 700, color: '#047857' }}>
                          ✓ Đã có ảnh mẫu 2 mốc
                        </em>
                      ) : (
                        <em style={{ fontStyle: 'normal', fontSize: '10.5px', color: '#94a3b8' }}>
                          Chưa chụp ảnh mẫu
                        </em>
                      )}
                      {!String(item.source_name || '').trim() && <em className="source-name-missing-badge">Thiếu tên nguồn</em>}
                    </div>
                  </button>
                );
              })}
              {!channels.length && <span className="tiktok-empty-inline">Tài khoản chưa có kênh nguồn.</span>}
            </div>
          </aside>

          {channel && (
            <article className="tiktok-card channel-editor">
              <div className="tiktok-card__header channel-editor__header">
                <div><h3>Chỉnh dạng Edit & bố cục Frame Intro / Frame Content</h3><p>{channelLabel(channel.url)}</p></div>
                <button className="icon-action is-danger" type="button" onClick={() => controller.handleDeleteChannel(selectedChannelIndex)} aria-label="Xóa kênh đang chọn"><Trash2 size={17} /></button>
              </div>

              <div className={`source-name-editor ${String(channel.source_name || '').trim() ? '' : 'is-missing'}`}>
                <div className="source-name-editor__copy">
                  <strong>Tên nguồn hiển thị trên video</strong>
                  <span>
                    {String(channel.source_name || '').trim()
                      ? 'Tên này sẽ được dùng cho dòng “Nguồn: …”.'
                      : 'Nguồn này chưa có source_name. Hãy nhập tên đúng của kênh TikTok.'}
                  </span>
                </div>
                <div className="source-name-editor__controls">
                  <input
                    className="tiktok-input"
                    value={sourceNameDraft}
                    onChange={(event) => {
                      setSourceNameDraft(event.target.value);
                      setSourceNameSaveState('idle');
                      setSourceNameError('');
                    }}
                    placeholder={`Tên của ${channelLabel(channel.url)}`}
                    aria-label={`Tên nguồn cho ${channelLabel(channel.url)}`}
                  />
                  <button
                    className="tiktok-btn tiktok-btn--primary"
                    type="button"
                    disabled={!sourceNameDraft.trim() || sourceNameSaveState === 'saving'}
                    onClick={() => void saveSourceName()}
                  >
                    {sourceNameSaveState === 'saving' ? 'Đang lưu...' : 'Lưu tên nguồn'}
                  </button>
                </div>
                {sourceNameSaveState === 'saved' && <span className="source-name-editor__success" role="status">Đã lưu source_name.</span>}
                {sourceNameSaveState === 'error' && <span className="source-name-editor__error" role="alert">{sourceNameError}</span>}
              </div>

              <div style={{ marginBottom: 16 }}>
                <EditModePreviewStudio
                  selectedMode={mapTikTokEditModeToCatalogId(channel.render_settings?.edit_mode)}
                  onSelectMode={(modeId: EditModeId) => {
                    const nextTikTokMode =
                      modeId === 'hook_then_original'
                        ? 'Frame Intro + Gốc (Giống FB)'
                        : 'Có Frame Full (Tiktok)';
                    controller.handleChannelEditMode(selectedChannelIndex, nextTikTokMode);
                    if (modeId === 'hook_then_original') {
                      setActiveFrameTab('intro');
                    }
                  }}
                  channelId={controller.selectedAccountId}
                  introFrameUrlOverride={
                    channel.render_settings?.assets?.title_frame_filename
                      ? `/api/tiktok/frame-image/${encodeURIComponent(channel.render_settings.assets.title_frame_filename)}`
                      : undefined
                  }
                  contentFrameUrlOverride={
                    contentFrameFilename
                      ? `/api/tiktok/frame-image/${encodeURIComponent(contentFrameFilename)}`
                      : contentFallbackUrl || undefined
                  }
                  config={{
                    text_y1: Number(titleSettings.box_y_start),
                    text_y_content: Number(contentSettings.box_y_start),
                    text_w: Number(titleSettings.box_width_percentage),
                    text_size: Number(titleSettings.font_size),
                    text_color: String(titleSettings.text_color || '#ffffff'),
                    text_align: (titleSettings.text_align as 'left' | 'center' | 'right') || 'left',
                  }}
                  allowedModes={['full_ai_voiceover', 'hook_then_original']}
                  modeOverrides={studioOverrides}
                  customModes={studioCustomModes}
                  compact
                  savedDefaultMode={mapTikTokEditModeToCatalogId(channel.render_settings?.edit_mode)}
                />
              </div>

              <div
                style={{
                  display: 'flex',
                  gap: 8,
                  marginBottom: 14,
                  flexWrap: 'wrap',
                }}
              >
                <button
                  type="button"
                  onClick={() => setActiveFrameTab('intro')}
                  style={{
                    flex: '1 1 200px',
                    padding: '10px 14px',
                    borderRadius: 10,
                    fontSize: 13,
                    fontWeight: 700,
                    cursor: 'pointer',
                    border: activeFrameTab === 'intro' ? '1.5px solid #4f46e5' : '1px solid #cbd5e1',
                    background: activeFrameTab === 'intro' ? '#eef2ff' : '#ffffff',
                    color: activeFrameTab === 'intro' ? '#3730a3' : '#475569',
                  }}
                >
                  🎬 Frame Intro — Tiêu đề mở đầu
                </button>
                <button
                  type="button"
                  onClick={() => setActiveFrameTab('content')}
                  style={{
                    flex: '1 1 200px',
                    padding: '10px 14px',
                    borderRadius: 10,
                    fontSize: 13,
                    fontWeight: 700,
                    cursor: 'pointer',
                    border: activeFrameTab === 'content' ? '1.5px solid #059669' : '1px solid #cbd5e1',
                    background: activeFrameTab === 'content' ? '#ecfdf5' : '#ffffff',
                    color: activeFrameTab === 'content' ? '#047857' : '#475569',
                  }}
                >
                  🎞️ Frame Content — Nội dung chính
                </button>
              </div>

              {activeFrameTab === 'intro' ? (
                <TitlePositionEditor
                  key={`intro-${controller.selectedAccountId}-${selectedChannelIndex}`}
                  channelId={controller.selectedAccountId}
                  label={`🎬 Frame Intro — Căn Video & Tiêu đề (${channelLabel(channel.url)})`}
                  frameFilename={channel.render_settings?.assets?.title_frame_filename ?? ''}
                  yStart={Number(titleSettings.box_y_start)}
                  yEnd={titleSettings.box_y_end !== undefined ? Number(titleSettings.box_y_end) : undefined}
                  xOffset={Number(titleSettings.box_x_offset)}
                  boxWidth={Number(titleSettings.box_width_percentage)}
                  fontSize={Number(titleSettings.font_size)}
                  color={String(titleSettings.text_color || '#ffffff')}
                  strokeWidth={Number(titleSettings.stroke_width ?? 2)}
                  strokeColor={String(titleSettings.stroke_color || '#000000')}
                  textAlign={(titleSettings.text_align as 'left' | 'center' | 'right') || 'left'}
                  fontFilename={String(titleSettings.font_filename || 'RobotoCondensed-Bold.ttf')}
                  onChange={(updates) => controller.handleChannelTitleSettings(selectedChannelIndex, updates)}
                  videoStageKind="intro"
                  videoSettings={{
                    source_start: 2.0,
                    source_end: 5.0,
                    zoom_factor: 1.0,
                    manual_x_offset: 0,
                    manual_y_offset: 100,
                    fill_mode: 'auto',
                    ...(channel.render_settings?.title_settings || {}),
                  }}
                  onVideoSettingsChange={(updates) =>
                    controller.handleChannelIntroVideoSettings(selectedChannelIndex, updates)
                  }
                  samplePreview={samplesByUrl[activeChannelUrl] || null}
                  sampleLoading={capturingUrl === activeChannelUrl}
                  sampleError={sampleErrorByUrl[activeChannelUrl] || ''}
                  activeSampleSlot={activeSampleSlot}
                  onSelectSampleSlot={setActiveSampleSlot}
                  onCaptureSample={(force) => void handleCaptureSourceSample(activeChannelUrl, force)}
                />
              ) : (
                <TitlePositionEditor
                  key={`content-${controller.selectedAccountId}-${selectedChannelIndex}`}
                  channelId={controller.selectedAccountId}
                  label={`🎞️ Frame Content — Căn Video & Nội dung (${channelLabel(channel.url)})`}
                  frameFilename={contentFrameFilename}
                  frameUrl={contentFrameFilename ? '' : contentFallbackUrl}
                  sampleText="Tiêu đề gắn cố định trên Frame Content trong suốt phần nội dung"
                  yStart={Number(contentSettings.box_y_start)}
                  yEnd={contentSettings.box_y_end !== undefined ? Number(contentSettings.box_y_end) : undefined}
                  xOffset={Number(contentSettings.box_x_offset ?? 0)}
                  boxWidth={Number(contentSettings.box_width_percentage)}
                  fontSize={Number(contentSettings.font_size)}
                  color={String(contentSettings.text_color || '#ffffff')}
                  strokeWidth={Number(contentSettings.stroke_width ?? 0)}
                  strokeColor={String(contentSettings.stroke_color || '#000000')}
                  textAlign={(contentSettings.text_align as 'left' | 'center' | 'right') || 'left'}
                  fontFilename={String(contentSettings.font_filename || 'Inter_18pt-Bold.ttf')}
                  onChange={(updates) => controller.handleChannelContentSettings(selectedChannelIndex, updates)}
                  videoStageKind="content"
                  videoSettings={{
                    source_start: 10.0,
                    source_end: 'auto',
                    zoom_factor: 1.05,
                    manual_x_offset: 0,
                    manual_y_offset: -11,
                    fill_mode: 'auto',
                    ...(channel.render_settings?.content_settings || {}),
                  }}
                  onVideoSettingsChange={(updates) =>
                    controller.handleChannelContentVideoSettings(selectedChannelIndex, updates)
                  }
                  samplePreview={samplesByUrl[activeChannelUrl] || null}
                  sampleLoading={capturingUrl === activeChannelUrl}
                  sampleError={sampleErrorByUrl[activeChannelUrl] || ''}
                  activeSampleSlot={activeSampleSlot}
                  onSelectSampleSlot={setActiveSampleSlot}
                  onCaptureSample={(force) => void handleCaptureSourceSample(activeChannelUrl, force)}
                />
              )}

              <div className="subtitle-lock">
                <div><strong>Subtitle karaoke nguồn TikTok</strong><span>Đang khóa tắt. Video vẫn có title và lời đọc.</span></div>
                <span className="lock-badge">Đang tắt</span>
              </div>

              <div className="channel-editor__actions">
                <button className="tiktok-btn tiktok-btn--outline" type="button" onClick={() => controller.handleApplyTitleToAllChannels(selectedChannelIndex)}>Áp dụng chữ Intro &amp; Content cho tất cả nguồn</button>
                <button className="tiktok-btn tiktok-btn--primary" type="button" onClick={() => controller.handleSaveChannelRenderSettings(selectedChannelIndex)}><Save size={16} /> Lưu bố cục Video &amp; Chữ</button>
              </div>
            </article>
          )}
        </div>
      )}
    </section>
  );
}
