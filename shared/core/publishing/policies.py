"""Pure domain policies for channel-to-sheet routing and sheet row payload mapping."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Mapping

from shared.core.channels.hashtags import apply_channel_hashtags

DEFAULT_FACEBOOK_SHEET = "facebook"
DEFAULT_GENERAL_SHEET = "tổng"


def resolve_target_sheet_name(channel_id: str) -> str:
    """Resolve the Google Sheet tab name for a channel (unified on ``tổng`` for all channels)."""
    _ = channel_id
    return DEFAULT_GENERAL_SHEET


def build_facebook_sheet_payload(
    ai_result: Mapping[str, Any],
    *,
    video_url: str,
    source_name: str = "",
    id_tiktok: str = "",
    finished_time: str | None = None,
) -> dict[str, Any]:
    hook_text = ai_result.get("hook", "")
    final_title_tiktok = apply_channel_hashtags(
        str(ai_result.get("title_tiktok", "") or ""),
        str(id_tiktok or ""),
        fallback_title=str(hook_text or ""),
    )
    return {
        "action": "save_facebook",
        "sheet_name": DEFAULT_FACEBOOK_SHEET,
        "link": video_url,
        "hook": hook_text,
        "script_voice": ai_result.get("script_voice", ""),
        "have_frame": "Có frame" if ai_result.get("have_frame", False) else "Không frame",
        "scenes": json.dumps(ai_result.get("scenes", []), ensure_ascii=False),
        "source_name": source_name,
        "title_tiktok": final_title_tiktok,
        "finished_time": finished_time or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "id_tiktok": id_tiktok,
        "quality_score": ai_result.get("quality_score", ""),
        "skip_reason": ai_result.get("skip_reason", ""),
        "pipeline_status": "uploaded",
        "pipeline_stage": "uploaded",
    }


def build_article_sheet_payload(
    ai_result: Mapping[str, Any],
    *,
    article_url: str,
    id_tiktok: str,
    sheet_name: str | None = None,
) -> dict[str, Any]:
    target_sheet = sheet_name or resolve_target_sheet_name(id_tiktok)
    hook_text = ai_result.get("hook", "")
    final_title_tiktok = apply_channel_hashtags(
        str(ai_result.get("title_tiktok", "") or ""),
        str(id_tiktok or ""),
        fallback_title=str(hook_text or ""),
    )
    return {
        "action": "save",
        "sheet_name": target_sheet,
        "link": article_url,
        "title": hook_text,
        "script": ai_result.get("script_voice", ""),
        "combined_hints": json.dumps(ai_result.get("scenes", []), ensure_ascii=False),
        "original_video": "Bài Báo",
        "title_tiktok": final_title_tiktok,
        "tiktok_id": id_tiktok,
        "quality_score": ai_result.get("quality_score", ""),
        "skip_reason": ai_result.get("skip_reason", ""),
        "pipeline_status": "uploaded",
        "pipeline_stage": "uploaded",
    }
