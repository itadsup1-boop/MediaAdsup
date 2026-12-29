import { useEffect, useMemo, useState } from 'react';
import {
  CheckCircle2,
  Plus,
  RefreshCw,
  Save,
  Search,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { channelsApi } from '../../../api/channelsApi';
import type { ChannelHashtagItem } from '../types';

function normalizeTag(raw: string): string {
  const cleaned = raw
    .normalize('NFC')
    .trim()
    .replace(/^#+/, '')
    .replace(/[^\p{L}\p{N}_]+/gu, '');
  return cleaned ? `#${cleaned}` : '';
}

function parseTagTokens(raw: string): string[] {
  const parts = raw
    .split(/[\s,;]+/)
    .flatMap((tok) => (tok.indexOf('#', 1) >= 0 ? tok.split('#') : [tok]))
    .map((tok) => normalizeTag(tok))
    .filter(Boolean);
  const out: string[] = [];
  const seen = new Set<string>();
  for (const tag of parts) {
    const key = tag.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      out.push(tag);
    }
  }
  return out;
}

type Props = {
  focusChannelId?: string;
};

export default function ChannelHashtagsTab({ focusChannelId = '' }: Props) {
  const [items, setItems] = useState<ChannelHashtagItem[]>([]);
  const [originalMap, setOriginalMap] = useState<Record<string, string>>({});
  const [draftInputs, setDraftInputs] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [savingId, setSavingId] = useState<string | null>(null);
  const [savingAll, setSavingAll] = useState(false);
  const [savedIds, setSavedIds] = useState<Record<string, boolean>>({});
  const [errorMsg, setErrorMsg] = useState('');
  const [statusMsg, setStatusMsg] = useState('');
  const [search, setSearch] = useState(focusChannelId);
  const [bulkInput, setBulkInput] = useState('');

  const snapshotKey = (it: Pick<ChannelHashtagItem, 'enabled' | 'hashtags' | 'strip_existing'>) =>
    JSON.stringify({
      enabled: Boolean(it.enabled),
      hashtags: it.hashtags,
      strip_existing: Boolean(it.strip_existing),
    });

  const loadData = async () => {
    setLoading(true);
    setErrorMsg('');
    try {
      const res = await channelsApi.getHashtags();
      const loaded = res.items || [];
      setItems(loaded);
      const nextOrig: Record<string, string> = {};
      for (const it of loaded) {
        nextOrig[it.channel_id] = snapshotKey(it);
      }
      setOriginalMap(nextOrig);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không tải được danh sách hashtag kênh.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, []);

  useEffect(() => {
    if (focusChannelId) {
      setSearch(focusChannelId);
    }
  }, [focusChannelId]);

  const visibleItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (it) =>
        it.channel_id.toLowerCase().includes(q) ||
        it.label.toLowerCase().includes(q) ||
        it.hashtags.some((t) => t.toLowerCase().includes(q)),
    );
  }, [items, search]);

  const dirtyItems = useMemo(
    () => items.filter((it) => snapshotKey(it) !== originalMap[it.channel_id]),
    [items, originalMap],
  );

  const updateItem = (channelId: string, updater: (prev: ChannelHashtagItem) => ChannelHashtagItem) => {
    setItems((prev) => prev.map((it) => (it.channel_id === channelId ? updater(it) : it)));
    setSavedIds((prev) => ({ ...prev, [channelId]: false }));
    setStatusMsg('');
  };

  const addTagsToChannel = (channelId: string, rawText: string) => {
    const parsed = parseTagTokens(rawText);
    if (!parsed.length) return;
    updateItem(channelId, (prev) => {
      const seen = new Set(prev.hashtags.map((t) => t.toLowerCase()));
      const merged = [...prev.hashtags];
      for (const tag of parsed) {
        if (!seen.has(tag.toLowerCase())) {
          seen.add(tag.toLowerCase());
          merged.push(tag);
        }
      }
      return {
        ...prev,
        hashtags: merged.slice(0, 30),
        hashtags_text: merged.slice(0, 30).join(' '),
      };
    });
    setDraftInputs((prev) => ({ ...prev, [channelId]: '' }));
  };

  const removeTagFromChannel = (channelId: string, tagToRemove: string) => {
    updateItem(channelId, (prev) => {
      const next = prev.hashtags.filter((t) => t.toLowerCase() !== tagToRemove.toLowerCase());
      return { ...prev, hashtags: next, hashtags_text: next.join(' ') };
    });
  };

  const applyBulkTagsToVisible = () => {
    const parsed = parseTagTokens(bulkInput);
    if (!parsed.length) return;
    const targetSet = new Set(visibleItems.map((it) => it.channel_id));
    setItems((prev) =>
      prev.map((it) => {
        if (!targetSet.has(it.channel_id)) return it;
        const seen = new Set(it.hashtags.map((t) => t.toLowerCase()));
        const merged = [...it.hashtags];
        for (const tag of parsed) {
          if (!seen.has(tag.toLowerCase())) {
            seen.add(tag.toLowerCase());
            merged.push(tag);
          }
        }
        return {
          ...it,
          hashtags: merged.slice(0, 30),
          hashtags_text: merged.slice(0, 30).join(' '),
        };
      }),
    );
    setBulkInput('');
    setStatusMsg(`Đã thêm ${parsed.join(' ')} vào ${visibleItems.length} kênh.`);
  };

  const handleSaveOne = async (item: ChannelHashtagItem) => {
    const pendingDraft = (draftInputs[item.channel_id] || '').trim();
    let finalTags = item.hashtags;
    if (pendingDraft) {
      const parsed = parseTagTokens(pendingDraft);
      const seen = new Set(finalTags.map((t) => t.toLowerCase()));
      finalTags = [...finalTags];
      for (const t of parsed) {
        if (!seen.has(t.toLowerCase())) {
          seen.add(t.toLowerCase());
          finalTags.push(t);
        }
      }
      setDraftInputs((prev) => ({ ...prev, [item.channel_id]: '' }));
    }

    setSavingId(item.channel_id);
    setErrorMsg('');
    try {
      const res = await channelsApi.saveChannelHashtags(item.channel_id, {
        enabled: item.enabled,
        hashtags: finalTags,
        strip_existing: item.strip_existing,
      });
      const updated = res.item;
      setItems((prev) =>
        prev.map((it) =>
          it.channel_id === item.channel_id
            ? { ...it, ...updated, label: it.label }
            : it,
        ),
      );
      setOriginalMap((prev) => ({
        ...prev,
        [item.channel_id]: snapshotKey(updated),
      }));
      setSavedIds((prev) => ({ ...prev, [item.channel_id]: true }));
      setStatusMsg(`Đã lưu @${item.channel_id}.`);
    } catch (err: any) {
      setErrorMsg(err?.message || `Không lưu được hashtag cho @${item.channel_id}.`);
    } finally {
      setSavingId(null);
    }
  };

  const handleSaveAll = async () => {
    const toSave = dirtyItems.length ? dirtyItems : items;
    if (!toSave.length) return;
    setSavingAll(true);
    setErrorMsg('');
    try {
      const res = await channelsApi.saveBulkHashtags(
        toSave.map((it) => ({
          channel_id: it.channel_id,
          enabled: it.enabled,
          hashtags: it.hashtags,
          strip_existing: it.strip_existing,
        })),
      );
      const reloaded = res.items || [];
      setItems(reloaded);
      const nextOrig: Record<string, string> = {};
      const nextSaved: Record<string, boolean> = {};
      for (const it of reloaded) {
        nextOrig[it.channel_id] = snapshotKey(it);
        nextSaved[it.channel_id] = true;
      }
      setOriginalMap(nextOrig);
      setSavedIds(nextSaved);
      setStatusMsg(`Đã lưu ${res.saved_count} kênh.`);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không lưu được hàng loạt hashtag.');
    } finally {
      setSavingAll(false);
    }
  };

  return (
    <div className="ht-wrap">
      <article className="ch-card ht-controls-card">
        <div className="ht-toolbar-row">
          <label className="ht-search">
            <Search size={15} aria-hidden="true" />
            <input
              type="search"
              aria-label="Tìm kênh hoặc hashtag"
              placeholder="Tìm kênh hoặc #hashtag..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </label>

          <div className="ht-bulk">
            <input
              type="text"
              aria-label="Hashtag áp dụng nhanh cho nhiều kênh"
              placeholder="Gắn nhanh nhiều kênh (VD: #adsupmedia #tintuc)"
              value={bulkInput}
              onChange={(e) => setBulkInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  applyBulkTagsToVisible();
                }
              }}
            />
            <button
              type="button"
              className="ch-btn ch-btn--outline"
              onClick={applyBulkTagsToVisible}
              disabled={!bulkInput.trim() || !visibleItems.length}
            >
              <Sparkles size={14} /> Thêm ({visibleItems.length})
            </button>
          </div>

          <div className="ht-header-actions">
            <button
              type="button"
              className="ch-btn ch-btn--outline"
              onClick={() => void loadData()}
              disabled={loading}
              title="Làm mới danh sách"
            >
              <RefreshCw size={15} />
            </button>
            <button
              type="button"
              className="ch-btn ch-btn--primary"
              onClick={() => void handleSaveAll()}
              disabled={savingAll || loading || !dirtyItems.length}
            >
              <Save size={15} />
              {savingAll
                ? 'Đang lưu...'
                : dirtyItems.length
                  ? `Lưu (${dirtyItems.length})`
                  : 'Đã lưu'}
            </button>
          </div>
        </div>

        {errorMsg && <div className="ht-alert ht-alert--error" role="alert">{errorMsg}</div>}
        {statusMsg && (
          <div className="ht-alert ht-alert--ok" role="status">
            <CheckCircle2 size={15} /> {statusMsg}
          </div>
        )}
      </article>

      {loading ? (
        <div className="ch-card ht-empty">Đang tải...</div>
      ) : !visibleItems.length ? (
        <div className="ch-card ht-empty">Không có kênh phù hợp.</div>
      ) : (
        <div className="ht-grid">
          {visibleItems.map((item) => {
            const isDirty = snapshotKey(item) !== originalMap[item.channel_id];
            const draft = draftInputs[item.channel_id] || '';
            return (
              <article
                key={item.channel_id}
                className={`ch-card ht-card ${isDirty ? 'is-dirty' : ''} ${!item.enabled ? 'is-disabled' : ''}`}
              >
                <div className="ht-card__top">
                  <div className="ht-channel-title">
                    <strong>@{item.channel_id}</strong>
                    {item.label && item.label !== item.channel_id && (
                      <span className="ht-channel-label">{item.label}</span>
                    )}
                    {isDirty && <span className="ht-dirty-dot">Chưa lưu</span>}
                    {!isDirty && savedIds[item.channel_id] && (
                      <span className="ht-saved-badge">
                        <CheckCircle2 size={13} /> Đã lưu
                      </span>
                    )}
                  </div>

                  <button
                    type="button"
                    role="switch"
                    aria-checked={item.enabled}
                    aria-label={`Bật hoặc tắt hashtag cho kênh ${item.channel_id}`}
                    className={`ht-switch ${item.enabled ? 'is-on' : ''}`}
                    onClick={() =>
                      updateItem(item.channel_id, (prev) => ({ ...prev, enabled: !prev.enabled }))
                    }
                  >
                    <span className="ht-switch__thumb" />
                    <span className="ht-switch__text">{item.enabled ? 'Bật' : 'Tắt'}</span>
                  </button>
                </div>

                <div className="ht-chips">
                  {item.hashtags.length ? (
                    item.hashtags.map((tag) => (
                      <span key={tag} className="ht-chip">
                        <span>{tag}</span>
                        <button
                          type="button"
                          aria-label={`Xóa ${tag}`}
                          onClick={() => removeTagFromChannel(item.channel_id, tag)}
                        >
                          <X size={12} />
                        </button>
                      </span>
                    ))
                  ) : (
                    <span className="ht-chips__empty">Chưa có hashtag</span>
                  )}
                </div>

                <div className="ht-add-row">
                  <input
                    type="text"
                    aria-label={`Thêm hashtag cho kênh ${item.channel_id}`}
                    placeholder="Nhập hashtag rồi Enter..."
                    value={draft}
                    onChange={(e) =>
                      setDraftInputs((prev) => ({ ...prev, [item.channel_id]: e.target.value }))
                    }
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ',') {
                        e.preventDefault();
                        addTagsToChannel(item.channel_id, draft);
                      }
                    }}
                  />
                  <button
                    type="button"
                    className="ch-btn ch-btn--outline"
                    onClick={() => addTagsToChannel(item.channel_id, draft)}
                    disabled={!draft.trim()}
                  >
                    <Plus size={14} /> Thêm
                  </button>
                  {item.hashtags.length > 0 && (
                    <button
                      type="button"
                      className="ch-btn ch-btn--outline ht-clear-btn"
                      title="Xóa hết hashtag"
                      aria-label={`Xóa tất cả hashtag của kênh ${item.channel_id}`}
                      onClick={() =>
                        updateItem(item.channel_id, (prev) => ({
                          ...prev,
                          hashtags: [],
                          hashtags_text: '',
                        }))
                      }
                    >
                      <Trash2 size={14} />
                    </button>
                  )}
                </div>

                <div className="ht-card__footer">
                  <label className="ht-checkbox">
                    <input
                      type="checkbox"
                      checked={item.strip_existing}
                      onChange={(e) =>
                        updateItem(item.channel_id, (prev) => ({
                          ...prev,
                          strip_existing: e.target.checked,
                        }))
                      }
                    />
                    <span>Xóa hashtag cũ do AI sinh</span>
                  </label>
                  <button
                    type="button"
                    className="ch-btn ch-btn--primary"
                    onClick={() => void handleSaveOne(item)}
                    disabled={savingId === item.channel_id || (!isDirty && !draft.trim())}
                  >
                    <Save size={14} /> {savingId === item.channel_id ? 'Đang lưu...' : 'Lưu'}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
