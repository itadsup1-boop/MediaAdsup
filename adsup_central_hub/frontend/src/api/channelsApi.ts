import { apiGet, apiPost, apiPut } from './http';
import type {
  ChannelHashtagItem,
  ChannelHashtagsResponse,
  ChannelHashtagUpdatePayload,
  ChannelOnboardingOptions,
  ChannelRegisterPayload,
  ChannelRegisterResponse,
  RegisteredChannelsResponse,
} from '../features/channels/types';

export const channelsApi = {
  getOptions: () => apiGet<ChannelOnboardingOptions>('/api/channels/onboarding/options'),
  getRegistered: () => apiGet<RegisteredChannelsResponse>('/api/channels/registered'),
  registerChannel: (payload: ChannelRegisterPayload) =>
    apiPost<ChannelRegisterResponse>('/api/channels/register', payload),
  getHashtags: () => apiGet<ChannelHashtagsResponse>('/api/channels/hashtags'),
  saveChannelHashtags: (channelId: string, payload: ChannelHashtagUpdatePayload) =>
    apiPut<{ status: string; item: ChannelHashtagItem }>(
      `/api/channels/hashtags/${encodeURIComponent(channelId)}`,
      payload,
    ),
  saveBulkHashtags: (items: Array<ChannelHashtagUpdatePayload & { channel_id: string }>) =>
    apiPost<{ status: string; saved_count: number; items: ChannelHashtagItem[] }>(
      '/api/channels/hashtags/bulk',
      { items },
    ),
};
