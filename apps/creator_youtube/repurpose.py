"""Cross-channel niche repurposing for previously processed YouTube Shorts.

Scans `youtube_history.json` (enriched with Vietnamese titles/hooks/scripts from
`data/logs/production_ledger.jsonl`), identifies videos originally assigned to a
different channel (e.g. via round-robin) that strictly match another target
channel's niche/audience, and re-renders & publishes them to the better-fit
channel without duplicating on any channel that already published the video.
"""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime
from typing import Any

from apps.creator_youtube import config as _yt_cfg
from apps.creator_youtube.config import (
    PROJECT_ROOT,
    TEMP_DIR,
    VN_TZ,
    claim_youtube_processing_slot,
    is_youtube_video_processed,
    load_youtube_history,
    load_youtube_sources,
    record_youtube_history,
    release_youtube_processing_slot,
    resolve_available_channels_for_youtube,
)
from apps.creator_youtube.youtube_crawler import (
    cleanup_youtube_download_artifacts,
    download_youtube_short,
)
from shared.core.channels.router import route_vnego_video
from shared.core.dedup.story_dedup import (
    DEFAULT_STORY_STORE_PATH,
    RECURRING_DAILY_RETENTION_SECONDS,
    StoryChannelIndex,
    _load_story_store,
    build_story_fingerprint,
    check_duplicate_story,
    compare_story_fingerprints,
    is_recurring_daily_news,
)
from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope
from shared.infra.paths import resolve_data_file

_YT_ID_RE = re.compile(r"(?:shorts/|v=|youtu\.be/)([A-Za-z0-9_-]{6,})")
_REPURPOSE_CACHE_LOCK = threading.Lock()
_REPURPOSE_CACHE: dict[tuple[Any, ...], tuple[int, list[dict[str, Any]]]] = {}
_REPURPOSE_CACHE_MAX_ENTRIES = 8


def _file_stat_sig(path: str | None) -> tuple[str, int, int]:
    resolved = str(path or "").strip()
    if not resolved:
        return ("", 0, 0)
    try:
        st = os.stat(resolved)
        return (resolved, st.st_mtime_ns, st.st_size)
    except OSError:
        return (resolved, 0, 0)


def _compute_repurpose_base_scan(
    *,
    routing_pool: list[str],
    use_ai: bool,
    strict_niche_only: bool,
    rows: list[dict[str, Any]],
    ledger_idx: dict[str, dict[str, Any]],
    resolved_story_store: str,
    now: datetime | None,
) -> tuple[int, list[dict[str, Any]]]:
    """Đánh giá đầy đủ toàn bộ lịch sử YouTube cũ theo `routing_pool` (để lọc nhanh & tái dùng cache)."""
    routing_canonical = {c.lower(): c for c in routing_pool}
    story_by_channel: dict[str, list[dict[str, Any]]] = {}
    if resolved_story_store:
        for fp_item in _load_story_store(store_path=resolved_story_store):
            ex_ch = str(fp_item.get("channel_id") or "").strip().lstrip("@").lower()
            if ex_ch:
                story_by_channel.setdefault(ex_ch, []).append(fp_item)
    story_index_by_channel: dict[str, StoryChannelIndex] = {}

    blocked_channels_by_vid: dict[str, set[str]] = {}
    for row in rows:
        st = str(row.get("status") or "").strip().lower()
        if st == "failed":
            continue
        rvid = str(row.get("video_id") or "").strip()
        rch = str(row.get("target_channel") or "").strip().lstrip("@").lower()
        if rvid and rch:
            blocked_channels_by_vid.setdefault(rvid, set()).add(rch)

    by_vid: dict[str, dict[str, Any]] = {}
    for row in rows:
        if str(row.get("status") or "").strip().lower() != "done":
            continue
        vid = str(row.get("video_id") or "").strip()
        if not vid:
            continue
        sid = str(row.get("source_id") or "").strip()
        ch = str(row.get("target_channel") or "").strip().lstrip("@")
        entry = by_vid.get(vid)
        if entry is None:
            entry = {
                "video_id": vid,
                "url": str(row.get("url") or f"https://www.youtube.com/shorts/{vid}"),
                "source_id": sid,
                "source_name": str(row.get("source_name") or "").strip(),
                "orig_title": str(row.get("title") or "").strip(),
                "upload_date": str(row.get("upload_date") or "").strip(),
                "duration": float(row.get("duration") or 0),
                "thumbnail": str(row.get("thumbnail") or "").strip(),
                "done_channels": [],
                "done_channels_lower": set(),
                "blocked_channels_lower": set(blocked_channels_by_vid.get(vid, set())),
                "latest_processed_at": str(row.get("processed_at") or "").strip(),
            }
            by_vid[vid] = entry
        if ch and ch.lower() not in entry["done_channels_lower"]:
            entry["done_channels"].append(ch)
            entry["done_channels_lower"].add(ch.lower())
            entry["blocked_channels_lower"].add(ch.lower())
        ts = str(row.get("processed_at") or "").strip()
        if ts and ts > entry["latest_processed_at"]:
            entry["latest_processed_at"] = ts

    ref_now = now or datetime.now(VN_TZ)
    now_epoch = ref_now.timestamp()
    recurring_cutoff = now_epoch - RECURRING_DAILY_RETENTION_SECONDS
    all_candidates: list[dict[str, Any]] = []

    for vid, entry in by_vid.items():
        lg = ledger_idx.get(vid, {})
        for lg_ch in lg.get("channels") or ():
            entry["blocked_channels_lower"].add(lg_ch)
            if lg_ch not in entry["done_channels_lower"]:
                entry["done_channels_lower"].add(lg_ch)
                entry["done_channels"].append(lg_ch)

        if not entry["done_channels_lower"]:
            continue

        vi_title = str(lg.get("title_tiktok") or "").strip()
        vi_hook = str(lg.get("hook") or "").strip()
        vi_script = str(lg.get("script_voice") or "").strip()
        combined_title = " | ".join(x for x in (vi_title, vi_hook, entry["orig_title"]) if x)
        if not combined_title:
            continue

        decision = route_vnego_video(
            title=combined_title,
            description=vi_script,
            transcript="",
            enabled_channels=routing_pool,
            use_ai=use_ai,
        )
        if decision.get("should_skip") or not decision.get("channel_id"):
            continue

        best_ch_raw = str(decision["channel_id"]).strip().lstrip("@")
        best_ch_lower = best_ch_raw.lower()
        if best_ch_lower not in routing_canonical:
            continue
        if best_ch_lower in entry["blocked_channels_lower"]:
            continue

        chosen_canonical = routing_canonical[best_ch_lower]
        reason = str(decision.get("reason") or "").strip()
        method = str(decision.get("method") or "").strip().lower()
        is_default_fallback = (method == "default") or ("mặc định" in reason.lower())
        if strict_niche_only and is_default_fallback:
            continue

        # Chống trùng nội dung trên CÙNG kênh đích (kể cả bài đã đăng trước đó từ TikTok/FB/VNE-GO/Báo)
        ch_fps = story_by_channel.get(best_ch_lower)
        if ch_fps:
            ch_idx = story_index_by_channel.get(best_ch_lower)
            if ch_idx is None:
                ch_idx = StoryChannelIndex(ch_fps)
                story_index_by_channel[best_ch_lower] = ch_idx
            cand_title = vi_title or entry["orig_title"]
            cand_body = f"{vi_hook} {vi_script}".strip()
            cand_fp = build_story_fingerprint(
                title=cand_title,
                body=cand_body,
                url=entry["url"],
                channel_id=chosen_canonical,
            )
            recurring_daily = is_recurring_daily_news(cand_title, cand_body)
            if ch_idx.find_duplicate(
                cand_fp,
                recurring_daily=recurring_daily,
                recurring_cutoff=recurring_cutoff,
            ) is not None:
                continue

        scope = evaluate_domestic_life_scope(
            channel_id=chosen_canonical,
            title=vi_title or entry["orig_title"],
            description=vi_hook or vi_script,
            url=entry["url"],
            source_type="youtube",
            stage="pre_download",
        )
        if (not scope.passed) and (
            scope.decision == "REJECT" or scope.primary_category != "insufficient_evidence"
        ):
            continue

        conf = round(float(decision.get("confidence") or 0.0), 2)
        all_candidates.append(
            {
                "video_id": vid,
                "url": entry["url"],
                "source_id": entry["source_id"],
                "source_name": entry["source_name"],
                "title_vi": vi_title or vi_hook or entry["orig_title"],
                "orig_title": entry["orig_title"],
                "hook_vi": vi_hook,
                "upload_date": entry["upload_date"],
                "duration": entry["duration"],
                "thumbnail": entry["thumbnail"],
                "from_channels": list(entry["done_channels"]),
                "target_channel": chosen_canonical,
                "confidence": conf,
                "method": method or "rule_scored",
                "is_default_fallback": is_default_fallback,
                "reason": reason,
                "last_processed_at": entry["latest_processed_at"],
                "_age_ref_ts": entry["latest_processed_at"] or str(lg.get("created_at") or "").strip(),
            }
        )

    return len(by_vid), all_candidates


VALID_REPURPOSE_EDIT_MODES = {
    "intro_frame_body_clean_ai_voice",
    "full_ai_voiceover",
    "hook_then_original",
    "edit_title_script",
}


def _extract_video_id(url: Any) -> str:
    m = _YT_ID_RE.search(str(url or ""))
    return m.group(1) if m else ""


def _parse_iso_age_days(iso_ts: str | None, *, now: datetime | None = None) -> float | None:
    raw = str(iso_ts or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        ref = now or datetime.now(VN_TZ)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=VN_TZ)
        delta_sec = max(0.0, (ref - dt).total_seconds())
        return round(delta_sec / 86400.0, 1)
    except Exception:
        return None


def load_youtube_ledger_index(ledger_path: str | None = None) -> dict[str, dict[str, Any]]:
    """Index Vietnamese titles/hooks/scripts and ALL published channels by YouTube video_id.

    Scans every ledger row whose `source_url` references a YouTube video (including Telegram/other
    manual runs) so no channel can ever receive a duplicate of a YouTube video it already published.
    """
    resolved = ledger_path or str(
        resolve_data_file("logs", "production_ledger.jsonl", project_root=PROJECT_ROOT)
    )
    index: dict[str, dict[str, Any]] = {}
    if not os.path.isfile(resolved):
        return index
    try:
        with open(resolved, "r", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                if "youtu" not in line and '"youtube"' not in line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                vid = _extract_video_id(obj.get("source_url"))
                if not vid:
                    continue
                rec = index.setdefault(
                    vid,
                    {
                        "title_tiktok": "",
                        "hook": "",
                        "script_voice": "",
                        "channels": set(),
                        "created_at": "",
                    },
                )
                if obj.get("title_tiktok"):
                    rec["title_tiktok"] = str(obj["title_tiktok"]).strip()
                if obj.get("hook"):
                    rec["hook"] = str(obj["hook"]).strip()
                if obj.get("script_voice"):
                    rec["script_voice"] = str(obj["script_voice"]).strip()
                if obj.get("created_at"):
                    rec["created_at"] = str(obj["created_at"]).strip()
                ch = str(obj.get("channel_id") or "").strip().lstrip("@")
                if ch:
                    rec["channels"].add(ch.lower())
    except OSError:
        pass
    return index


def plan_youtube_repurpose_candidates(
    *,
    target_channels: list[str] | None = None,
    all_routing_channels: list[str] | None = None,
    source_ids: list[str] | None = None,
    min_age_days: int = 0,
    strict_niche_only: bool = True,
    limit: int = 50,
    video_ids: list[str] | None = None,
    use_ai: bool = False,
    force_refresh: bool = False,
    owner_username: str = "admin",
    is_admin: bool = True,
    history: list[dict[str, Any]] | None = None,
    ledger_path: str | None = None,
    story_store_path: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Scan previously done YouTube Shorts and pick niche-matched candidates for other channels.

    Guarantees:
    - Routes each video across ALL active channels first so off-niche videos are never
      forced into a filtered `target_channels` subset.
    - Never proposes a video for a channel that has ALREADY published or matched that `video_id`,
      OR already published the same story/event from ANY source (TikTok/Facebook/VNE-GO/Article/YT).
    - When `strict_niche_only=True` (default), requires an explicit niche/topic match
      (`method != "default"`, excluding default fallback dumps to `Adsupnews`).
    - Enforces P0 Domestic Life Scope Gate before proposing any candidate.
    """
    accessible = resolve_available_channels_for_youtube(
        owner_username=owner_username,
        is_admin=is_admin,
    )
    routing_pool = [
        str(c).strip().lstrip("@")
        for c in (all_routing_channels if all_routing_channels is not None else accessible)
        if str(c).strip()
    ]
    requested_targets = [
        str(c).strip().lstrip("@")
        for c in (target_channels or [])
        if str(c).strip()
    ]
    effective_targets = requested_targets if requested_targets else list(routing_pool)
    target_lowers = {c.lower() for c in effective_targets}
    target_canonical = {c.lower(): c for c in effective_targets}

    if not routing_pool or not effective_targets:
        return {
            "total_scanned": 0,
            "total_candidates": 0,
            "by_target": {},
            "items": [],
        }

    allowed_sids = {str(s).strip() for s in (source_ids or []) if str(s).strip()}
    allowed_vids = {str(v).strip() for v in (video_ids or []) if str(v).strip()}
    min_age = max(0, int(min_age_days or 0))
    max_items = max(1, min(300, int(limit or 50)))

    resolved_ledger_path = ledger_path or str(
        resolve_data_file("logs", "production_ledger.jsonl", project_root=PROJECT_ROOT)
    )
    resolved_story_store = story_store_path if story_store_path is not None else DEFAULT_STORY_STORE_PATH
    use_cache = (
        history is None
        and ledger_path is None
        and story_store_path is None
        and now is None
        and not allowed_sids
        and not allowed_vids
    )

    if use_cache:
        cache_key = (
            _file_stat_sig(_yt_cfg.HISTORY_PATH),
            _file_stat_sig(resolved_ledger_path),
            _file_stat_sig(resolved_story_store),
            tuple(routing_pool),
            bool(use_ai),
            bool(strict_niche_only),
        )
        with _REPURPOSE_CACHE_LOCK:
            cached = None if force_refresh else _REPURPOSE_CACHE.get(cache_key)
            if cached is not None:
                total_scanned, base_candidates = cached
            else:
                if force_refresh:
                    _REPURPOSE_CACHE.clear()
                rows = load_youtube_history()
                ledger_idx = load_youtube_ledger_index(ledger_path=resolved_ledger_path)
                total_scanned, base_candidates = _compute_repurpose_base_scan(
                    routing_pool=routing_pool,
                    use_ai=use_ai,
                    strict_niche_only=strict_niche_only,
                    rows=rows,
                    ledger_idx=ledger_idx,
                    resolved_story_store=resolved_story_store,
                    now=None,
                )
                if len(_REPURPOSE_CACHE) >= _REPURPOSE_CACHE_MAX_ENTRIES:
                    _REPURPOSE_CACHE.clear()
                _REPURPOSE_CACHE[cache_key] = (total_scanned, base_candidates)
    else:
        rows = history if history is not None else load_youtube_history()
        if allowed_sids or allowed_vids:
            rows = [
                r
                for r in rows
                if (not allowed_vids or str(r.get("video_id") or "").strip() in allowed_vids)
                and (not allowed_sids or str(r.get("source_id") or "").strip() in allowed_sids)
            ]
        ledger_idx = load_youtube_ledger_index(ledger_path=resolved_ledger_path)
        total_scanned, base_candidates = _compute_repurpose_base_scan(
            routing_pool=routing_pool,
            use_ai=use_ai,
            strict_niche_only=strict_niche_only,
            rows=rows,
            ledger_idx=ledger_idx,
            resolved_story_store=resolved_story_store,
            now=now,
        )

    candidates: list[dict[str, Any]] = []
    by_target: dict[str, int] = {}
    ref_now = now or datetime.now(VN_TZ)

    for rec in base_candidates:
        best_ch_lower = str(rec["target_channel"]).strip().lstrip("@").lower()
        if best_ch_lower not in target_lowers:
            continue
        if strict_niche_only and rec["is_default_fallback"]:
            continue
        if allowed_vids and rec["video_id"] not in allowed_vids:
            continue
        if allowed_sids and rec["source_id"] not in allowed_sids:
            continue

        age_days = _parse_iso_age_days(rec.get("_age_ref_ts"), now=ref_now)
        if min_age > 0 and (age_days is None or age_days < min_age):
            continue

        chosen_canonical = target_canonical[best_ch_lower]
        by_target[chosen_canonical] = by_target.get(chosen_canonical, 0) + 1
        item_copy = {k: v for k, v in rec.items() if k != "_age_ref_ts"}
        item_copy["target_channel"] = chosen_canonical
        item_copy["from_channels"] = list(rec["from_channels"])
        item_copy["age_days"] = age_days
        candidates.append(item_copy)

    candidates.sort(
        key=lambda x: (
            0 if not x["is_default_fallback"] else 1,
            -float(x["confidence"] or 0.0),
            -(float(x["age_days"]) if x["age_days"] is not None else -1.0),
        )
    )

    return {
        "total_scanned": total_scanned,
        "total_candidates": len(candidates),
        "by_target": by_target,
        "items": candidates[:max_items],
    }


def _check_sheet_duplicate_for_channel(video_url: str, target_channel: str) -> int | None:
    """Kiểm tra trực tiếp Google Sheet tab 'tổng' xem `(video_url, target_channel)` đã có dòng chưa.

    Trả về:
    - `> 0`: số dòng đã tồn tại trên Sheet (chắc chắn trùng → PHẢI bỏ qua).
    - `0`: chắc chắn chưa có trên Sheet.
    - `None`: không kết nối/xác minh được Sheet lúc pre-check (sẽ vẫn được `save_idempotent_to_sheet` chặn lúc ghi).
    """
    try:
        from apps.creator_facebook.facebook_pipeline.config import read_env
        from shared.adapters.google_sheets.client import DEFAULT_SHEET_URL
        from shared.services.sheet_api import find_saved_script_row

        sheet_url = read_env("GOOGLE_SHEET_URL", read_env("SHEET_URL", DEFAULT_SHEET_URL))
        if not sheet_url:
            return 0
        row = find_saved_script_row(sheet_url, video_url, target_channel)
        return int(row) if isinstance(row, int) else None
    except Exception:
        return None


def _record_duplicate_for_channel(
    *,
    sid: str,
    sname: str,
    item: dict[str, Any],
    target_ch: str,
    from_channels: list[str],
    note: str,
) -> None:
    record_youtube_history(
        {
            "source_id": sid,
            "source_name": sname,
            "video_id": item["video_id"],
            "url": item["url"],
            "title": item["title"],
            "upload_date": item.get("upload_date", ""),
            "duration": item.get("duration", 0),
            "thumbnail": item.get("thumbnail", ""),
            "target_channel": target_ch,
            "repurposed_from": list(from_channels),
            "status": "duplicate",
            "note": note,
        }
    )


def run_youtube_repurpose(
    *,
    target_channels: list[str] | None = None,
    source_ids: list[str] | None = None,
    min_age_days: int = 0,
    strict_niche_only: bool = True,
    limit: int = 10,
    edit_mode: str = "intro_frame_body_clean_ai_voice",
    video_ids: list[str] | None = None,
    owner_username: str | None = None,
) -> dict[str, Any]:
    """Re-render and publish previously processed YouTube Shorts onto a better-fit niche channel."""
    from apps.creator_facebook.fb_pipeline import FBNewsPipeline
    from apps.creator_youtube.youtube_pipeline import (
        _build_channel_source_dict,
        resolve_auto_route_channel,
    )
    from shared.modules.whisper_transcriber import extract_transcript_from_media

    owner = str(owner_username or "admin").strip() or "admin"
    is_admin = owner.lower() == "admin"
    chosen_edit_mode = (
        edit_mode if edit_mode in VALID_REPURPOSE_EDIT_MODES else "intro_frame_body_clean_ai_voice"
    )
    goal = max(1, min(200, int(limit or 10)))

    print("=" * 70, flush=True)
    print(
        f"🔀 [YOUTUBE ĐẢO KÊNH ĐÚNG NGÁCH] BẮT ĐẦU ({datetime.now(VN_TZ).strftime('%H:%M %d/%m/%Y')})",
        flush=True,
    )
    print(
        f"   🎯 Kênh đích: {', '.join(target_channels) if target_channels else 'Tất cả kênh'} | "
        f"Mục tiêu: {goal} bài | Cách cũ >= {min_age_days} ngày | "
        f"Lọc ngách chặt: {'BẬT' if strict_niche_only else 'TẮT'} | Edit: {chosen_edit_mode}",
        flush=True,
    )

    plan = plan_youtube_repurpose_candidates(
        target_channels=target_channels,
        source_ids=source_ids,
        min_age_days=min_age_days,
        strict_niche_only=strict_niche_only,
        limit=max(goal * 3, 50),
        video_ids=video_ids,
        owner_username=owner,
        is_admin=is_admin,
    )
    items = plan["items"]
    print(
        f"   📦 Đã quét {plan['total_scanned']} video cũ → tìm thấy {plan['total_candidates']} bài "
        f"khớp ngách sang kênh khác.",
        flush=True,
    )

    stats: dict[str, Any] = {
        "scanned": plan["total_scanned"],
        "found": plan["total_candidates"],
        "processed": 0,
        "success": 0,
        "skipped": 0,
        "failed": 0,
    }
    if not items:
        print("   ℹ️ Không có video YouTube cũ nào thỏa điều kiện đảo kênh.", flush=True)
        return stats

    sources_by_id = {str(s.get("id") or ""): s for s in load_youtube_sources()}
    all_routing_channels = resolve_available_channels_for_youtube(
        owner_username=owner, is_admin=is_admin
    )
    fb_engine = FBNewsPipeline()
    dl_dir = os.path.join(TEMP_DIR, "downloads", f"repurpose_{os.getpid()}")
    os.makedirs(dl_dir, exist_ok=True)

    try:
        for cand in items:
            if stats["success"] >= goal:
                break
            vid = cand["video_id"]
            target_ch = cand["target_channel"]
            sid = cand["source_id"] or f"repurpose_{target_ch}"
            sname = cand["source_name"] or "YouTube"
            from_txt = ", ".join(f"@{c}" for c in cand["from_channels"])

            # Claim per-(video_id, target_channel) slot using broadcast lease semantics
            claim_status, claimed_chs, _ = claim_youtube_processing_slot(
                source_id=sid,
                video_id=vid,
                target_channels=[target_ch],
                distribution_mode="broadcast",
                cursor=0,
                use_global_counts=True,
            )
            if claim_status != "claimed" or not claimed_chs:
                stats["skipped"] += 1
                continue

            try:
                item = {
                    "video_id": vid,
                    "url": cand["url"],
                    "title": cand["title_vi"] or cand["orig_title"],
                    "description": cand["hook_vi"] or "",
                    "upload_date": cand["upload_date"],
                    "duration": cand["duration"],
                    "thumbnail": cand["thumbnail"],
                }

                # Hàng rào cứng #1: Kiểm tra lại lịch sử + production_ledger trên đúng kênh đích
                if is_youtube_video_processed(vid, target_ch, distribution_mode="broadcast"):
                    stats["skipped"] += 1
                    print(
                        f"      ⏭️ [Chống trùng kênh] [{vid}] đã có trong lịch sử/ledger của @{target_ch} → Bỏ qua tuyệt đối!",
                        flush=True,
                    )
                    continue

                # Hàng rào cứng #2: Kiểm tra trùng sự kiện/URL trên đúng kênh đích (kể cả từ FB/TikTok/VNE-GO/Báo)
                pre_story_dup = check_duplicate_story(
                    title=item["title"],
                    body=item["description"],
                    url=item["url"],
                    channel_id=target_ch,
                    scope="channel",
                    use_semantic=False,
                )
                if pre_story_dup.is_duplicate:
                    stats["skipped"] += 1
                    print(
                        f"      ⏭️ [Chống trùng sự kiện · @{target_ch}] [{vid}] trùng bài đã đăng "
                        f"({pre_story_dup.reason}: {pre_story_dup.matched_url}) → Bỏ qua tuyệt đối!",
                        flush=True,
                    )
                    _record_duplicate_for_channel(
                        sid=sid,
                        sname=sname,
                        item=item,
                        target_ch=target_ch,
                        from_channels=cand["from_channels"],
                        note=f"Trùng nội dung trên @{target_ch}: {pre_story_dup.reason}",
                    )
                    continue

                # Hàng rào cứng #3: Đối chiếu trực tiếp Google Sheet tab 'tổng' trước khi tải/dựng
                existing_sheet_row = _check_sheet_duplicate_for_channel(item["url"], target_ch)
                if isinstance(existing_sheet_row, int) and existing_sheet_row > 0:
                    stats["skipped"] += 1
                    print(
                        f"      ⏭️ [Chống trùng Google Sheet] [{vid}] đã tồn tại dòng #{existing_sheet_row} "
                        f"cho kênh @{target_ch} → Bỏ qua tuyệt đối (không tải/không dựng lại)!",
                        flush=True,
                    )
                    _record_duplicate_for_channel(
                        sid=sid,
                        sname=sname,
                        item=item,
                        target_ch=target_ch,
                        from_channels=cand["from_channels"],
                        note=f"Đã tồn tại trên Google Sheet dòng #{existing_sheet_row} cho @{target_ch}",
                    )
                    continue

                print(
                    f"\n   ▶️ [{stats['success'] + 1}/{goal}] [{vid}] {cand['title_vi'][:72]}"
                    f"\n      ↳ Đảo từ ({from_txt}) → @{target_ch} ({cand['reason']})",
                    flush=True,
                )
                dl = download_youtube_short(item, dl_dir)
                if not dl:
                    stats["failed"] += 1
                    print(f"      ❌ [{vid}] Không tải lại được video từ YouTube.", flush=True)
                    continue

                print("      🎙️ Bóc tách lời thoại Whisper...", flush=True)
                shared_transcript = (
                    extract_transcript_from_media(dl["path"], model_name="base", language="vi") or ""
                )

                post_scope = evaluate_domestic_life_scope(
                    channel_id=target_ch,
                    title=item["title"],
                    description=item["description"],
                    transcript=shared_transcript,
                    url=item["url"],
                    source_type="youtube",
                    stage="pre_render",
                )
                if not post_scope.passed:
                    stats["skipped"] += 1
                    print(
                        f"      ⛔ [{vid}] P0 Phạm vi đời sống sau Whisper ({post_scope.decision}): {post_scope.reason}",
                        flush=True,
                    )
                    continue

                # Post-Whisper A02 niche confirmation against full routing pool
                if shared_transcript.strip():
                    recheck_ch, recheck_reason, recheck_skip = resolve_auto_route_channel(
                        {**item, "description": f"{item['description']}\n{shared_transcript}".strip()},
                        all_routing_channels,
                        use_ai=False,
                    )
                    if recheck_skip or (
                        recheck_ch
                        and recheck_ch.lower() != target_ch.lower()
                        and "mặc định" not in recheck_reason.lower()
                    ):
                        stats["skipped"] += 1
                        print(
                            f"      ⏭️ [{vid}] Bỏ qua sau Whisper: nội dung thực khớp @{recheck_ch or 'skip'} "
                            f"thay vì @{target_ch} ({recheck_reason})",
                            flush=True,
                        )
                        continue

                base_src = dict(sources_by_id.get(sid) or {})
                base_src.update(
                    {
                        "id": sid,
                        "name": sname,
                        "edit_mode": chosen_edit_mode,
                        # Force AI scriptwriter to also confirm topic_fit=true for the target channel!
                        "skip_topic_filter": False,
                    }
                )
                source_dict = _build_channel_source_dict(target_ch, base_src, item)
                video_payload = {
                    "video_id": vid,
                    "url": item["url"],
                    "caption": f"{item['title']}\n{item['description']}".strip(),
                    "pre_downloaded": dl,
                    "pre_transcript": shared_transcript,
                    "source_platform": "youtube",
                    "allow_cross_channel_broadcast": True,
                    "_caller_owns_download": True,
                }
                captured: dict[str, Any] = {}

                def _on_success(drive_link: str, final_path: str, sheet_row: Any) -> None:
                    captured["drive_link"] = drive_link
                    captured["final_path"] = final_path
                    captured["sheet_row"] = sheet_row

                stats["processed"] += 1
                print(
                    f"      🎬 Đang dựng mới ({chosen_edit_mode}) cho kênh @{target_ch}...",
                    flush=True,
                )
                res = fb_engine._process_one_video(
                    video=video_payload,
                    source=source_dict,
                    on_success=_on_success,
                )
                if res is True or res == "done":
                    stats["success"] += 1
                    record_youtube_history(
                        {
                            "source_id": sid,
                            "source_name": sname,
                            "video_id": vid,
                            "url": item["url"],
                            "title": item["title"],
                            "upload_date": item["upload_date"],
                            "duration": item["duration"],
                            "thumbnail": item["thumbnail"],
                            "target_channel": target_ch,
                            "repurposed_from": cand["from_channels"],
                            "status": "done",
                            "drive_link": captured.get("drive_link", ""),
                            "sheet_row": captured.get("sheet_row"),
                            "note": f"Đảo đúng ngách từ {from_txt} ({cand['reason']})",
                        }
                    )
                    print(
                        f"      ✅ [ĐẢO KÊNH XONG · {from_txt} → @{target_ch}] "
                        f"Sheet #{captured.get('sheet_row')} | {captured.get('drive_link')}",
                        flush=True,
                    )
                elif res in ("duplicate", "skip"):
                    stats["skipped"] += 1
                    if res == "duplicate":
                        _record_duplicate_for_channel(
                            sid=sid,
                            sname=sname,
                            item=item,
                            target_ch=target_ch,
                            from_channels=cand["from_channels"],
                            note=f"Bị chặn trùng trên @{target_ch} trong lúc kiểm tra hình ảnh/nội dung",
                        )
                    print(f"      ⏭️ [{vid}] Bỏ qua cho @{target_ch} ({res}).", flush=True)
                else:
                    stats["failed"] += 1
                    print(f"      ❌ [{vid}] Lỗi dựng cho @{target_ch} ({res}).", flush=True)
            finally:
                release_youtube_processing_slot(
                    video_id=vid,
                    channels=claimed_chs,
                    distribution_mode="broadcast",
                )
                cleanup_youtube_download_artifacts(dl_dir, vid)
    finally:
        try:
            if os.path.isdir(dl_dir) and not os.listdir(dl_dir):
                os.rmdir(dl_dir)
        except OSError:
            pass

    print("\n" + "=" * 70, flush=True)
    print(
        f"🏁 [YOUTUBE ĐẢO KÊNH] HOÀN TẤT | Tìm thấy: {stats['found']} | "
        f"Thành công: {stats['success']} | Bỏ qua: {stats['skipped']} | Lỗi: {stats['failed']}",
        flush=True,
    )
    print("=" * 70, flush=True)
    return stats
