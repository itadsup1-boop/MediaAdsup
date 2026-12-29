"""
Auto-detect logo/watermark regions in video frames.
Combines temporal stability with spatial edge contrast so sharp corner
watermarks are detected while flat dark canvases, letterbox bars, smooth
backgrounds, and already-blurred delogo patches are ignored.
"""
import os
import subprocess
import json

from shared.core.ffmpeg_utils import ffmpeg_command, ffprobe_command


def _get_duration(path):
    cmd = ffprobe_command("-v", "quiet", "-print_format", "json", "-show_format", path)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    return float(json.loads(r.stdout)["format"]["duration"])


def _extract_gray_frame(path, timestamp, W=270, H=480):
    """Returns W*H raw grayscale bytes via FFmpeg pipe."""
    cmd = [
        *ffmpeg_command("-y", "-ss", str(timestamp), "-i", path),
        "-vf", f"scale={W}:{H}:force_original_aspect_ratio=disable",
        "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"
    ]
    r = subprocess.run(cmd, capture_output=True, timeout=15)
    data = r.stdout
    return data[:W * H] if r.returncode == 0 and len(data) >= W * H else None


def detect_logo_regions(
    video_path: str,
    scale_w=270,
    scale_h=480,
    corner_frac=0.25,
    allowed_corners=("top_right",),
    corner_frac_w=0.44,
    corner_frac_h=None,
    timestamps_frac=(0.20, 0.38, 0.56, 0.74, 0.90),
):
    """
    Detect static, sharp watermark/logo regions in the 4 corners of a video.

    Combines temporal stability (pixels barely change across body frames)
    with spatial edge contrast (rejecting flat dark canvases, letterbox bars,
    quiet backgrounds, and already-blurred patches).

    Returns:
        List of (x, y, w, h) tuples in 1080x1920 coordinates.
        Empty list if nothing detected or on error.
    """
    try:
        dur = _get_duration(video_path)
        timestamps = [max(0.5, dur * t) for t in timestamps_frac]

        frames = []
        for t in timestamps:
            f = _extract_gray_frame(video_path, t, scale_w, scale_h)
            if f:
                frames.append(f)

        if len(frames) < 3:
            return []

        frac_w = corner_frac if corner_frac_w is None else corner_frac_w
        frac_h = corner_frac if corner_frac_h is None else corner_frac_h
        cw = int(scale_w * frac_w)
        ch = int(scale_h * frac_h)
        all_corners = {
            "top_left":     (0,              0,               cw, ch),
            "top_right":    (scale_w - cw,   0,               cw, ch),
            "bottom_left":  (0,              scale_h - ch,    cw, ch),
            "bottom_right": (scale_w - cw,   scale_h - ch,    cw, ch),
        }
        allowed_set = set(allowed_corners) if allowed_corners is not None else set(all_corners.keys())
        corners = {k: v for k, v in all_corners.items() if k in allowed_set}

        scale_x = 1080 / scale_w
        scale_y = 1920 / scale_h
        results = []

        try:
            import cv2
            import numpy as np
            use_cv = True
        except Exception:
            use_cv = False

        if use_cv:
            arr = np.stack(
                [np.frombuffer(f, dtype=np.uint8).reshape(scale_h, scale_w).astype(np.float32) for f in frames],
                axis=0,
            )
            # Temporal mean absolute difference across consecutive frames
            t_diff = np.mean(np.abs(np.diff(arr, axis=0)), axis=0)
            static_mask = t_diff < 18.0
            # Spatial gradient on the temporal-mean frame: blurred/flat areas have near-zero gradient
            mean_img = np.mean(arr, axis=0)
            grad = np.zeros_like(mean_img)
            grad[1:-1, 1:-1] = (
                np.abs(mean_img[1:-1, 2:] - mean_img[1:-1, :-2])
                + np.abs(mean_img[2:, 1:-1] - mean_img[:-2, 1:-1])
            )
            sharp_static = static_mask & (grad >= 48.0)

            for name, (cx, cy, ccw, cch) in corners.items():
                sub = sharp_static[cy:cy + cch, cx:cx + ccw]
                u8 = sub.astype(np.uint8) * 255
                dil = cv2.dilate(u8, np.ones((7, 11), np.uint8))
                nlab, labels, stats, _ = cv2.connectedComponentsWithStats(dil)
                best_boxes = []
                for idx in range(1, nlab):
                    bx, by, bw, bh, _area = stats[idx]
                    edge_px = int(np.count_nonzero(u8[labels == idx]))
                    if edge_px < 35 or bw < 10 or bh < 6:
                        continue
                    # Reject full-quadrant background clusters
                    if bw > ccw * 0.92 and bh > cch * 0.85:
                        continue
                    if (edge_px / max(1, bw * bh)) < 0.04:
                        continue
                    best_boxes.append((edge_px, cx + bx, cy + by, bw, bh))
                if not best_boxes:
                    continue
                best_boxes.sort(reverse=True)
                _, rx, ry, rw, rh = best_boxes[0]
                pad_x, pad_y = 6, 4
                zone_x0 = int(cx * scale_x)
                zone_y0 = int(cy * scale_y)
                zone_x1 = min(1080, int((cx + ccw) * scale_x))
                zone_y1 = min(1920, int((cy + cch) * scale_y))
                abs_x = max(zone_x0, int((rx - pad_x) * scale_x))
                abs_y = max(zone_y0, int((ry - pad_y) * scale_y))
                abs_x1 = min(zone_x1, int((rx + rw + pad_x) * scale_x))
                abs_y1 = min(zone_y1, int((ry + rh + pad_y) * scale_y))
                abs_w = max(0, abs_x1 - abs_x)
                abs_h = max(0, abs_y1 - abs_y)
                if abs_w >= 16 and abs_h >= 16:
                    results.append((abs_x, abs_y, abs_w, abs_h))
            return results

        # Pure-Python fallback (no numpy/cv2): require both temporal stability and spatial edge contrast
        n = scale_w * scale_h
        variance = bytearray(n)
        for j in range(len(frames) - 1):
            fa, fb = frames[j], frames[j + 1]
            for i in range(n):
                variance[i] = min(255, variance[i] + abs(fa[i] - fb[i]))
        mean_buf = [sum(f[i] for f in frames) // len(frames) for i in range(n)]
        THRESHOLD = 18 * (len(frames) - 1)

        for name, (cx, cy, ccw, cch) in corners.items():
            sx, sy = [], []
            for row in range(max(1, cy), min(scale_h - 1, cy + cch)):
                row_off = row * scale_w
                for col in range(max(1, cx), min(scale_w - 1, cx + ccw)):
                    idx = row_off + col
                    if variance[idx] < THRESHOLD:
                        g = abs(mean_buf[idx + 1] - mean_buf[idx - 1]) + abs(mean_buf[idx + scale_w] - mean_buf[idx - scale_w])
                        if g >= 48:
                            sx.append(col)
                            sy.append(row)

            if len(sx) < 24:
                continue

            min_x, max_x = min(sx), max(sx)
            min_y, max_y = min(sy), max(sy)
            bw, bh = max_x - min_x, max_y - min_y
            if bw < 6 or bh < 6:
                continue
            if bw > ccw * 0.92 and bh > cch * 0.85:
                continue

            pad_x = 4
            pad_y = 3
            zone_x0 = int(cx * scale_x)
            zone_y0 = int(cy * scale_y)
            zone_x1 = min(1080, int((cx + ccw) * scale_x))
            zone_y1 = min(1920, int((cy + cch) * scale_y))
            abs_x = max(zone_x0, int((min_x - pad_x) * scale_x))
            abs_y = max(zone_y0, int((min_y - pad_y) * scale_y))
            abs_x1 = min(zone_x1, int((max_x + pad_x + 1) * scale_x))
            abs_y1 = min(zone_y1, int((max_y + pad_y + 1) * scale_y))
            abs_w = max(0, abs_x1 - abs_x)
            abs_h = max(0, abs_y1 - abs_y)
            if abs_w < 16 or abs_h < 16:
                continue

            results.append((abs_x, abs_y, abs_w, abs_h))

        return results

    except Exception as e:
        print(f"   ⚠️ Logo detection lỗi: {e}")
        return []


def _iou(region_a, region_b) -> float:
    ax, ay, aw, ah = region_a
    bx, by, bw, bh = region_b
    ix1, iy1 = max(ax, bx), max(ay, by)
    ix2, iy2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def verify_watermark_removed(final_video_path: str, original_regions: list, iou_threshold: float = 0.2) -> bool:
    """Re-run sharp static-logo detection on body frames of the rendered output video.

    ``original_regions`` are the watermark regions detected on the *source*
    clip before the delogo/blur filter ran. Samples body timestamps (skipping
    the channel intro frame) and checks whether crisp, unblurred static edges
    still overlap one of those spots. Returns True when the watermark appears
    blurred/removed (safe), False when a sharp static logo still overlaps.

    Detection failures do not block upload on their own (returns True) since
    this is a secondary safety check, not the only one.
    """
    if not original_regions:
        return True
    try:
        remaining = detect_logo_regions(
            final_video_path,
            timestamps_frac=(0.22, 0.40, 0.58, 0.76, 0.90),
        )
    except Exception:
        return True
    return not any(
        _iou(region, original) >= iou_threshold
        for region in remaining
        for original in original_regions
    )
