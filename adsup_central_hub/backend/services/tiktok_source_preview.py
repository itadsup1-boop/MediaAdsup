"""Fetch the latest video of a TikTok source channel and capture two visual calibration snapshots:
1) `intro.jpg` — opening segment WITH the source channel's frame (if present)
2) `clean.jpg` — body segment WITHOUT the source channel's frame

Temporary downloaded `.mp4` files are always removed immediately after extraction; only lightweight
JPEG snapshots (~60–120 KB each) and `meta.json` are cached under `data/cache/tiktok_source_previews/`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from shared.core.video.ffmpeg_utils import ffmpeg_command, ffprobe_command
from shared.core.video.frame_detector import FrameDetectionResult, detect_competitor_frame_timeline
from shared.infra.paths import DATA_DIR
from shared.services.tiktok_clipssaver import channel_username

VN_TZ = timezone(timedelta(hours=7))
CACHE_ROOT = DATA_DIR / "cache" / "tiktok_source_previews"
_KEY_RE = re.compile(r"^[a-zA-Z0-9._-]{4,80}$")

_LOCKS_GUARD = threading.Lock()
_SOURCE_LOCKS: dict[str, threading.Lock] = {}


def _get_source_lock(source_key: str) -> threading.Lock:
    with _LOCKS_GUARD:
        lock = _SOURCE_LOCKS.get(source_key)
        if lock is None:
            lock = threading.Lock()
            _SOURCE_LOCKS[source_key] = lock
        return lock


def normalize_source_url(source_url: str) -> str:
    raw = str(source_url or "").strip()
    if not raw:
        return ""
    return raw.rstrip("/")


def source_preview_key(source_url: str) -> str:
    """Return a stable, filesystem-safe directory key for a TikTok source URL."""
    norm = normalize_source_url(source_url)
    user = channel_username(norm).lower() if norm else ""
    slug = re.sub(r"[^a-z0-9._-]+", "_", user).strip("._-")[:32] or "source"
    digest = hashlib.sha256(norm.lower().encode("utf-8")).hexdigest()[:10]
    return f"{slug}_{digest}"


def _preview_dir(source_url: str, *, cache_root: Path | None = None) -> Path:
    root = cache_root or CACHE_ROOT
    return root / source_preview_key(source_url)


def probe_video_info(video_path: str) -> tuple[int, int, float]:
    """Return `(width, height, duration_sec)` using ffprobe."""
    cmd = ffprobe_command(
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height:format=duration",
        "-of",
        "json",
        video_path,
    )
    width, height, duration = 1080, 1920, 0.0
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            payload = json.loads(proc.stdout)
            streams = payload.get("streams") or []
            if streams:
                width = int(streams[0].get("width") or width)
                height = int(streams[0].get("height") or height)
            fmt = payload.get("format") or {}
            duration = float(fmt.get("duration") or 0.0)
    except Exception:
        pass
    return width, height, max(0.0, duration)


def pick_sample_timestamps(
    duration: float,
    detection: FrameDetectionResult | None,
) -> dict[str, Any]:
    """Choose two representative timestamps:
    - `intro_sec`: early segment WITH source channel frame (if detected)
    - `clean_sec`: later body segment WITHOUT source channel frame
    """
    dur = max(0.5, float(duration or (detection.duration_sec if detection else 0.0) or 10.0))
    intervals: list[tuple[float, float]] = []
    if detection and detection.intervals:
        intervals = sorted(
            (max(0.0, float(s)), min(dur, float(e)))
            for s, e in detection.intervals
            if float(e) > float(s) + 0.1
        )

    has_frame = bool(detection and detection.has_frame and intervals)
    intro_frame_end = (
        float(detection.intro_frame_end_sec)
        if (detection and detection.intro_frame_end_sec is not None)
        else None
    )

    # 1. Pick opening frame timestamp (WITH source frame)
    if has_frame:
        s0, e0 = intervals[0]
        span0 = max(0.1, e0 - s0)
        # Skip initial 0.0s fade-in and stay safely inside the detected frame interval
        intro_sec = s0 + min(1.4, max(0.35, span0 * 0.40))
        if e0 - intro_sec < 0.20 and span0 > 0.40:
            intro_sec = s0 + span0 * 0.5
        intro_sec = max(0.1, min(dur - 0.2, intro_sec))
        intro_has_source_frame = True
    else:
        intro_sec = min(1.2, max(0.2, dur * 0.12))
        intro_has_source_frame = False

    # 2. Compute clean (frame-free) intervals with safety margin around transitions
    pad = 0.35
    clean_gaps: list[tuple[float, float]] = []
    if intervals:
        cursor = 0.0
        for s, e in intervals:
            gap_end = max(cursor, s - pad)
            if gap_end - cursor >= 0.45:
                clean_gaps.append((cursor, gap_end))
            cursor = max(cursor, min(dur, e + pad))
        tail_end = max(cursor, dur - 0.25)
        if tail_end - cursor >= 0.45:
            clean_gaps.append((cursor, tail_end))
    else:
        clean_start = min(dur * 0.45, max(intro_sec + 2.5, 4.0))
        clean_gaps.append((clean_start, max(clean_start + 0.5, dur - 0.25)))

    # Prefer clean gaps strictly AFTER the intro frame ends
    after_cut = (
        intro_frame_end
        if intro_frame_end is not None
        else (intervals[0][1] if intervals else intro_sec)
    )
    later_gaps = [g for g in clean_gaps if g[1] > after_cut + 0.3]
    chosen_pool = later_gaps if later_gaps else clean_gaps

    clean_is_fallback = False
    if chosen_pool:
        # Pick the longest clean segment so the captured frame is representative of main body
        best_s, best_e = max(chosen_pool, key=lambda g: g[1] - g[0])
        gap_len = max(0.1, best_e - best_s)
        clean_sec = best_s + min(2.0, gap_len * 0.40)
        clean_sec = max(0.2, min(dur - 0.25, clean_sec))
        suggested_content_start = round(max(0.0, best_s), 1)
    else:
        # Full-duration competitor frame (no clean gap exists) -> sample mid-body
        clean_is_fallback = True
        clean_sec = min(max(intro_sec + 3.0, dur * 0.55), max(0.2, dur - 0.5))
        suggested_content_start = round(min(max(3.5, intro_sec + 2.5), dur * 0.5), 1)

    # Ensure two snapshots are visibly distinct when the video is long enough
    if dur >= 3.0 and abs(clean_sec - intro_sec) < 0.8:
        clean_sec = min(dur - 0.25, max(intro_sec + 1.5, dur * 0.55))

    return {
        "intro_sec": round(intro_sec, 2),
        "clean_sec": round(clean_sec, 2),
        "intro_has_source_frame": intro_has_source_frame,
        "clean_is_fallback": clean_is_fallback,
        "suggested_content_start": suggested_content_start,
        "frame_mode": detection.frame_mode if detection else "none",
        "intro_frame_end_sec": round(intro_frame_end, 2) if intro_frame_end is not None else None,
        "intervals": [[round(s, 2), round(e, 2)] for s, e in intervals],
        "detection_reason": detection.reason if detection else "",
    }


def extract_frame_jpg(video_path: str, timestamp_sec: float, output_jpg: str) -> bool:
    """Extract one sharp JPEG frame at `timestamp_sec` using FFmpeg."""
    ts = f"{max(0.0, float(timestamp_sec)):.3f}"
    os.makedirs(os.path.dirname(output_jpg), exist_ok=True)
    # Fast input seek first
    cmd_fast = ffmpeg_command(
        "-y",
        "-ss",
        ts,
        "-i",
        video_path,
        "-frames:v",
        "1",
        "-q:v",
        "2",
        output_jpg,
    )
    proc = subprocess.run(cmd_fast, capture_output=True, text=True, timeout=30, check=False)
    if proc.returncode == 0 and os.path.isfile(output_jpg) and os.path.getsize(output_jpg) > 512:
        return True

    # Accurate fallback seek if near EOF
    cmd_slow = ffmpeg_command(
        "-y",
        "-i",
        video_path,
        "-ss",
        ts,
        "-frames:v",
        "1",
        "-q:v",
        "2",
        output_jpg,
    )
    proc2 = subprocess.run(cmd_slow, capture_output=True, text=True, timeout=45, check=False)
    return proc2.returncode == 0 and os.path.isfile(output_jpg) and os.path.getsize(output_jpg) > 512


def _format_cached_response(
    source_url: str,
    meta: dict[str, Any],
    folder: Path,
) -> dict[str, Any]:
    key = folder.name
    intro_file = folder / "intro.jpg"
    clean_file = folder / "clean.jpg"
    has_intro = intro_file.is_file() and intro_file.stat().st_size > 512
    has_clean = clean_file.is_file() and clean_file.stat().st_size > 512
    ver_intro = int(intro_file.stat().st_mtime) if has_intro else 0
    ver_clean = int(clean_file.stat().st_mtime) if has_clean else 0
    return {
        "status": "success",
        "exists": has_intro or has_clean,
        "source_key": key,
        "source_url": normalize_source_url(source_url),
        "username": channel_username(source_url),
        "video_id": str(meta.get("video_id") or ""),
        "video_url": str(meta.get("video_url") or ""),
        "title": str(meta.get("title") or ""),
        "width": int(meta.get("width") or 1080),
        "height": int(meta.get("height") or 1920),
        "duration": float(meta.get("duration") or 0.0),
        "intro_sec": float(meta.get("intro_sec") or 0.0),
        "clean_sec": float(meta.get("clean_sec") or 0.0),
        "intro_has_source_frame": bool(meta.get("intro_has_source_frame", False)),
        "clean_is_fallback": bool(meta.get("clean_is_fallback", False)),
        "suggested_content_start": float(meta.get("suggested_content_start") or 0.0),
        "frame_mode": str(meta.get("frame_mode") or "none"),
        "intro_frame_end_sec": meta.get("intro_frame_end_sec"),
        "intervals": meta.get("intervals") or [],
        "detection_reason": str(meta.get("detection_reason") or ""),
        "captured_at": str(meta.get("captured_at") or ""),
        "intro_image_url": f"/api/tiktok/source-sample/image/{key}/intro?v={ver_intro}" if has_intro else "",
        "clean_image_url": f"/api/tiktok/source-sample/image/{key}/clean?v={ver_clean}" if has_clean else "",
    }


def get_cached_source_preview(
    source_url: str,
    *,
    cache_root: Path | None = None,
) -> dict[str, Any]:
    """Return cached preview metadata & image URLs for `source_url` without downloading."""
    norm = normalize_source_url(source_url)
    if not norm:
        return {"status": "success", "exists": False, "source_url": ""}
    folder = _preview_dir(norm, cache_root=cache_root)
    meta_path = folder / "meta.json"
    if not meta_path.is_file():
        return {
            "status": "success",
            "exists": False,
            "source_key": folder.name,
            "source_url": norm,
            "username": channel_username(norm),
        }
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return {
            "status": "success",
            "exists": False,
            "source_key": folder.name,
            "source_url": norm,
            "username": channel_username(norm),
        }
    return _format_cached_response(norm, meta if isinstance(meta, dict) else {}, folder)


def resolve_preview_image_path(
    source_key: str,
    slot: str,
    *,
    cache_root: Path | None = None,
) -> Path | None:
    """Safely resolve a cached snapshot JPEG path (`slot` must be `'intro'` or `'clean'`)."""
    if slot not in {"intro", "clean"}:
        return None
    if not _KEY_RE.match(str(source_key or "")):
        return None
    root = (cache_root or CACHE_ROOT).resolve()
    target = (root / source_key / f"{slot}.jpg").resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return None
    if target.is_file() and target.stat().st_size > 512:
        return target
    return None


def capture_tiktok_source_preview(
    source_url: str,
    *,
    force: bool = False,
    cache_root: Path | None = None,
) -> dict[str, Any]:
    """Download the latest video of `source_url`, auto-detect frame vs clean timestamps,
    capture `intro.jpg` & `clean.jpg`, delete the temporary `.mp4`, and return metadata.
    """
    norm = normalize_source_url(source_url)
    if not norm:
        raise ValueError("Thiếu đường dẫn kênh nguồn TikTok.")

    key = source_preview_key(norm)
    folder = _preview_dir(norm, cache_root=cache_root)
    lock = _get_source_lock(key)

    with lock:
        if not force:
            existing = get_cached_source_preview(norm, cache_root=cache_root)
            if existing.get("exists") and existing.get("intro_image_url") and existing.get("clean_image_url"):
                return existing

        from shared.modules.video_handler import (
            download_tiktok_video,
            get_channel_video_candidates,
        )

        candidates = get_channel_video_candidates(norm, limit=3)
        if not candidates:
            raise RuntimeError(
                f"Không quét được video mới nhất từ kênh {channel_username(norm) or norm} (ClipSaver không trả dữ liệu)."
            )

        tmp_dir = tempfile.mkdtemp(prefix=f"tiktok_sample_{key}_")
        downloaded_path = ""
        chosen_cand: dict[str, Any] = {}
        try:
            for cand in candidates[:3]:
                url = str(cand.get("url") or "").strip()
                if not url:
                    continue
                dl = download_tiktok_video(url, tmp_dir, candidate=cand)
                if isinstance(dl, dict):
                    orig = str(dl.get("original") or "").strip()
                    if orig and os.path.isfile(orig) and os.path.getsize(orig) > 1024:
                        downloaded_path = orig
                        chosen_cand = cand
                        break

            if not downloaded_path:
                raise RuntimeError(
                    f"Đã tìm thấy {len(candidates)} video mới nhất nhưng không tải được file MP4 mẫu từ {channel_username(norm) or norm}."
                )

            width, height, duration = probe_video_info(downloaded_path)
            detection: FrameDetectionResult | None = None
            try:
                detection = detect_competitor_frame_timeline(downloaded_path)
                if duration <= 0 and detection.duration_sec > 0:
                    duration = detection.duration_sec
            except Exception:
                detection = None

            picked = pick_sample_timestamps(duration, detection)

            folder.mkdir(parents=True, exist_ok=True)
            intro_tmp = str(folder / f"intro_{int(time.time() * 1000)}.tmp.jpg")
            clean_tmp = str(folder / f"clean_{int(time.time() * 1000)}.tmp.jpg")
            ok_intro = extract_frame_jpg(downloaded_path, picked["intro_sec"], intro_tmp)
            ok_clean = extract_frame_jpg(downloaded_path, picked["clean_sec"], clean_tmp)

            if not ok_intro and not ok_clean:
                raise RuntimeError("FFmpeg không chụp được khung hình mẫu từ video vừa tải.")

            intro_dst = folder / "intro.jpg"
            clean_dst = folder / "clean.jpg"
            if ok_intro:
                os.replace(intro_tmp, intro_dst)
            elif ok_clean:
                shutil.copy2(clean_tmp, intro_dst)
            if ok_clean:
                os.replace(clean_tmp, clean_dst)
            elif ok_intro and intro_dst.is_file():
                shutil.copy2(intro_dst, clean_dst)

            meta = {
                "source_url": norm,
                "username": channel_username(norm),
                "video_id": str(chosen_cand.get("video_id") or ""),
                "video_url": str(chosen_cand.get("url") or ""),
                "title": str(chosen_cand.get("title") or chosen_cand.get("caption") or "").strip()[:160],
                "width": width,
                "height": height,
                "duration": round(duration, 2),
                "intro_sec": picked["intro_sec"],
                "clean_sec": picked["clean_sec"],
                "intro_has_source_frame": picked["intro_has_source_frame"],
                "clean_is_fallback": picked["clean_is_fallback"],
                "suggested_content_start": picked["suggested_content_start"],
                "frame_mode": picked["frame_mode"],
                "intro_frame_end_sec": picked["intro_frame_end_sec"],
                "intervals": picked["intervals"],
                "detection_reason": picked["detection_reason"],
                "captured_at": datetime.now(VN_TZ).isoformat(timespec="seconds"),
            }
            meta_tmp = folder / "meta.tmp.json"
            meta_tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(meta_tmp, folder / "meta.json")
            return _format_cached_response(norm, meta, folder)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
