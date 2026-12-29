"""Render approved picture ranges against recorded narration, without remote services."""
from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from shared.core.video.corner_logo import blur_chain, locate_logo
from shared.core.video.ffmpeg_utils import ffmpeg_command, ffprobe_command
from shared.core.video.video_encoding import final_output_args
from shared.core.video.video_qa import verify_audio_subtitle_sync

FONT_DIR = Path(__file__).resolve().parents[3] / "assets" / "font"
FONT = FONT_DIR / "Inter_18pt-Bold.ttf"
NAVY = "#0B1729"
WHITE = "#F4F7FC"
MINT = "#53E2C4"


def _font(size):
    return ImageFont.truetype(str(FONT), size)


def _stamp(cs):
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def caption_groups(text):
    """Balance two-line cards, preferring sentence boundaries and avoiding orphans."""
    words = text.split()
    font = _font(57)
    n = len(words)
    best = {n: (0, [])}
    for start in range(n - 1, -1, -1):
        options = []
        for stop in range(start + 1, min(n, start + 13) + 1):
            if stop not in best:
                continue
            count = stop - start
            boundary = words[stop - 1].endswith((".", ",", "!", "?", ";"))
            cost = (count - 9) ** 2 + (0 if boundary else 10)
            if count < 4:
                cost += 70
            for mid in range(start + 1, stop + 1):
                if max(mid - start, stop - mid) > 7:
                    continue
                lines = [" ".join(words[start:mid]), " ".join(words[mid:stop])]
                widths = [font.getlength(line) for line in lines]
                if max(widths) > 805:
                    continue
                balance = abs(widths[0] - widths[1]) / 70 if lines[1] else 0
                if words[mid - 1].endswith((".", ",", "!", "?")):
                    balance -= 4
                options.append((cost + balance + best[stop][0],
                                [[line for line in lines if line]] + best[stop][1]))
        if options:
            best[start] = min(options, key=lambda x: x[0])
    if not words or 0 not in best:
        raise ValueError("Caption cannot fit inside the safe zone")
    return best[0][1]


def write_script_captions(beats, path, durations, *, offset=0):
    """One contiguous centisecond clock. Respect each measured audio boundary."""
    from shared.modules.subtitle_renderer import _get_ass_header

    lines = [_get_ass_header(font_size=64, margin_v=338, margin_l=80, margin_r=170,
                             font_name="Inter", hex_color="#FFFFFF", outline=3, text_align="left")]
    cur = float(offset)
    for beat, seconds in zip(beats, durations, strict=True):
        parts = caption_groups(beat["voice_over"])
        if not parts or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("Invalid narration or duration")
        weights = [sum(len(line.split()) for line in group) for group in parts]
        start = round(cur * 100)
        for i, group in enumerate(parts):
            end = round(100 * (cur + seconds * sum(weights[:i + 1]) / sum(weights)))
            if end <= start:
                raise ValueError("Narration interval too short")
            text = r"\N".join(re.sub(r"[{}\\]", "", part) for part in group)
            lines.append(f"Dialogue: 0,{_stamp(start)},{_stamp(end)},Default,,0,0,0,,{text}\n")
            start = end
        cur += seconds
    Path(path).write_text("".join(lines), encoding="utf-8")
    if not verify_audio_subtitle_sync(cur, str(path))["sync_ok"]:
        raise ValueError("Invalid subtitle timing")
    return str(path)


def _heading(draw, text, cfg, intro):
    """Studio stores X as an offset from the canvas centre, Y as a top ratio."""
    width = round(1080 * min(.98, max(.25, float(cfg.get("text_w", .74)))))
    left = min(1080 - width, max(0, round(540 + float(cfg.get("text_x", 0)) - width / 2)))
    top = float(cfg.get("text_y1") or .70)
    body = float(cfg.get("text_y_content") or 0)
    y = round(1920 * (top if intro else body if body > 0 else min(.86, top + .1)))
    height = round(1920 * max(.06, float(cfg.get("text_y2") or top + .14) - top))
    align = cfg.get("text_align", "center")
    stroke = int(cfg.get("text_stroke") or 0)
    path = FONT_DIR / Path(str(cfg.get("text_font") or FONT.name)).name
    for size in range(int(cfg.get("text_size") or 50), 15, -1):
        font = ImageFont.truetype(str(path if path.is_file() else FONT), size)
        words = text.split()
        lines = [" ".join(words)]
        if font.getlength(lines[0]) + 2 * stroke > width:
            splits = []
            for n in range(1, len(words)):
                pair = [" ".join(words[:n]), " ".join(words[n:])]
                widths = [font.getlength(line) + 2 * stroke for line in pair]
                if max(widths) <= width:
                    score = abs(widths[0] - widths[1])
                    if words[n - 1].endswith((",", ".", "?", "!")):
                        score -= width * .4
                    splits.append((score, pair))
            if not splits:
                continue
            lines = min(splits, key=lambda row: row[0])[1]
        boxes = [font.getbbox(line, stroke_width=stroke) for line in lines]
        spacing = round(size * 1.18)
        if any(r - l > width or j * spacing + b - t > height
               for j, (l, t, r, b) in enumerate(boxes)):
            continue
        for j, (line, (l, t, r, b)) in enumerate(zip(lines, boxes)):
            free = width - (r - l)
            x = left + {"left": 0, "right": free}.get(align, free // 2)
            draw.text((x - l, y + j * spacing - t), line, font=font,
                      fill=cfg.get("text_color") or WHITE, stroke_width=stroke,
                      stroke_fill=cfg.get("text_stroke_color") or NAVY)
        return
    raise ValueError("Shorten the scene heading")


def _check_ranges(beats, detection):
    used = []
    blocked = detection.intervals if detection.has_frame else []
    if detection.full_frame_mode or (detection.has_frame and not blocked):
        raise ValueError("SOURCE_FRAME_REVIEW: không xác định được đoạn hình sạch")
    for beat in beats:
        start, end = map(float, beat["source_range"])
        if any(start < b + .1 and end > a - .1 for a, b in blocked):
            raise ValueError("SOURCE_FRAME_REVIEW: cảnh trùng frame nguồn")
        if any(start < b and end > a for a, b in used):
            raise ValueError("REPEATED_SOURCE_RANGE: cảnh dùng lại đoạn đã dựng")
        used.append((start, end))


def _channel_frame(channel_id, intro):
    root = FONT_DIR.parent / "channels"
    key = str(channel_id or "").lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", key) or key in {".", ".."}:
        raise ValueError("Missing channel for narrated cut")
    folder = root / key
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    use_body = not intro and config.get("has_frame_content") and not config.get("frame_content_disabled")
    path = folder / ("frame_content.png" if use_body else "frame_intro.png")
    with Image.open(path) as im:
        return im.convert("RGBA").resize((1080, 1920), Image.Resampling.LANCZOS)


def opening_headline(beat, title=""):
    """Prefer the story headline to the short label of the first shot."""
    voice = str(beat.get("voice_over") or "").strip()
    first = re.split(r"(?<=[.?!])\s+", voice, maxsplit=1)[0]
    candidates = [title, beat.get("on_screen_text"), first, beat.get("chapter")]
    clean = [" ".join(str(item).split()) for item in candidates if item and str(item).strip()]
    for item in clean:
        if 8 <= len(item.split()) <= 18 and len(item) <= 96:
            return item
    return next((item for item in clean if len(item) <= 96), "")


def _panel(beat, i, count, source, category, photo=None, *, channel_id="Adsupnews", text_settings=None):
    frame = _channel_frame(channel_id, i == 0)
    if photo:
        panel = Image.new("RGBA", (1080, 1920), NAVY)
        panel.alpha_composite(frame)
        with Image.open(photo) as raw:
            fitted = ImageOps.contain(ImageOps.exif_transpose(raw).convert("RGB"), (1032, 832),
                                      Image.Resampling.LANCZOS)
            panel.paste(fitted, ((1080 - fitted.width) // 2, 827 - fitted.height // 2))
    else:
        panel = frame
    d = ImageDraw.Draw(panel)
    title = beat.get("chapter") or beat.get("on_screen_text") or category
    cfg = json.loads((FONT_DIR.parent / "channels" / channel_id.lstrip("@") / "config.json").read_text(encoding="utf-8"))
    cfg.update({k: v for k, v in (text_settings or {}).items() if k.startswith("text_") and v not in (None, "")})
    _heading(d, title, cfg, i == 0)
    if source:
        d.text((380 if photo else 78, 1640), source[:60], font=_font(27), fill=WHITE, stroke_width=2, stroke_fill=NAVY)
    return panel.convert("RGB") if photo else panel


def get_editorial_plan(content, source, *, photos=False):
    """Opt in per job. Never infer evidence or the clean status of an unknown source."""
    plan = content.get("editorial_plan")
    if not isinstance(plan, dict) or plan.get("mode") != "narrated_cut":
        return None
    beats = content.get("beats") or []
    if not beats or any(not row.get("voice_over") for row in beats):
        raise ValueError("Missing narration in cut list")
    if not photos and any(not row.get("source_range") for row in beats):
        raise ValueError("Missing source_range in cut list")
    result = {"source": str(source or "").strip(), "category": str(plan.get("category") or "Đời sống"),
              "headline": opening_headline(beats[0], content.get("title_tiktok"))}
    if not photos:
        result["top_right_logo"] = plan.get("top_right_logo", True)
        result["wide"] = plan.get("wide") is True
        result["active_rect"] = plan.get("active_rect")
    return result


def render_editorial_cut(output, beats, voice_files, *, category, source, video=None, photos=None,
                         wide=False, active_rect=None, channel_id=None, text_settings=None, headline="", top_right_logo=True):
    """Use measured beat durations and local media only. Keep an uncropped context view."""
    if bool(video) == bool(photos) or not beats or not voice_files:
        raise ValueError("Expected narration and exactly one visual source")
    if photos and len(photos) != len(beats):
        raise ValueError("Expected one photo for each beat")
    durations = [float(b["duration_hint"]) for b in beats]
    if not all(math.isfinite(d) and d >= 1 / 30 for d in durations):
        raise ValueError("Invalid beat duration")
    def length(file):
        media = Path(file).resolve(strict=True)
        result = subprocess.check_output(ffprobe_command(
            "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(media)
        ), text=True, timeout=20)
        return float(result.strip())

    audio_length = sum(length(file) for file in voice_files)
    if len(voice_files) == 2 and len(beats) >= 2:
        hook = length(voice_files[0])
        scale = (audio_length - hook) / sum(durations[1:])
        durations = [hook, *(d * scale for d in durations[1:])]
    elif abs(audio_length - sum(durations)) > 0.12:
        raise ValueError("The cut list does not match the measured narration length")
    source_length = length(video) if video else 0
    logo_box = None
    if video:
        from shared.core.video.frame_detector import detect_competitor_frame_timeline
        _check_ranges(beats, detect_competitor_frame_timeline(str(video)))
        logo_box = locate_logo(video, [beat["source_range"] for beat in beats], top_right_logo)
        print(f"[Logo] top right in source pixels: {logo_box}")
    dest = Path(output).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix="cut_") as folder:
        tmp = Path(folder)
        args = ["-y", "-loglevel", "error", "-filter_complex_threads", "3"]
        graph = []
        idx = 0
        elapsed = 0
        for i, (beat, duration) in enumerate(zip(beats, durations)):
            if i == 0:
                beat = dict(beat, chapter=opening_headline(beat, headline))
            panel = _panel(beat, i, len(beats), source, category, photos[i] if photos else None, channel_id=channel_id, text_settings=text_settings)
            panel.save(tmp / f"{i}.png", compress_level=1)
            frames = round((elapsed + duration) * 30) - round(elapsed * 30)
            elapsed += duration
            args += ["-i", f"{i}.png"]
            fmt = "rgba" if video else "yuv420p"
            graph.append(f"[{idx}:v]format={fmt},loop=loop=-1:size=1:start=0,settb=1/30,setpts=N,fps=30,trim=end_frame={frames}[p{i}]")
            idx += 1
            if video:
                start, end = map(float, beat["source_range"])
                if not 0 <= start < end <= source_length + 0.04:
                    raise ValueError("Invalid source range")
                args += ["-threads", "2", "-ss", str(start), "-t", str(end - start),
                         "-i", str(Path(video).resolve())]
                chain = f"[{idx}:v]setpts=(PTS-STARTPTS)*{duration/(end-start):.9f},fps=30,"
                chain = blur_chain(chain, i, logo_box)
                if active_rect:
                    x, y, w, h = active_rect
                    chain += f"crop={int(w)}:{int(h)}:{int(x)}:{int(y)},"
                chain += f"tpad=stop_mode=clone:stop_duration=0.25,trim=end_frame={frames},setsar=1"
                # Only one copy of the source. Keep the whole wide picture above the channel artwork.
                if wide:
                    chain += ",scale=1080:860:force_original_aspect_ratio=decrease:force_divisible_by=2," \
                             "pad=1080:1920:(ow-iw)/2:(960-ih)/2:color=0x0B1729"
                else:
                    chain += ",scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2," \
                             "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x0B1729"
                graph += [chain + f",setsar=1[shot{i}]",
                          f"[shot{i}][p{i}]overlay=0:0:shortest=1,format=yuv420p[v{i}]"]
                idx += 1
            else:
                graph.append(f"[p{i}]null[v{i}]")
        graph.append("".join(f"[v{i}]" for i in range(len(beats))) + f"concat=n={len(beats)}:v=1:a=0[v]")
        for j, file in enumerate(voice_files):
            args += ["-i", str(Path(file).resolve())]
            graph.append(f"[{idx+j}:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[a{j}]")
        graph.append("".join(f"[a{j}]" for j in range(len(voice_files))) +
                     f"concat=n={len(voice_files)}:v=0:a=1,loudnorm=I=-16:TP=-1.5:LRA=9[a]")
        cmd = ffmpeg_command(*args, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]",
                             *final_output_args(), "-threads", "6", "render.mp4")
        subprocess.run(cmd, cwd=folder, check=True, timeout=600)
        if abs(length(tmp / "render.mp4") - audio_length) > 0.12:
            raise RuntimeError("Output timeline drifted from narration")
        (tmp / "render.mp4").replace(dest)
    return {"final_path": str(dest), "subtitle_ass_path": "",
            "source_credit_applied": True, "encode_passes": 1,
            "watermark_details": {"top_right_source_box": logo_box, "blur_applied": bool(logo_box)}}
