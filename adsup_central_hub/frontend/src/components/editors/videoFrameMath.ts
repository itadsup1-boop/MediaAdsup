import { CANVAS_H, CANVAS_W, SCALE } from './canvasUtils';

export interface VideoLayerRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface VideoLayerSettings {
  zoom_factor?: number;
  manual_x_offset?: number | string;
  manual_y_offset?: number | string;
  fill_mode?: string;
  source_start?: number;
  source_end?: number | string;
}

export function parseVideoOffset(value: number | string | undefined, fallback = 0): number {
  if (value === undefined || value === null || value === '') return fallback;
  if (typeof value === 'string' && value.trim().toLowerCase() === 'center') return 0;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export function clampZoom(value: number): number {
  return Math.round(Math.max(0.4, Math.min(2.5, value)) * 100) / 100;
}

export function clampOffsetX(value: number): number {
  return Math.round(Math.max(-900, Math.min(900, value)));
}

export function clampOffsetY(value: number): number {
  return Math.round(Math.max(-1400, Math.min(1400, value)));
}

/**
 * Exact 1:4 preview projection matching FFmpeg `render_segment_to_file`:
 *   scaled_w = 1080 * zoom_factor
 *   x = (1080 - scaled_w) / 2 + manual_x_offset
 *   y = (1920 - scaled_h) / 2 + manual_y_offset
 */
export function computeVideoCanvasRect(
  zoomFactor: number,
  offsetX: number,
  offsetY: number,
  aspectHeightOverWidth: number,
): VideoLayerRect {
  const safeZoom = clampZoom(zoomFactor || 1.0);
  const safeAspect = Number.isFinite(aspectHeightOverWidth) && aspectHeightOverWidth > 0.1
    ? aspectHeightOverWidth
    : 1920 / 1080;
  const w = CANVAS_W * safeZoom;
  const h = w * safeAspect;
  const x = (CANVAS_W - w) / 2 + offsetX * SCALE;
  const y = (CANVAS_H - h) / 2 + offsetY * SCALE;
  return { x, y, w, h };
}

/**
 * Scan the alpha channel of a channel PNG Frame to find its largest transparent cutout window.
 * Returns null if the image cannot be read or has no substantial transparent window.
 */
export function detectFrameTransparentCutout(frameImg: HTMLImageElement | null): VideoLayerRect | null {
  if (!frameImg || !frameImg.naturalWidth || !frameImg.naturalHeight) return null;
  try {
    const offscreen = document.createElement('canvas');
    offscreen.width = CANVAS_W;
    offscreen.height = CANVAS_H;
    const ctx = offscreen.getContext('2d');
    if (!ctx) return null;
    ctx.clearRect(0, 0, CANVAS_W, CANVAS_H);
    ctx.drawImage(frameImg, 0, 0, CANVAS_W, CANVAS_H);
    const { data } = ctx.getImageData(0, 0, CANVAS_W, CANVAS_H);

    const rowBounds: Array<{ left: number; right: number } | null> = new Array(CANVAS_H).fill(null);
    for (let y = 0; y < CANVAS_H; y++) {
      let transparentCount = 0;
      let left = CANVAS_W;
      let right = -1;
      const rowOffset = y * CANVAS_W * 4;
      for (let x = 0; x < CANVAS_W; x++) {
        const alpha = data[rowOffset + x * 4 + 3];
        if (alpha < 40) {
          transparentCount++;
          if (x < left) left = x;
          if (x > right) right = x;
        }
      }
      if (transparentCount >= CANVAS_W * 0.35 && right > left + 30) {
        rowBounds[y] = { left, right };
      }
    }

    let bestStart = -1;
    let bestEnd = -1;
    let runStart = -1;
    for (let y = 0; y <= CANVAS_H; y++) {
      const open = y < CANVAS_H && rowBounds[y] !== null;
      if (open && runStart === -1) {
        runStart = y;
      } else if (!open && runStart !== -1) {
        if (y - 1 - runStart > bestEnd - bestStart) {
          bestStart = runStart;
          bestEnd = y - 1;
        }
        runStart = -1;
      }
    }

    const runH = bestEnd - bestStart + 1;
    if (bestStart < 0 || runH < 48) return null;

    const lefts: number[] = [];
    const rights: number[] = [];
    for (let y = bestStart; y <= bestEnd; y++) {
      const b = rowBounds[y];
      if (b) {
        lefts.push(b.left);
        rights.push(b.right);
      }
    }
    lefts.sort((a, b) => a - b);
    rights.sort((a, b) => a - b);
    const x0 = lefts[Math.floor(lefts.length / 2)] ?? 0;
    const x1 = rights[Math.floor(rights.length / 2)] ?? CANVAS_W - 1;
    return {
      x: x0,
      y: bestStart,
      w: Math.max(40, x1 - x0 + 1),
      h: runH,
    };
  } catch {
    return null;
  }
}

export function computeAutoFitToCutout(
  cutout: VideoLayerRect,
  aspectHeightOverWidth: number,
): { zoom_factor: number; manual_x_offset: number; manual_y_offset: number } {
  const safeAspect = Number.isFinite(aspectHeightOverWidth) && aspectHeightOverWidth > 0.1
    ? aspectHeightOverWidth
    : 1920 / 1080;
  const zoomForWidth = cutout.w / CANVAS_W;
  const zoomForHeight = cutout.h / (CANVAS_W * safeAspect);
  const zoom_factor = clampZoom(Math.max(zoomForWidth, zoomForHeight) * 1.01);
  const centerX = cutout.x + cutout.w / 2;
  const centerY = cutout.y + cutout.h / 2;
  return {
    zoom_factor,
    manual_x_offset: clampOffsetX((centerX - CANVAS_W / 2) / SCALE),
    manual_y_offset: clampOffsetY((centerY - CANVAS_H / 2) / SCALE),
  };
}
