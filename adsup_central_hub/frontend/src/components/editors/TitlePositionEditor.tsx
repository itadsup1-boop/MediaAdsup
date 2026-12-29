import { useState, useRef, useEffect, useCallback, useMemo } from 'react';
import type { ReactNode } from 'react';
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Camera,
  Film,
  Maximize2,
  Minus,
  Move,
  Plus,
  RefreshCw,
  Scissors,
  ShieldAlert,
  Sparkles,
  Type,
} from 'lucide-react';
import type { TikTokSourceSampleResponse } from '../../api/tiktokSampleApi';
import { CANVAS_W, CANVAS_H, REAL_W, REAL_H, SCALE, editorBtnStyle, wrapCanvasLines } from './canvasUtils';
import {
  AlignmentPicker,
  ColorSwatchControl,
  FontSizeControl,
  QuickVerticalPositionBar,
  StrokeControl,
} from './EditorControlWidgets';
import {
  clampOffsetX,
  clampOffsetY,
  clampZoom,
  computeAutoFitToCutout,
  computeVideoCanvasRect,
  detectFrameTransparentCutout,
  parseVideoOffset,
  type VideoLayerRect,
  type VideoLayerSettings,
} from './videoFrameMath';

interface TitlePositionEditorProps {
  channelId: string;
  label?: string;
  frameFilename?: string;
  frameUrl?: string;
  sampleText?: string;
  yStart: number;
  yEnd?: number;
  xOffset: number;
  boxWidth: number;
  fontSize: number;
  color?: string;
  strokeWidth?: number;
  strokeColor?: string;
  textAlign?: 'left' | 'center' | 'right';
  fontFilename?: string;
  extraHeaderAction?: ReactNode;
  onChange: (updates: Record<string, number | string>) => void;
  /** Optional interactive video position/zoom calibration (used by TikTok Frame Intro & Content). */
  videoSettings?: VideoLayerSettings;
  onVideoSettingsChange?: (updates: Record<string, number | string>) => void;
  videoStageKind?: 'intro' | 'content';
  samplePreview?: TikTokSourceSampleResponse | null;
  sampleLoading?: boolean;
  sampleError?: string;
  activeSampleSlot?: 'intro' | 'clean';
  onSelectSampleSlot?: (slot: 'intro' | 'clean') => void;
  onCaptureSample?: (force: boolean) => void;
}

type DragAction =
  | null
  | { kind: 'text-move'; startX: number; startY: number; boxX: number; boxY: number }
  | { kind: 'text-resize'; startX: number; startY: number; boxW: number; boxH: number }
  | { kind: 'video-move'; startX: number; startY: number; offX: number; offY: number }
  | {
      kind: 'video-scale';
      centerX: number;
      centerY: number;
      startDist: number;
      startZoom: number;
    };

function getCornerHandlePoints(rect: VideoLayerRect): Array<{ x: number; y: number }> {
  const pad = 7;
  const x0 = Math.max(pad, Math.min(CANVAS_W - pad, rect.x));
  const y0 = Math.max(pad, Math.min(CANVAS_H - pad, rect.y));
  const x1 = Math.max(pad, Math.min(CANVAS_W - pad, rect.x + rect.w));
  const y1 = Math.max(pad, Math.min(CANVAS_H - pad, rect.y + rect.h));
  return [
    { x: x0, y: y0 },
    { x: x1, y: y0 },
    { x: x0, y: y1 },
    { x: x1, y: y1 },
  ];
}

export default function TitlePositionEditor({
  channelId,
  label = '🎬 Frame Title — Căn text Tiêu đề',
  frameFilename = '',
  frameUrl: customFrameUrl = '',
  sampleText = 'Tiêu đề mẫu nhiều dòng để căn chỉnh đẹp',
  yStart,
  yEnd,
  xOffset,
  boxWidth,
  fontSize,
  color = '#FFFFFF',
  strokeWidth = 0,
  strokeColor = '#000000',
  textAlign = 'center',
  fontFilename,
  extraHeaderAction,
  onChange,
  videoSettings,
  onVideoSettingsChange,
  videoStageKind = 'intro',
  samplePreview,
  sampleLoading = false,
  sampleError = '',
  activeSampleSlot = 'intro',
  onSelectSampleSlot,
  onCaptureSample,
}: TitlePositionEditorProps) {
  const hasVideoMode = Boolean(videoSettings && onVideoSettingsChange);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const dragRef = useRef<DragAction>(null);
  const announceTimerRef = useRef<number | null>(null);

  const [editLayer, setEditLayer] = useState<'video' | 'text'>(hasVideoMode ? 'video' : 'text');
  const [frameImg, setFrameImg] = useState<HTMLImageElement | null>(null);
  const [frameCutout, setFrameCutout] = useState<VideoLayerRect | null>(null);
  const [sampleImg, setSampleImg] = useState<HTMLImageElement | null>(null);
  const [isPointerActive, setIsPointerActive] = useState(false);
  const [showSafeZone, setShowSafeZone] = useState(true);
  const [previewText, setPreviewText] = useState(sampleText);
  const [liveStatusMsg, setLiveStatusMsg] = useState('');

  useEffect(() => {
    setPreviewText(sampleText);
  }, [sampleText]);

  useEffect(() => {
    if (!hasVideoMode && editLayer === 'video') {
      setEditLayer('text');
    }
  }, [hasVideoMode, editLayer]);

  useEffect(() => {
    return () => {
      if (announceTimerRef.current !== null) {
        window.clearTimeout(announceTimerRef.current);
      }
    };
  }, []);

  const announceMove = useCallback((msg: string) => {
    setLiveStatusMsg(msg);
    if (announceTimerRef.current !== null) {
      window.clearTimeout(announceTimerRef.current);
    }
    announceTimerRef.current = window.setTimeout(() => setLiveStatusMsg(''), 1200);
  }, []);

  // Safe text parameters
  const safeWidth = Math.max(0.25, Math.min(0.98, Number(boxWidth) || 0.75));
  const safeY1 = Math.max(0, Math.min(0.92, Number(yStart) || 0.7));
  const defaultHeightRatio = Math.max(0.14, Math.min(0.32, ((Number(fontSize) || 50) * 2.8) / REAL_H));
  const safeY2 =
    yEnd !== undefined && Number.isFinite(Number(yEnd)) && Number(yEnd) > safeY1 + 0.05
      ? Math.min(0.98, Number(yEnd))
      : Math.min(0.98, safeY1 + defaultHeightRatio);
  const safeXOffset = Number.isFinite(Number(xOffset)) ? Number(xOffset) : 0;
  const safeFontSize = Math.max(16, Math.min(140, Number(fontSize) || 50));
  const safeStroke = Math.max(0, Math.min(12, Number(strokeWidth ?? 0)));
  const safeColor = color || '#FFFFFF';
  const safeStrokeColor = strokeColor || '#000000';
  const safeAlign: 'left' | 'center' | 'right' =
    textAlign === 'left' || textAlign === 'right' ? textAlign : 'center';

  // Safe video parameters
  const safeZoom = clampZoom(Number(videoSettings?.zoom_factor) || 1.0);
  const safeVideoX = clampOffsetX(parseVideoOffset(videoSettings?.manual_x_offset, 0));
  const safeVideoY = clampOffsetY(parseVideoOffset(videoSettings?.manual_y_offset, 0));
  const safeFillMode = String(videoSettings?.fill_mode || 'auto').trim().toLowerCase() || 'auto';

  const getBoxFromProps = useCallback(() => {
    const w = safeWidth * CANVAS_W;
    const x = Math.max(0, Math.min(CANVAS_W - w, ((REAL_W - REAL_W * safeWidth) / 2 + safeXOffset) * SCALE));
    const y = safeY1 * CANVAS_H;
    const h = Math.max(24, Math.min(CANVAS_H - y, (safeY2 - safeY1) * CANVAS_H));
    return { x, y, w, h };
  }, [safeWidth, safeXOffset, safeY1, safeY2]);

  const [box, setBox] = useState(getBoxFromProps);
  const [draftVideo, setDraftVideo] = useState({ zoom: safeZoom, x: safeVideoX, y: safeVideoY });
  const draftVideoRef = useRef(draftVideo);
  draftVideoRef.current = draftVideo;
  const boxRef = useRef(box);
  boxRef.current = box;

  useEffect(() => {
    if (!isPointerActive) {
      setBox(getBoxFromProps());
    }
  }, [getBoxFromProps, isPointerActive]);

  useEffect(() => {
    if (!isPointerActive) {
      setDraftVideo({ zoom: safeZoom, x: safeVideoX, y: safeVideoY });
    }
  }, [safeZoom, safeVideoX, safeVideoY, isPointerActive]);

  // Load channel PNG frame
  useEffect(() => {
    if (!channelId || channelId === '-- Chọn kênh --') {
      setFrameImg(null);
      setFrameCutout(null);
      return;
    }
    const baseUrl =
      customFrameUrl ||
      (frameFilename
        ? `/api/tiktok/frame-image/${encodeURIComponent(frameFilename)}`
        : `/api/article/channel-image/${encodeURIComponent(channelId)}/frame_intro.png`);
    const sep = baseUrl.includes('?') ? '&' : '?';
    let cancelled = false;
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      if (cancelled) return;
      setFrameImg(img);
      setFrameCutout(detectFrameTransparentCutout(img));
    };
    img.onerror = () => {
      if (cancelled) return;
      setFrameImg(null);
      setFrameCutout(null);
    };
    img.src = `${baseUrl}${sep}t=${Date.now()}`;
    return () => {
      cancelled = true;
    };
  }, [channelId, frameFilename, customFrameUrl]);

  // Load active TikTok source sample image (intro with frame OR clean body without frame)
  const activeSampleImageUrl = useMemo(() => {
    if (!samplePreview?.exists) return '';
    if (activeSampleSlot === 'clean') {
      return samplePreview.clean_image_url || samplePreview.intro_image_url || '';
    }
    return samplePreview.intro_image_url || samplePreview.clean_image_url || '';
  }, [samplePreview, activeSampleSlot]);

  useEffect(() => {
    if (!activeSampleImageUrl) {
      setSampleImg(null);
      return;
    }
    let cancelled = false;
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      if (!cancelled) setSampleImg(img);
    };
    img.onerror = () => {
      if (!cancelled) setSampleImg(null);
    };
    img.src = activeSampleImageUrl;
    return () => {
      cancelled = true;
    };
  }, [activeSampleImageUrl]);

  const videoAspect = useMemo(() => {
    if (sampleImg && sampleImg.naturalWidth > 0 && sampleImg.naturalHeight > 0) {
      return sampleImg.naturalHeight / sampleImg.naturalWidth;
    }
    if (samplePreview?.width && samplePreview?.height) {
      return samplePreview.height / samplePreview.width;
    }
    return REAL_H / REAL_W;
  }, [sampleImg, samplePreview?.width, samplePreview?.height]);

  const currentVideoRect = useMemo(
    () => computeVideoCanvasRect(draftVideo.zoom, draftVideo.x, draftVideo.y, videoAspect),
    [draftVideo.zoom, draftVideo.x, draftVideo.y, videoAspect],
  );

  // Draw 9:16 WYSIWYG canvas (exact FFmpeg layer order: Background -> Source Video -> Channel Frame -> Text)
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    // 0) Base dark canvas
    ctx.fillStyle = hasVideoMode ? '#090d16' : '#1a1a2e';
    ctx.fillRect(0, 0, CANVAS_W, CANVAS_H);

    // 1) Source video layer (when TikTok video calibration is active)
    if (hasVideoMode) {
      const vRect = currentVideoRect;
      const srcW = sampleImg?.naturalWidth || samplePreview?.width || REAL_W;
      const srcH = sampleImg?.naturalHeight || samplePreview?.height || REAL_H;
      const useBlurBg =
        safeFillMode === 'blur' || (safeFillMode === 'auto' && srcH > 0 && srcW / srcH > 1.2);

      if (sampleImg) {
        if (useBlurBg) {
          const coverScale = Math.max(CANVAS_W / sampleImg.naturalWidth, CANVAS_H / sampleImg.naturalHeight);
          const bgW = sampleImg.naturalWidth * coverScale;
          const bgH = sampleImg.naturalHeight * coverScale;
          ctx.save();
          ctx.filter = 'blur(8px)';
          ctx.drawImage(sampleImg, (CANVAS_W - bgW) / 2, (CANVAS_H - bgH) / 2, bgW, bgH);
          ctx.restore();
          ctx.fillStyle = 'rgba(0, 0, 0, 0.22)';
          ctx.fillRect(0, 0, CANVAS_W, CANVAS_H);
        }
        ctx.drawImage(sampleImg, vRect.x, vRect.y, vRect.w, vRect.h);
      } else {
        // Placeholder video rectangle before capturing latest channel sample
        const grad = ctx.createLinearGradient(vRect.x, vRect.y, vRect.x + vRect.w, vRect.y + vRect.h);
        grad.addColorStop(0, '#1e293b');
        grad.addColorStop(1, '#0f172a');
        ctx.fillStyle = grad;
        ctx.fillRect(vRect.x, vRect.y, vRect.w, vRect.h);
        ctx.strokeStyle = 'rgba(148, 163, 184, 0.35)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(vRect.x, vRect.y);
        ctx.lineTo(vRect.x + vRect.w, vRect.y + vRect.h);
        ctx.moveTo(vRect.x + vRect.w, vRect.y);
        ctx.lineTo(vRect.x, vRect.y + vRect.h);
        ctx.stroke();
        ctx.fillStyle = 'rgba(226, 232, 240, 0.78)';
        ctx.font = 'bold 11px sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText('Vùng Video nguồn (chưa chụp mẫu)', CANVAS_W / 2, CANVAS_H / 2 - 8);
        ctx.font = '10px sans-serif';
        ctx.fillStyle = 'rgba(148, 163, 184, 0.9)';
        ctx.fillText('Bấm "Tải video mới nhất" ở trên', CANVAS_W / 2, CANVAS_H / 2 + 10);
      }
    } else {
      // Subtle grid lines for text-only mode
      ctx.strokeStyle = 'rgba(255,255,255,0.05)';
      ctx.lineWidth = 1;
      for (let i = 0; i < CANVAS_H; i += CANVAS_H / 10) {
        ctx.beginPath();
        ctx.moveTo(0, i);
        ctx.lineTo(CANVAS_W, i);
        ctx.stroke();
      }
      for (let i = 0; i < CANVAS_W; i += CANVAS_W / 6) {
        ctx.beginPath();
        ctx.moveTo(i, 0);
        ctx.lineTo(i, CANVAS_H);
        ctx.stroke();
      }
    }

    // 2) Channel Frame PNG overlay (drawn ON TOP of source video, identical to FFmpeg overlay=0:0)
    if (frameImg) {
      ctx.drawImage(frameImg, 0, 0, CANVAS_W, CANVAS_H);
    }

    // 3) Safe-Zone TikTok danger overlay
    if (showSafeZone) {
      ctx.fillStyle = 'rgba(239, 68, 68, 0.14)';
      ctx.fillRect(CANVAS_W * 0.86, CANVAS_H * 0.42, CANVAS_W * 0.14, CANVAS_H * 0.44);
      ctx.fillRect(0, CANVAS_H * 0.87, CANVAS_W, CANVAS_H * 0.13);
      ctx.strokeStyle = 'rgba(248, 113, 113, 0.55)';
      ctx.setLineDash([4, 3]);
      ctx.strokeRect(CANVAS_W * 0.86, CANVAS_H * 0.42, CANVAS_W * 0.14, CANVAS_H * 0.44);
      ctx.beginPath();
      ctx.moveTo(0, CANVAS_H * 0.87);
      ctx.lineTo(CANVAS_W, CANVAS_H * 0.87);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // 4) Video transform guide overlay (in Video calibration mode)
    if (hasVideoMode && editLayer === 'video') {
      const vRect = currentVideoRect;
      const centeredX = Math.abs(draftVideo.x) <= 8;
      const centeredY = Math.abs(draftVideo.y) <= 8;

      if (isPointerActive || centeredX) {
        ctx.strokeStyle = centeredX ? '#22c55e' : 'rgba(255,255,255,0.3)';
        ctx.lineWidth = 1;
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(CANVAS_W / 2, 0);
        ctx.lineTo(CANVAS_W / 2, CANVAS_H);
        ctx.stroke();
        ctx.setLineDash([]);
      }
      if (isPointerActive || centeredY) {
        ctx.strokeStyle = centeredY ? '#22c55e' : 'rgba(255,255,255,0.3)';
        ctx.lineWidth = 1;
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(0, CANVAS_H / 2);
        ctx.lineTo(CANVAS_W, CANVAS_H / 2);
        ctx.stroke();
        ctx.setLineDash([]);
      }

      // Video bounding frame (dashed emerald/amber guide showing real video extent behind Frame PNG)
      ctx.save();
      ctx.strokeStyle = isPointerActive ? '#34d399' : '#fbbf24';
      ctx.lineWidth = 2;
      ctx.setLineDash(isPointerActive ? [] : [6, 4]);
      ctx.strokeRect(vRect.x + 1, vRect.y + 1, Math.max(2, vRect.w - 2), Math.max(2, vRect.h - 2));
      ctx.setLineDash([]);

      // Four reachable corner scale handles (clamped inside canvas so they stay grabbable even at zoom > 1.0)
      const corners = getCornerHandlePoints(vRect);
      for (const pt of corners) {
        ctx.fillStyle = '#fbbf24';
        ctx.fillRect(pt.x - 5, pt.y - 5, 10, 10);
        ctx.strokeStyle = '#78350f';
        ctx.lineWidth = 1.5;
        ctx.strokeRect(pt.x - 5, pt.y - 5, 10, 10);
      }
      ctx.restore();
    }

    // 5) Title text overlay preview (interactive in Text mode, subtle reference in Video mode)
    const b = box;
    const textInteractive = !hasVideoMode || editLayer === 'text';

    if (textInteractive) {
      const boxCenterX = b.x + b.w / 2;
      const isCentered = Math.abs(boxCenterX - CANVAS_W / 2) <= 3;
      if (isPointerActive || isCentered) {
        ctx.strokeStyle = isCentered ? '#22c55e' : 'rgba(255,255,255,0.35)';
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(CANVAS_W / 2, 0);
        ctx.lineTo(CANVAS_W / 2, CANVAS_H);
        ctx.stroke();
        ctx.setLineDash([]);
      }

      ctx.fillStyle = isPointerActive ? 'rgba(59, 130, 246, 0.25)' : 'rgba(59, 130, 246, 0.14)';
      ctx.fillRect(b.x, b.y, b.w, b.h);
      ctx.strokeStyle = '#38bdf8';
      ctx.lineWidth = 2;
      ctx.setLineDash(isPointerActive ? [] : [5, 3]);
      ctx.strokeRect(b.x, b.y, b.w, b.h);
      ctx.setLineDash([]);
    }

    const previewFontSize = Math.max(7, safeFontSize * SCALE);
    ctx.save();
    if (!textInteractive) {
      ctx.globalAlpha = 0.85;
    }
    ctx.font = `bold ${previewFontSize}px sans-serif`;
    ctx.fillStyle = safeColor;
    ctx.textAlign = safeAlign;
    ctx.textBaseline = 'top';

    const padX = 6;
    const lines = wrapCanvasLines(ctx, previewText || 'Tiêu đề mẫu', Math.max(20, b.w - padX * 2));
    const lineHeight = previewFontSize * 1.25;
    const totalTextH = lines.length * lineHeight;
    const startY = b.y + Math.max(2, (b.h - totalTextH) / 2);
    const drawX =
      safeAlign === 'left' ? b.x + padX : safeAlign === 'right' ? b.x + b.w - padX : b.x + b.w / 2;

    for (let i = 0; i < lines.length; i++) {
      const ly = startY + i * lineHeight;
      if (safeStroke > 0) {
        ctx.strokeStyle = safeStrokeColor;
        ctx.lineWidth = Math.max(1, safeStroke * SCALE * 1.6);
        ctx.lineJoin = 'round';
        ctx.strokeText(lines[i], drawX, ly);
      }
      ctx.fillText(lines[i], drawX, ly);
    }
    ctx.restore();

    // Bottom-right yellow resize handle for text box (only in Text edit mode)
    if (textInteractive) {
      const handleSize = 12;
      ctx.fillStyle = '#facc15';
      ctx.fillRect(b.x + b.w - handleSize, b.y + b.h - handleSize, handleSize, handleSize);
      ctx.strokeStyle = '#854d0e';
      ctx.lineWidth = 1.5;
      ctx.strokeRect(b.x + b.w - handleSize, b.y + b.h - handleSize, handleSize, handleSize);
    }
  }, [
    box,
    frameImg,
    sampleImg,
    samplePreview?.width,
    samplePreview?.height,
    hasVideoMode,
    editLayer,
    currentVideoRect,
    draftVideo.x,
    draftVideo.y,
    safeFillMode,
    showSafeZone,
    isPointerActive,
    previewText,
    safeFontSize,
    safeColor,
    safeStroke,
    safeStrokeColor,
    safeAlign,
  ]);

  const getCanvasPos = (clientX: number, clientY: number) => {
    const canvas = canvasRef.current;
    if (!canvas) return { x: 0, y: 0 };
    const rect = canvas.getBoundingClientRect();
    return {
      x: (clientX - rect.left) * (CANVAS_W / rect.width),
      y: (clientY - rect.top) * (CANVAS_H / rect.height),
    };
  };

  const isInTextResizeHandle = (mx: number, my: number) =>
    mx >= box.x + box.w - 16 && mx <= box.x + box.w + 4 && my >= box.y + box.h - 16 && my <= box.y + box.h + 4;

  const isInTextBox = (mx: number, my: number) =>
    mx >= box.x && mx <= box.x + box.w && my >= box.y && my <= box.y + box.h;

  const isInVideoCornerHandle = (mx: number, my: number) => {
    const corners = getCornerHandlePoints(currentVideoRect);
    return corners.some((pt) => Math.abs(mx - pt.x) <= 10 && Math.abs(my - pt.y) <= 10);
  };

  const commitVideoPatch = useCallback(
    (patch: Record<string, number | string>, announcement?: string) => {
      if (!onVideoSettingsChange) return;
      onVideoSettingsChange(patch);
      if (announcement) announceMove(announcement);
    },
    [onVideoSettingsChange, announceMove],
  );

  const handlePointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (e.button !== 0) return;
    const pos = getCanvasPos(e.clientX, e.clientY);

    if (hasVideoMode && editLayer === 'video') {
      e.currentTarget.setPointerCapture(e.pointerId);
      setIsPointerActive(true);
      if (isInVideoCornerHandle(pos.x, pos.y)) {
        const cx = currentVideoRect.x + currentVideoRect.w / 2;
        const cy = currentVideoRect.y + currentVideoRect.h / 2;
        const dist = Math.hypot(pos.x - cx, pos.y - cy);
        dragRef.current = {
          kind: 'video-scale',
          centerX: cx,
          centerY: cy,
          startDist: Math.max(12, dist),
          startZoom: draftVideoRef.current.zoom,
        };
      } else {
        dragRef.current = {
          kind: 'video-move',
          startX: pos.x,
          startY: pos.y,
          offX: draftVideoRef.current.x,
          offY: draftVideoRef.current.y,
        };
      }
      return;
    }

    if (isInTextResizeHandle(pos.x, pos.y)) {
      e.currentTarget.setPointerCapture(e.pointerId);
      setIsPointerActive(true);
      dragRef.current = {
        kind: 'text-resize',
        startX: pos.x,
        startY: pos.y,
        boxW: box.w,
        boxH: box.h,
      };
    } else if (isInTextBox(pos.x, pos.y)) {
      e.currentTarget.setPointerCapture(e.pointerId);
      setIsPointerActive(true);
      dragRef.current = {
        kind: 'text-move',
        startX: pos.x,
        startY: pos.y,
        boxX: box.x,
        boxY: box.y,
      };
    }
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const pos = getCanvasPos(e.clientX, e.clientY);
    const canvas = canvasRef.current;
    const active = dragRef.current;

    if (!active) {
      if (canvas) {
        if (hasVideoMode && editLayer === 'video') {
          canvas.style.cursor = isInVideoCornerHandle(pos.x, pos.y) ? 'nwse-resize' : 'grab';
        } else if (isInTextResizeHandle(pos.x, pos.y)) {
          canvas.style.cursor = 'nwse-resize';
        } else if (isInTextBox(pos.x, pos.y)) {
          canvas.style.cursor = 'move';
        } else {
          canvas.style.cursor = 'default';
        }
      }
      return;
    }

    if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;

    if (active.kind === 'video-move') {
      if (canvas) canvas.style.cursor = 'grabbing';
      let nextX = clampOffsetX(active.offX + (pos.x - active.startX) / SCALE);
      let nextY = clampOffsetY(active.offY + (pos.y - active.startY) / SCALE);
      if (Math.abs(nextX) <= 12) nextX = 0;
      if (Math.abs(nextY) <= 12) nextY = 0;
      setDraftVideo((prev) => ({ ...prev, x: nextX, y: nextY }));
    } else if (active.kind === 'video-scale') {
      if (canvas) canvas.style.cursor = 'nwse-resize';
      const dist = Math.hypot(pos.x - active.centerX, pos.y - active.centerY);
      const nextZoom = clampZoom(active.startZoom * (dist / active.startDist));
      setDraftVideo((prev) => ({ ...prev, zoom: nextZoom }));
    } else if (active.kind === 'text-move') {
      let newX = Math.max(0, Math.min(active.boxX + (pos.x - active.startX), CANVAS_W - boxRef.current.w));
      const centeredX = (CANVAS_W - boxRef.current.w) / 2;
      if (Math.abs(newX - centeredX) <= 4) newX = centeredX;
      const newY = Math.max(0, Math.min(active.boxY + (pos.y - active.startY), CANVAS_H - boxRef.current.h));
      setBox((prev) => ({ ...prev, x: newX, y: newY }));
    } else if (active.kind === 'text-resize') {
      const newW = Math.max(CANVAS_W * 0.25, Math.min(active.boxW + (pos.x - active.startX), CANVAS_W - boxRef.current.x));
      const newH = Math.max(24, Math.min(active.boxH + (pos.y - active.startY), CANVAS_H - boxRef.current.y));
      setBox((prev) => ({ ...prev, w: newW, h: newH }));
    }
  };

  const finishPointerDrag = useCallback(() => {
    const active = dragRef.current;
    dragRef.current = null;
    if (!active) {
      setIsPointerActive(false);
      return;
    }

    if (active.kind === 'video-move' || active.kind === 'video-scale') {
      const latest = draftVideoRef.current;
      commitVideoPatch(
        {
          zoom_factor: latest.zoom,
          manual_x_offset: latest.x,
          manual_y_offset: latest.y,
        },
        active.kind === 'video-scale' ? 'Đã đổi kích thước video' : 'Đã di chuyển vị trí video',
      );
    } else {
      const b = boxRef.current;
      const box_width_percentage = parseFloat((b.w / CANVAS_W).toFixed(4));
      const box_y_start = parseFloat((b.y / CANVAS_H).toFixed(4));
      const box_y_end = parseFloat(((b.y + b.h) / CANVAS_H).toFixed(4));
      const center_x = b.x + b.w / 2;
      const box_x_offset = Math.round((center_x - CANVAS_W / 2) / SCALE);
      onChange({
        box_width_percentage,
        box_y_start,
        box_y_end,
        box_x_offset,
        position_mode: 'manual',
      });
    }
    setIsPointerActive(false);
  }, [commitVideoPatch, onChange]);

  const handleCanvasWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    if (!hasVideoMode || editLayer !== 'video') return;
    e.preventDefault();
    const step = e.deltaY < 0 ? 0.05 : -0.05;
    const nextZoom = clampZoom(draftVideo.zoom + step);
    setDraftVideo((prev) => ({ ...prev, zoom: nextZoom }));
    commitVideoPatch({ zoom_factor: nextZoom });
  };

  const handleCanvasKeyDown = (e: React.KeyboardEvent<HTMLCanvasElement>) => {
    if (!hasVideoMode || editLayer !== 'video') return;
    const step = e.shiftKey ? 24 : 8;
    if (e.key === 'ArrowUp') {
      e.preventDefault();
      const nextY = clampOffsetY(safeVideoY - step);
      commitVideoPatch({ manual_y_offset: nextY }, 'Đã dịch video lên trên');
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      const nextY = clampOffsetY(safeVideoY + step);
      commitVideoPatch({ manual_y_offset: nextY }, 'Đã dịch video xuống dưới');
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      const nextX = clampOffsetX(safeVideoX - step);
      commitVideoPatch({ manual_x_offset: nextX }, 'Đã dịch video sang trái');
    } else if (e.key === 'ArrowRight') {
      e.preventDefault();
      const nextX = clampOffsetX(safeVideoX + step);
      commitVideoPatch({ manual_x_offset: nextX }, 'Đã dịch video sang phải');
    } else if (e.key === '+' || e.key === '=') {
      e.preventDefault();
      commitVideoPatch({ zoom_factor: clampZoom(safeZoom + 0.05) }, 'Đã phóng to video');
    } else if (e.key === '-') {
      e.preventDefault();
      commitVideoPatch({ zoom_factor: clampZoom(safeZoom - 0.05) }, 'Đã thu nhỏ video');
    }
  };

  const setQuickY = (y1: number) => {
    const heightRatio = Math.max(0.1, safeY2 - safeY1);
    const nextY1 = Number(Math.max(0, Math.min(0.92, y1)).toFixed(4));
    const nextY2 = Number(Math.min(0.98, nextY1 + heightRatio).toFixed(4));
    onChange({ box_y_start: nextY1, box_y_end: nextY2, position_mode: 'manual' });
  };

  const handleAutoFitCutout = () => {
    const targetRect = frameCutout || { x: 0, y: 0, w: CANVAS_W, h: CANVAS_H };
    const fitted = computeAutoFitToCutout(targetRect, videoAspect);
    commitVideoPatch(fitted, 'Đã tự động căn video vừa ô khung');
  };

  const handleFitFullHeight = () => {
    const neededZoom = clampZoom((CANVAS_H / (CANVAS_W * videoAspect)) * 1.0);
    commitVideoPatch(
      { zoom_factor: neededZoom, manual_x_offset: 0, manual_y_offset: 0 },
      'Đã căn video lấp đầy chiều dọc',
    );
  };

  const handleFitWidth = () => {
    commitVideoPatch(
      { zoom_factor: 1.0, manual_x_offset: 0, manual_y_offset: 0 },
      'Đã đưa video về vừa ngang giữa khung',
    );
  };

  const nudgeVideo = (dx: number, dy: number, labelText: string) => {
    commitVideoPatch(
      {
        manual_x_offset: clampOffsetX(safeVideoX + dx),
        manual_y_offset: clampOffsetY(safeVideoY + dy),
      },
      labelText,
    );
  };

  return (
    <div className="visual-editor-card">
      <div className="visual-editor-header">
        <h4>{label}</h4>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          {extraHeaderAction}
          <button
            type="button"
            onClick={() => setShowSafeZone((v) => !v)}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '4px',
              padding: '3px 8px',
              borderRadius: '6px',
              fontSize: '11px',
              fontWeight: 600,
              border: '1px solid #cbd5e1',
              background: showSafeZone ? '#fef2f2' : '#ffffff',
              color: showSafeZone ? '#b91c1c' : '#475569',
              cursor: 'pointer',
            }}
          >
            <ShieldAlert size={12} /> Safe-Zone
          </button>
          <span className={`status-badge ${frameImg ? 'active' : 'inactive'}`}>
            {frameImg ? '✅ Có Frame' : '❌ Chưa có'}
          </span>
        </div>
      </div>

      {/* Live TikTok Source Latest-Video Snapshot Strip (Intro with frame + Body without frame) */}
      {hasVideoMode && (
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: '8px',
            padding: '10px 12px',
            marginBottom: '12px',
            borderRadius: '10px',
            background: '#f8fafc',
            border: '1px solid #e2e8f0',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: '#334155' }}>
              <Camera size={14} color="#4f46e5" />
              <strong>Ảnh chụp thật từ video mới nhất của nguồn</strong>
              {samplePreview?.exists && samplePreview.width && samplePreview.height ? (
                <span style={{ fontSize: '11px', color: '#64748b' }}>
                  ({samplePreview.width}×{samplePreview.height}
                  {samplePreview.duration ? ` · ${samplePreview.duration}s` : ''})
                </span>
              ) : null}
            </div>
            {onCaptureSample && (
              <button
                type="button"
                disabled={sampleLoading}
                onClick={() => onCaptureSample(Boolean(samplePreview?.exists))}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '5px',
                  padding: '5px 10px',
                  borderRadius: '7px',
                  fontSize: '12px',
                  fontWeight: 700,
                  border: samplePreview?.exists ? '1px solid #cbd5e1' : '1px solid #4f46e5',
                  background: samplePreview?.exists ? '#ffffff' : '#4f46e5',
                  color: samplePreview?.exists ? '#334155' : '#ffffff',
                  cursor: sampleLoading ? 'wait' : 'pointer',
                  opacity: sampleLoading ? 0.7 : 1,
                }}
              >
                <RefreshCw size={12} className={sampleLoading ? 'spin' : ''} />
                {sampleLoading
                  ? 'Đang tải video & chụp 2 mốc...'
                  : samplePreview?.exists
                    ? 'Tải lại video mới nhất'
                    : 'Tải video mới nhất & chụp 2 mốc'}
              </button>
            )}
          </div>

          {sampleError && (
            <div
              role="alert"
              style={{
                fontSize: '12px',
                color: '#b91c1c',
                background: '#fef2f2',
                border: '1px solid #fecaca',
                borderRadius: '7px',
                padding: '6px 9px',
              }}
            >
              {sampleError}
            </div>
          )}

          {samplePreview?.exists ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
              {/* Card 1: Đoạn đầu (có frame) */}
              <button
                type="button"
                onClick={() => onSelectSampleSlot?.('intro')}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  padding: '5px 8px',
                  borderRadius: '8px',
                  border: activeSampleSlot === 'intro' ? '2px solid #4f46e5' : '1px solid #cbd5e1',
                  background: activeSampleSlot === 'intro' ? '#eef2ff' : '#ffffff',
                  cursor: 'pointer',
                  textAlign: 'left',
                  flex: '1 1 190px',
                }}
              >
                {samplePreview.intro_image_url ? (
                  <img
                    src={samplePreview.intro_image_url}
                    alt="Ảnh đoạn đầu có frame"
                    style={{
                      width: '32px',
                      height: '56px',
                      objectFit: 'cover',
                      borderRadius: '4px',
                      background: '#0f172a',
                      flexShrink: 0,
                    }}
                  />
                ) : null}
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: '12px', fontWeight: 700, color: '#1e293b' }}>
                    1. Đoạn đầu ({samplePreview.intro_sec ?? 0}s)
                  </div>
                  <div style={{ fontSize: '11px', color: samplePreview.intro_has_source_frame ? '#4338ca' : '#64748b' }}>
                    {samplePreview.intro_has_source_frame
                      ? 'Có frame nguồn (để căn che frame)'
                      : 'Mở đầu video (không phát hiện frame)'}
                  </div>
                </div>
              </button>

              {/* Card 2: Đoạn sau (không frame) */}
              <button
                type="button"
                onClick={() => onSelectSampleSlot?.('clean')}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  padding: '5px 8px',
                  borderRadius: '8px',
                  border: activeSampleSlot === 'clean' ? '2px solid #059669' : '1px solid #cbd5e1',
                  background: activeSampleSlot === 'clean' ? '#ecfdf5' : '#ffffff',
                  cursor: 'pointer',
                  textAlign: 'left',
                  flex: '1 1 190px',
                }}
              >
                {samplePreview.clean_image_url ? (
                  <img
                    src={samplePreview.clean_image_url}
                    alt="Ảnh đoạn sau không frame"
                    style={{
                      width: '32px',
                      height: '56px',
                      objectFit: 'cover',
                      borderRadius: '4px',
                      background: '#0f172a',
                      flexShrink: 0,
                    }}
                  />
                ) : null}
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: '12px', fontWeight: 700, color: '#1e293b' }}>
                    2. Đoạn sau ({samplePreview.clean_sec ?? 0}s)
                  </div>
                  <div style={{ fontSize: '11px', color: samplePreview.clean_is_fallback ? '#b45309' : '#047857' }}>
                    {samplePreview.clean_is_fallback
                      ? 'Video nguồn có frame suốt (giữa thân)'
                      : 'Thân video sạch (không frame nguồn)'}
                  </div>
                </div>
              </button>
            </div>
          ) : (
            <div style={{ fontSize: '11.5px', color: '#64748b' }}>
              Bấm nút trên để hệ thống tự lên kênh nguồn tải video mới nhất, chụp sẵn <strong>đoạn đầu có frame</strong> và <strong>đoạn sau không frame</strong> rồi lồng sau khung của bạn để kéo chỉnh trực quan.
            </div>
          )}
        </div>
      )}

      {/* Visibly hidden polite live region for keyboard/nudge accessibility */}
      <div
        aria-live="polite"
        style={{
          position: 'absolute',
          width: '1px',
          height: '1px',
          overflow: 'hidden',
          clipPath: 'inset(50%)',
          whiteSpace: 'nowrap',
        }}
      >
        {liveStatusMsg}
      </div>

      <div className="visual-editor-body">
        {/* Strict 9:16 270x480 Canvas — exact 1:4 scale of 1080x1920 */}
        <div className="canvas-wrapper" style={{ position: 'relative' }}>
          <canvas
            ref={canvasRef}
            width={CANVAS_W}
            height={CANVAS_H}
            tabIndex={hasVideoMode && editLayer === 'video' ? 0 : undefined}
            aria-label={
              hasVideoMode && editLayer === 'video'
                ? 'Khung căn vị trí video. Kéo chuột hoặc dùng phím mũi tên để di chuyển video, phím cộng trừ hoặc cuộn chuột để phóng to thu nhỏ.'
                : 'Khung căn vị trí chữ tiêu đề trên Frame'
            }
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={finishPointerDrag}
            onPointerCancel={finishPointerDrag}
            onLostPointerCapture={finishPointerDrag}
            onWheel={handleCanvasWheel}
            onKeyDown={handleCanvasKeyDown}
            style={{
              touchAction: 'none',
              WebkitUserSelect: 'none',
              userSelect: 'none',
              display: 'block',
            }}
          />
          {!channelId || channelId === '-- Chọn kênh --' ? (
            <div className="canvas-overlay">
              <p>👆 Vui lòng chọn kênh</p>
            </div>
          ) : null}
        </div>

        {/* Right-hand Controls */}
        <div className="editor-controls">
          {hasVideoMode && (
            <div style={{ display: 'flex', gap: '6px', marginBottom: '10px' }}>
              <button
                type="button"
                onClick={() => setEditLayer('video')}
                style={{
                  ...editorBtnStyle(editLayer === 'video'),
                  flex: 1,
                  justifyContent: 'center',
                  padding: '7px 10px',
                  fontSize: '12px',
                }}
              >
                <Film size={13} /> Căn vị trí Video
              </button>
              <button
                type="button"
                onClick={() => setEditLayer('text')}
                style={{
                  ...editorBtnStyle(editLayer === 'text'),
                  flex: 1,
                  justifyContent: 'center',
                  padding: '7px 10px',
                  fontSize: '12px',
                }}
              >
                <Type size={13} /> Căn chữ trên Frame
              </button>
            </div>
          )}

          {hasVideoMode && editLayer === 'video' ? (
            <>
              <div
                style={{
                  fontSize: '11.5px',
                  color: '#475569',
                  background: '#eef2ff',
                  border: '1px solid #c7d2fe',
                  borderRadius: '8px',
                  padding: '7px 10px',
                  lineHeight: 1.45,
                }}
              >
                <Move size={12} style={{ display: 'inline', verticalAlign: '-2px', marginRight: '4px' }} />
                <strong>Kéo trực tiếp ảnh video</strong> bên trái để dịch vị trí ·{' '}
                <strong>Kéo góc vàng hoặc lăn chuột</strong> để phóng to/thu nhỏ khớp khung.
              </div>

              {/* 1-click smart calibration presets (no manual number entry needed) */}
              <div className="control-group">
                <label>Căn nhanh 1 chạm</label>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                  <button
                    type="button"
                    onClick={handleAutoFitCutout}
                    style={{
                      ...editorBtnStyle(false),
                      background: '#4f46e5',
                      borderColor: '#4f46e5',
                      color: '#ffffff',
                      fontWeight: 700,
                    }}
                    title="Tự đo ô trong suốt của Frame PNG và đặt video vừa khít vào giữa"
                  >
                    <Sparkles size={12} /> Tự vừa ô khung
                  </button>
                  <button type="button" onClick={handleFitWidth} style={editorBtnStyle(safeZoom === 1 && safeVideoX === 0 && safeVideoY === 0)}>
                    Vừa ngang (100%)
                  </button>
                  <button type="button" onClick={handleFitFullHeight} style={editorBtnStyle(false)}>
                    <Maximize2 size={11} /> Lấp đầy dọc
                  </button>
                  <button
                    type="button"
                    onClick={() => commitVideoPatch({ manual_x_offset: 0 }, 'Đã căn video giữa ngang')}
                    style={editorBtnStyle(safeVideoX === 0)}
                  >
                    Giữa ngang
                  </button>
                  <button
                    type="button"
                    onClick={() => commitVideoPatch({ manual_y_offset: 0 }, 'Đã căn video giữa dọc')}
                    style={editorBtnStyle(safeVideoY === 0)}
                  >
                    Giữa dọc
                  </button>
                </div>
              </div>

              {/* Smooth Zoom slider with - / + buttons */}
              <div className="control-group">
                <label>Phóng to / Thu nhỏ video ({Math.round(safeZoom * 100)}%)</label>
                <div className="slider-row" style={{ gap: '6px' }}>
                  <button
                    type="button"
                    aria-label="Thu nhỏ video"
                    onClick={() => commitVideoPatch({ zoom_factor: clampZoom(safeZoom - 0.05) }, 'Đã thu nhỏ video')}
                    style={editorBtnStyle(false)}
                  >
                    <Minus size={12} />
                  </button>
                  <input
                    type="range"
                    min="40"
                    max="250"
                    step="1"
                    value={Math.round(safeZoom * 100)}
                    onChange={(e) => {
                      const z = clampZoom(Number(e.target.value) / 100);
                      setDraftVideo((prev) => ({ ...prev, zoom: z }));
                      commitVideoPatch({ zoom_factor: z });
                    }}
                  />
                  <button
                    type="button"
                    aria-label="Phóng to video"
                    onClick={() => commitVideoPatch({ zoom_factor: clampZoom(safeZoom + 0.05) }, 'Đã phóng to video')}
                    style={editorBtnStyle(false)}
                  >
                    <Plus size={12} />
                  </button>
                  <span className="slider-value">{safeZoom.toFixed(2)}x</span>
                </div>
              </div>

              {/* Single-click directional nudge buttons (no dragging or number-typing needed) */}
              <div className="control-group">
                <label>Tinh chỉnh nhẹ từng bước (bấm hoặc dùng phím mũi tên)</label>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                  <button type="button" onClick={() => nudgeVideo(-16, 0, 'Dịch trái')} style={editorBtnStyle(false)}>
                    <ArrowLeft size={12} /> Trái
                  </button>
                  <button type="button" onClick={() => nudgeVideo(0, -16, 'Dịch lên')} style={editorBtnStyle(false)}>
                    <ArrowUp size={12} /> Lên
                  </button>
                  <button type="button" onClick={() => nudgeVideo(0, 16, 'Dịch xuống')} style={editorBtnStyle(false)}>
                    <ArrowDown size={12} /> Xuống
                  </button>
                  <button type="button" onClick={() => nudgeVideo(16, 0, 'Dịch phải')} style={editorBtnStyle(false)}>
                    <ArrowRight size={12} /> Phải
                  </button>
                  <span style={{ fontSize: '11px', color: '#64748b', marginLeft: 'auto' }}>
                    X: <strong>{draftVideo.x}px</strong> · Y: <strong>{draftVideo.y}px</strong>
                  </span>
                </div>
              </div>

              {/* Background fill mode */}
              <div className="control-group">
                <label>Nền phía sau khi video nhỏ hơn khung</label>
                <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                  {[
                    { id: 'auto', text: 'Tự động (ngang thì mờ)' },
                    { id: 'blur', text: 'Luôn nền mờ' },
                    { id: 'black', text: 'Nền đen' },
                  ].map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => commitVideoPatch({ fill_mode: opt.id })}
                      style={editorBtnStyle(safeFillMode === opt.id)}
                    >
                      {opt.text}
                    </button>
                  ))}
                </div>
              </div>

              {/* Smart cut-after-source-frame suggestion on Content tab */}
              {videoStageKind === 'content' &&
                samplePreview?.exists &&
                samplePreview.intro_has_source_frame &&
                typeof samplePreview.suggested_content_start === 'number' &&
                samplePreview.suggested_content_start > 0 && (
                  <div className="control-group">
                    <button
                      type="button"
                      onClick={() =>
                        commitVideoPatch(
                          { source_start: samplePreview.suggested_content_start ?? 5.0 },
                          'Đã đặt giây bắt đầu sau frame nguồn',
                        )
                      }
                      style={{
                        ...editorBtnStyle(
                          Math.abs(Number(videoSettings?.source_start ?? 0) - samplePreview.suggested_content_start) < 0.2,
                        ),
                        width: '100%',
                        justifyContent: 'center',
                        padding: '6px 10px',
                      }}
                    >
                      <Scissors size={12} /> Tự bỏ đoạn frame đầu nguồn — bắt đầu từ {samplePreview.suggested_content_start}s
                    </button>
                  </div>
                )}

              {/* Advanced numeric inputs collapsed by default */}
              <details style={{ marginTop: '4px', fontSize: '12px', color: '#475569' }}>
                <summary style={{ cursor: 'pointer', fontWeight: 600, color: '#64748b', userSelect: 'none' }}>
                  Thông số nâng cao (giây cắt & tọa độ px)
                </summary>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px', marginTop: '8px' }}>
                  <label style={{ display: 'flex', flexDirection: 'column', gap: '3px', fontSize: '11px' }}>
                    <span>Bắt đầu cắt (giây)</span>
                    <input
                      type="number"
                      step="0.5"
                      min="0"
                      className="form-input compact"
                      value={videoSettings?.source_start ?? (videoStageKind === 'intro' ? 2 : 10)}
                      onChange={(e) => commitVideoPatch({ source_start: Math.max(0, Number(e.target.value) || 0) })}
                    />
                  </label>
                  <label style={{ display: 'flex', flexDirection: 'column', gap: '3px', fontSize: '11px' }}>
                    <span>Kết thúc cắt (giây / auto)</span>
                    <input
                      type="text"
                      className="form-input compact"
                      value={String(videoSettings?.source_end ?? (videoStageKind === 'intro' ? '5' : 'auto'))}
                      onChange={(e) => {
                        const raw = e.target.value.trim();
                        if (!raw || raw.toLowerCase() === 'auto') {
                          commitVideoPatch({ source_end: 'auto' });
                        } else {
                          const num = Number(raw);
                          commitVideoPatch({ source_end: Number.isFinite(num) ? num : raw });
                        }
                      }}
                    />
                  </label>
                  <label style={{ display: 'flex', flexDirection: 'column', gap: '3px', fontSize: '11px' }}>
                    <span>Lệch ngang X (px)</span>
                    <input
                      type="number"
                      step="2"
                      className="form-input compact"
                      value={safeVideoX}
                      onChange={(e) => commitVideoPatch({ manual_x_offset: clampOffsetX(Number(e.target.value) || 0) })}
                    />
                  </label>
                  <label style={{ display: 'flex', flexDirection: 'column', gap: '3px', fontSize: '11px' }}>
                    <span>Lệch dọc Y (px)</span>
                    <input
                      type="number"
                      step="2"
                      className="form-input compact"
                      value={safeVideoY}
                      onChange={(e) => commitVideoPatch({ manual_y_offset: clampOffsetY(Number(e.target.value) || 0) })}
                    />
                  </label>
                </div>
              </details>
            </>
          ) : (
            <>
              <div className="control-group">
                <label>Chữ thử nghiệm (xem xuống dòng)</label>
                <input
                  type="text"
                  className="form-input compact"
                  value={previewText}
                  onChange={(e) => setPreviewText(e.target.value)}
                />
              </div>

              <QuickVerticalPositionBar
                xOffset={safeXOffset}
                y1={safeY1}
                onCenterX={() => onChange({ box_x_offset: 0, position_mode: 'manual' })}
                onSetY={setQuickY}
              />

              <div className="control-group">
                <label>Vị trí dọc Y ({Math.round(safeY1 * 100)}%)</label>
                <div className="slider-row">
                  <input
                    type="range"
                    min="0"
                    max="92"
                    value={Math.round(safeY1 * 100)}
                    onChange={(e) => setQuickY(Number(e.target.value) / 100)}
                  />
                  <span className="slider-value">{Math.round(safeY1 * REAL_H)}px</span>
                </div>
              </div>

              <div className="control-group">
                <label>Lệch ngang X &amp; Rộng khung</label>
                <div className="slider-row">
                  <input
                    type="range"
                    min="-350"
                    max="350"
                    step="2"
                    value={Math.round(safeXOffset)}
                    onChange={(e) => onChange({ box_x_offset: parseInt(e.target.value, 10), position_mode: 'manual' })}
                  />
                  <span className="slider-value">{Math.round(safeXOffset)}px</span>
                </div>
                <div className="slider-row" style={{ marginTop: '4px' }}>
                  <input
                    type="range"
                    min="25"
                    max="98"
                    value={Math.round(safeWidth * 100)}
                    onChange={(e) =>
                      onChange({
                        box_width_percentage: Number((parseInt(e.target.value, 10) / 100).toFixed(2)),
                        position_mode: 'manual',
                      })
                    }
                  />
                  <span className="slider-value">{Math.round(safeWidth * 100)}%</span>
                </div>
              </div>

              <AlignmentPicker
                label="Căn lề chữ trong khung"
                value={safeAlign}
                onChange={(align) => onChange({ text_align: align, position_mode: 'manual' })}
              />
              <FontSizeControl
                label="Kích thước chữ (16–140px)"
                value={safeFontSize}
                fallback={50}
                onChange={(size) => onChange({ font_size: size, position_mode: 'manual' })}
              />
              <ColorSwatchControl
                label={`Màu chữ (${safeColor.toUpperCase()})`}
                value={safeColor}
                fallback="#FFFFFF"
                onChange={(hex) => onChange({ text_color: hex })}
              />
              <StrokeControl
                label={`Viền chữ (${safeStroke}px) & Màu viền`}
                strokeWidth={safeStroke}
                strokeColor={safeStrokeColor}
                onStrokeWidthChange={(w) => onChange({ stroke_width: w })}
                onStrokeColorChange={(hex) => onChange({ stroke_color: hex })}
              />

              {fontFilename !== undefined && (
                <div className="control-group">
                  <label>Font</label>
                  <input
                    type="text"
                    className="form-input compact"
                    value={fontFilename || 'RobotoCondensed-Bold.ttf'}
                    onChange={(e) => onChange({ font_filename: e.target.value })}
                  />
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
