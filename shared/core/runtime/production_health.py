"""Reconcile upload receipts and per-source outcomes. No external calls on page refresh."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path

from shared.database.jsonl_store import append_jsonl_rotating
from shared.infra.paths import DATA_LOGS_DIR

VN = timezone(timedelta(hours=7))
SOURCES = ("article", "facebook_page", "facebook_group", "youtube", "vnego", "tiktok")
REVIEW = {"SOURCE_FRAME_REVIEW", "DOMESTIC_SCOPE_REVIEW", "WATERMARK_DETECTED",
          "FREEZE_FRAME_DETECTED", "VIDEO_QA_REVIEW"}


def records(path):
    if not path.is_file():
        return
    with path.open(encoding="utf-8", errors="replace") as file:
        for line in file:
            try:
                item = json.loads(line)
                if isinstance(item, dict):
                    yield item
            except ValueError:
                continue


def note_run(source, name, success, channel=""):
    try:
        append_jsonl_rotating(Path(os.getenv("PRODUCTION_RUNS_DIR") or DATA_LOGS_DIR) / "source_runs.jsonl", {
            "ts": datetime.now(VN).isoformat(), "source": source, "name": str(name),
            "success": int(success), "channel": str(channel).strip().lstrip("@"),
        })
    except OSError as exc:
        print(f"Không ghi được thống kê lượt quét: {exc}")


def origin(row):
    source = row.get("source_type") or row.get("pl")
    url = str(row.get("item_id") or row.get("source_url") or "").lower()
    if source in SOURCES:
        return source
    if "youtube.com/" in url or "youtu.be/" in url:
        return "youtube"
    if "tiktok.com/" in url or source == "tiktok_matrix":
        return "tiktok"
    if "/groups/" in url or source == "group":
        return "facebook_group"
    if any(s in url for s in ("tuoitre.vn/video", "vnexpress.net/video", "video.vnexpress.net", "dantri.com.vn/video")):
        return "vnego"
    if source == "facebook" and "facebook.com/" in url:
        return "facebook_page"
    return "unknown"


def outcome(row):
    code = str(row.get("error_code") or "")
    status = row.get("st") or row.get("status")
    if code in REVIEW or status in ("qa_review", "scope_review", "pending_review"):
        return "review"
    if status in ("skip", "rejected", "scope_rejected") or code.endswith(("_REJECT", "_REJECTED")):
        return "rejected"
    if status in ("failed", "qa_failed"):
        return "failed"
    return ""


def day_of(value):
    try:
        return datetime.fromisoformat(str(value)).astimezone(VN).date().isoformat()
    except ValueError:
        return ""


def snapshot(root, day, allowed=None):
    folder = Path(root) / "data" / "logs"
    def visible(ch):
        return allowed is None or (ch and ch.lower() in allowed)

    receipts = {}
    for row in records(folder / "production_ledger.jsonl"):
        ch = str(row.get("channel_id") or "").strip().lstrip("@")
        if not visible(ch) or row.get("source_type") not in SOURCES:
            continue
        if row.get("publish_status") not in (None, "", "uploaded", "published"):
            continue
        if row.get("drive_link") and row.get("sheet_row"):
            receipts[(ch, row["drive_link"])] = row
    try:
        audit = json.loads((folder / f"production_check_{day}.json").read_text())
    except (OSError, ValueError):
        audit = {}
    checks = {(r["id"], r["channel"], str(r["row"])): r for r in audit.get("rows", [])}
    totals, today = defaultdict(Counter), defaultdict(Counter)
    statuses = {s: Counter() for s in (*SOURCES, "unknown")}
    last, done = {}, set()
    for (ch, _), row in receipts.items():
        source = row["source_type"]
        totals[ch][source] += 1
        stamp = row.get("created_at") or ""
        last[source] = max(last.get(source, ""), stamp)
        if day_of(stamp) != day:
            continue
        today[ch][source] += 1
        done.add((row.get("source_url"), ch.lower()))
        check = checks.get((row.get("content_id"), ch, str(row.get("sheet_row"))))
        status = "unchecked"
        if check:
            status = "verified" if check["sheet"] == check["drive"] == "ok" else "check_required"
        statuses[source][status] += 1
        statuses[source]["uploaded"] += 1
    events = {}
    done_urls = {url for url, _ in done if url}
    for i, row in enumerate(records(folder / "quality_log.jsonl")):
        if day_of(row.get("ts")) != day:
            continue
        src = origin(row)
        ch = str(row.get("channel_id") or (row.get("src") if src == "tiktok" else "") or "").lower().lstrip("@")
        url = row.get("item_id") or row.get("source_url")
        result = outcome(row)
        if not result or not visible(ch) or (url, ch) in done:
            continue
        if str(url).startswith(("https://example.test/", "https://example.com/")):
            continue
        if not ch and url in done_urls:
            continue
        if not url:
            continue
        events[(url, ch, src)] = result
    for (_, _, src), result in events.items():
        statuses[src][result] += 1
    streaks = Counter()
    for row in records(folder / "source_runs.jsonl"):
        if not visible(row.get("channel", "")) or day_of(row.get("ts")) != day:
            continue
        key = row["source"], row["name"], row["channel"]
        streaks[key] = 0 if row["success"] else streaks[key] + 1
    alerts = [dict(source=s, name=n, channel=c, runs=count)
              for (s, n, c), count in streaks.items() if count >= 3]
    return totals, today, last, {"sources": statuses, "alerts": alerts, "checked_at": audit.get("checked_at")}


def watermark_evidence(video, qa, channel, root=None):
    """Save three whole-frame samples before cleanup, with bounded per-channel retention."""
    if "WATERMARK_DETECTED" not in getattr(qa, "blocking_errors", ()):
        return ""
    import hashlib
    import time
    import subprocess
    from shared.core.ffmpeg_utils import ffmpeg_command

    try:
        folder = Path(root or DATA_LOGS_DIR) / "watermark_evidence" / hashlib.sha256(
            str(channel).encode()).hexdigest()[:16]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{time.time_ns()}.jpg"
        duration = max(.1, float(getattr(qa, "duration", 0) or 0))
        args = []
        for fraction in (.12, .5, .85):
            args.extend(["-ss", str(duration*fraction), "-threads", "1", "-i", str(video)])
        graph = ";".join(f"[{i}:v]scale=480:-2[v{i}]" for i in range(3))
        subprocess.run(ffmpeg_command("-v", "error", *args, "-filter_complex",
                       graph+";[v0][v1][v2]hstack=inputs=3", "-frames:v", "1", "-q:v", "2", str(path)),
                       capture_output=True, check=True, timeout=25)
        if not path.is_file():
            return ""
        for stale in sorted(folder.glob("*.jpg"), reverse=True)[20:]:
            stale.unlink(missing_ok=True)
        return str(path)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Không lưu được ảnh QA: {type(exc).__name__}")
        return ""
