import { apiGet, apiRequestJson } from './http';

export interface TikTokSourceSampleResponse {
  status: string;
  exists: boolean;
  source_key?: string;
  source_url: string;
  username?: string;
  video_id?: string;
  video_url?: string;
  title?: string;
  width?: number;
  height?: number;
  duration?: number;
  intro_sec?: number;
  clean_sec?: number;
  intro_has_source_frame?: boolean;
  clean_is_fallback?: boolean;
  suggested_content_start?: number;
  frame_mode?: string;
  intro_frame_end_sec?: number | null;
  intervals?: Array<[number, number]>;
  detection_reason?: string;
  captured_at?: string;
  intro_image_url?: string;
  clean_image_url?: string;
}

export const tiktokSampleApi = {
  getCachedSample: (sourceUrl: string) =>
    apiGet<TikTokSourceSampleResponse>(
      `/api/tiktok/source-sample?source_url=${encodeURIComponent(sourceUrl)}`,
    ),
  captureSample: (sourceUrl: string, force = false) =>
    apiRequestJson<TikTokSourceSampleResponse & { detail?: string }>(
      '/api/tiktok/source-sample/capture',
      {
        method: 'POST',
        body: JSON.stringify({ source_url: sourceUrl, force }),
      },
    ),
};
