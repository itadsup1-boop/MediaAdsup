"""Per-channel edit mode customization & custom preset resolver shared by Hub API and FFmpeg renderers.

Reads `edit_mode_overrides` and `custom_edit_modes` from `assets/channels/<channel_id>/config.json`
and resolves the effective render settings (layer toggles, audio mode, BGM, delogo, voice speed,
and per-mode text/subtitle layout) while remaining 100% backwards-compatible with existing channels
that have no overrides configured.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

TEXT_AND_SUB_KEYS: tuple[str, ...] = (
    "text_y1",
    "text_y2",
    "text_y_content",
    "text_w",
    "text_x",
    "text_size",
    "text_color",
    "text_stroke",
    "text_stroke_color",
    "text_align",
    "text_font",
    "text_position_mode",
    "sub_margin_v",
    "sub_margin_l",
    "sub_margin_r",
    "sub_font_size",
    "sub_color",
    "sub_highlight_color",
    "sub_stroke",
    "sub_stroke_color",
    "sub_align",
)

LAYER_OVERRIDE_KEYS: tuple[str, ...] = (
    "intro_frame_enabled",
    "intro_title_enabled",
    "intro_audio",
    "body_frame_enabled",
    "body_title_enabled",
    "body_subtitle_enabled",
    "body_logo_enabled",
    "body_audio",
    "bgm_enabled",
    "delogo_enabled",
    "voice_speed",
)

BUILTIN_EDIT_MODE_DEFAULTS: dict[str, dict[str, Any]] = {
    "full_ai_voiceover": {
        "intro_frame_enabled": True,
        "intro_title_enabled": True,
        "intro_audio": "voice_ai",
        "body_frame_enabled": True,
        "body_title_enabled": True,
        "body_subtitle_enabled": False,
        "body_logo_enabled": True,
        "body_audio": "voice_ai",
        "bgm_enabled": True,
        "delogo_enabled": True,
        "voice_speed": 1.03,
    },
    "hook_then_original": {
        "intro_frame_enabled": True,
        "intro_title_enabled": True,
        "intro_audio": "voice_ai",
        "body_frame_enabled": False,
        "body_title_enabled": False,
        "body_subtitle_enabled": False,
        "body_logo_enabled": False,
        "body_audio": "original",
        "bgm_enabled": False,
        "delogo_enabled": True,
        "voice_speed": 1.03,
    },
    "intro_frame_body_clean_ai_voice": {
        "intro_frame_enabled": True,
        "intro_title_enabled": True,
        "intro_audio": "voice_ai",
        "body_frame_enabled": False,
        "body_title_enabled": False,
        "body_subtitle_enabled": False,
        "body_logo_enabled": True,
        "body_audio": "voice_ai",
        "bgm_enabled": True,
        "delogo_enabled": True,
        "voice_speed": 1.03,
    },
    "article_news": {
        "intro_frame_enabled": True,
        "intro_title_enabled": True,
        "intro_audio": "voice_ai",
        "body_frame_enabled": True,
        "body_title_enabled": False,
        "body_subtitle_enabled": True,
        "body_logo_enabled": True,
        "body_audio": "voice_ai",
        "bgm_enabled": True,
        "delogo_enabled": False,
        "voice_speed": 1.03,
    },
    "edit_title_script": {
        "intro_frame_enabled": True,
        "intro_title_enabled": True,
        "intro_audio": "voice_ai",
        "body_frame_enabled": True,
        "body_title_enabled": False,
        "body_subtitle_enabled": True,
        "body_logo_enabled": False,
        "body_audio": "voice_ai",
        "bgm_enabled": True,
        "delogo_enabled": True,
        "voice_speed": 1.03,
    },
    "edit_title_only": {
        "intro_frame_enabled": True,
        "intro_title_enabled": True,
        "intro_audio": "voice_ai",
        "body_frame_enabled": False,
        "body_title_enabled": False,
        "body_subtitle_enabled": False,
        "body_logo_enabled": False,
        "body_audio": "original",
        "bgm_enabled": False,
        "delogo_enabled": False,
        "voice_speed": 1.03,
    },
    "keep_all": {
        "intro_frame_enabled": False,
        "intro_title_enabled": False,
        "intro_audio": "original",
        "body_frame_enabled": False,
        "body_title_enabled": False,
        "body_subtitle_enabled": False,
        "body_logo_enabled": False,
        "body_audio": "original",
        "bgm_enabled": False,
        "delogo_enabled": False,
        "voice_speed": 1.0,
    },
}


def load_channel_config_raw(
    channel_id: str,
    *,
    project_root: str = PROJECT_ROOT,
) -> dict[str, Any]:
    clean_id = str(channel_id or "").strip().lstrip("@")
    if not clean_id:
        return {}
    path = os.path.join(project_root, "assets", "channels", clean_id, "config.json")
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            loaded = json.load(fh)
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _sanitize_voice_speed(value: Any, fallback: float = 1.03) -> float:
    try:
        num = float(value)
        if 0.8 <= num <= 1.35:
            return round(num, 2)
    except (TypeError, ValueError):
        pass
    return fallback


def resolve_effective_edit_mode(
    channel_id: str,
    requested_mode: str = "",
    *,
    raw_config: dict[str, Any] | None = None,
    project_root: str = PROJECT_ROOT,
) -> dict[str, Any]:
    """Resolve effective edit mode knobs & typography for `(channel_id, requested_mode)`.

    Priority:
    1. Built-in defaults for `base_mode`
    2. Channel-level flat `text_*` / `sub_*` / `voice_speed` settings
    3. Custom mode's `overrides` (if `mode_id` refers to a custom preset in `custom_edit_modes`)
    4. Mode-specific entry in `edit_mode_overrides[mode_id]`
    """
    cfg = raw_config if isinstance(raw_config, dict) else load_channel_config_raw(
        channel_id, project_root=project_root
    )
    custom_modes = cfg.get("custom_edit_modes")
    custom_list = custom_modes if isinstance(custom_modes, list) else []
    overrides_map = cfg.get("edit_mode_overrides")
    overrides_dict = overrides_map if isinstance(overrides_map, dict) else {}

    default_mode = str(cfg.get("default_edit_mode") or "").strip()
    mode_id = str(requested_mode or "").strip() or default_mode or "full_ai_voiceover"

    # Match custom mode if present
    custom_entry = next(
        (
            item
            for item in custom_list
            if isinstance(item, dict) and str(item.get("id") or "").strip() == mode_id
        ),
        None,
    )

    if custom_entry is not None:
        base_mode = str(custom_entry.get("base_mode") or "full_ai_voiceover").strip()
        if base_mode not in BUILTIN_EDIT_MODE_DEFAULTS:
            base_mode = "full_ai_voiceover"
        is_custom = True
        custom_name = str(custom_entry.get("name") or mode_id).strip()
        custom_overrides = (
            custom_entry.get("overrides")
            if isinstance(custom_entry.get("overrides"), dict)
            else {}
        )
    else:
        base_mode = mode_id if mode_id in BUILTIN_EDIT_MODE_DEFAULTS else "full_ai_voiceover"
        mode_id = base_mode
        is_custom = False
        custom_name = ""
        custom_overrides = {}

    mode_overrides = overrides_dict.get(mode_id)
    if not isinstance(mode_overrides, dict):
        mode_overrides = {}

    # Combine defaults + flat channel text/sub settings
    resolved: dict[str, Any] = dict(BUILTIN_EDIT_MODE_DEFAULTS[base_mode])
    if cfg.get("voice_speed") is not None:
        resolved["voice_speed"] = _sanitize_voice_speed(
            cfg.get("voice_speed"), resolved["voice_speed"]
        )
    for key in TEXT_AND_SUB_KEYS:
        if key in cfg and cfg[key] is not None:
            resolved[key] = cfg[key]

    has_override = bool(custom_overrides or mode_overrides)

    # Apply custom preset overrides, then direct edit_mode_overrides
    for layer in (custom_overrides, mode_overrides):
        for key, val in layer.items():
            if val is None:
                continue
            if key == "voice_speed":
                resolved[key] = _sanitize_voice_speed(val, resolved["voice_speed"])
            elif key in ("intro_audio", "body_audio"):
                if str(val) in ("voice_ai", "original"):
                    resolved[key] = str(val)
            elif key in LAYER_OVERRIDE_KEYS:
                resolved[key] = bool(val)
            elif key in TEXT_AND_SUB_KEYS:
                resolved[key] = val

    resolved["mode_id"] = mode_id
    resolved["base_mode"] = base_mode
    resolved["is_custom"] = is_custom
    resolved["custom_name"] = custom_name
    resolved["has_override"] = has_override
    return resolved


def _sanitize_override_dict(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    allowed_text_set = set(TEXT_AND_SUB_KEYS)
    allowed_layer_set = set(LAYER_OVERRIDE_KEYS)
    cleaned: dict[str, Any] = {}
    for key, val in raw.items():
        if val is None:
            continue
        if key == "voice_speed":
            cleaned[key] = _sanitize_voice_speed(val, 1.03)
        elif key in ("intro_audio", "body_audio"):
            sval = str(val).strip()
            if sval in ("voice_ai", "original"):
                cleaned[key] = sval
        elif key in allowed_layer_set:
            cleaned[key] = bool(val)
        elif key in allowed_text_set:
            cleaned[key] = val
    return cleaned


def _slugify_custom_mode_id(raw_id: Any, fallback_name: str, existing_ids: set[str]) -> str:
    candidate = str(raw_id or "").strip().lower()
    if not candidate:
        candidate = re.sub(r"[^a-z0-9]+", "_", fallback_name.lower()).strip("_")
    candidate = re.sub(r"[^a-z0-9_-]+", "_", candidate).strip("_-")
    if not candidate:
        candidate = "preset"
    if not candidate.startswith("custom_"):
        candidate = f"custom_{candidate}"
    base = candidate[:48]
    unique = base
    suffix = 2
    while unique in existing_ids or unique in BUILTIN_EDIT_MODE_DEFAULTS:
        unique = f"{base}_{suffix}"
        suffix += 1
    return unique


def sanitize_edit_mode_config_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Sanitize `edit_mode_overrides`, `custom_edit_modes`, and `voice_speed` before persisting config.json."""
    if not isinstance(data, dict):
        return data

    if "voice_speed" in data and data["voice_speed"] is not None:
        data["voice_speed"] = _sanitize_voice_speed(data["voice_speed"], 1.03)

    if "edit_mode_overrides" in data:
        raw_overrides = data.get("edit_mode_overrides")
        clean_map: dict[str, dict[str, Any]] = {}
        if isinstance(raw_overrides, dict):
            for mode_key, entry in raw_overrides.items():
                key_str = str(mode_key or "").strip()
                if not key_str:
                    continue
                cleaned_entry = _sanitize_override_dict(entry)
                if cleaned_entry:
                    clean_map[key_str] = cleaned_entry
        data["edit_mode_overrides"] = clean_map

    if "custom_edit_modes" in data:
        raw_custom = data.get("custom_edit_modes")
        clean_list: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        if isinstance(raw_custom, list):
            for item in raw_custom:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()[:80]
                if not name:
                    continue
                base_mode = str(item.get("base_mode") or "full_ai_voiceover").strip()
                if base_mode not in BUILTIN_EDIT_MODE_DEFAULTS:
                    base_mode = "full_ai_voiceover"
                cid = _slugify_custom_mode_id(item.get("id"), name, seen_ids)
                seen_ids.add(cid)
                accent = str(item.get("accent_color") or "#8b5cf6").strip()
                if not re.match(r"^#[0-9a-fA-F]{6}$", accent):
                    accent = "#8b5cf6"
                summary = str(item.get("summary") or "").strip()[:240]
                clean_list.append(
                    {
                        "id": cid,
                        "name": name,
                        "base_mode": base_mode,
                        "summary": summary,
                        "accent_color": accent,
                        "overrides": _sanitize_override_dict(item.get("overrides")),
                    }
                )
        data["custom_edit_modes"] = clean_list

    for map_key in ("tool_edit_modes", "source_edit_modes"):
        if map_key in data:
            raw_map = data.get(map_key)
            clean_str_map: dict[str, str] = {}
            if isinstance(raw_map, dict):
                for k, v in raw_map.items():
                    ks = str(k or "").strip()[:120]
                    vs = str(v or "").strip()[:80]
                    if ks and vs:
                        clean_str_map[ks] = vs
            data[map_key] = clean_str_map

    return data


def is_channel_frame_disabled(
    channel_id: str,
    slot: str,
    *,
    raw_config: dict[str, Any] | None = None,
    project_root: str = PROJECT_ROOT,
) -> bool:
    """Return True if ``frame_intro`` or ``frame_content`` is explicitly disabled in channel config."""
    cfg = (
        raw_config
        if isinstance(raw_config, dict)
        else load_channel_config_raw(channel_id, project_root=project_root)
    )
    if not cfg:
        return False
    slot_key = "content" if str(slot or "").strip().lower() == "content" else "intro"
    if cfg.get(f"frame_{slot_key}_disabled") is True:
        return True
    if cfg.get(f"has_frame_{slot_key}") is False:
        return True
    return False


def resolve_channel_frame_paths(
    channel_id: str,
    *,
    raw_config: dict[str, Any] | None = None,
    project_root: str = PROJECT_ROOT,
) -> tuple[str, str]:
    """Resolve ``(intro_frame_path, content_frame_path)`` for a channel respecting disabled flags.

    Prevents stale ``frame_content.png`` / ``frame_intro.png`` files left on disk from leaking
    into renders when ``frame_content_disabled`` / ``has_frame_content: false`` is configured.
    """
    clean_id = str(channel_id or "").strip().lstrip("@")
    if not clean_id:
        return "", ""
    cfg = (
        raw_config
        if isinstance(raw_config, dict)
        else load_channel_config_raw(clean_id, project_root=project_root)
    )
    ch_dir = os.path.join(project_root, "assets", "channels", clean_id)
    intro_cand = os.path.join(ch_dir, "frame_intro.png")
    content_cand = os.path.join(ch_dir, "frame_content.png")

    intro_path = (
        intro_cand
        if (
            not is_channel_frame_disabled(clean_id, "intro", raw_config=cfg, project_root=project_root)
            and os.path.isfile(intro_cand)
        )
        else ""
    )
    content_path = (
        content_cand
        if (
            not is_channel_frame_disabled(clean_id, "content", raw_config=cfg, project_root=project_root)
            and os.path.isfile(content_cand)
        )
        else ""
    )
    return intro_path, content_path


def _resolve_frame_candidate(
    raw_value: Any,
    *,
    is_telegram_bot: bool = False,
    asset_resolver: Any = None,
) -> str:
    raw = str(raw_value or "").strip()
    if not raw or raw == "-- Trống --":
        return ""
    if is_telegram_bot and callable(asset_resolver):
        resolved = asset_resolver("frame", raw)
        return str(resolved) if resolved and os.path.isfile(str(resolved)) else ""
    if os.path.isfile(raw):
        return raw
    if callable(asset_resolver):
        resolved = asset_resolver("frame", raw)
        return str(resolved) if resolved and os.path.isfile(str(resolved)) else ""
    return ""


def resolve_channel_intro_frame(
    channel_id: str,
    *,
    source_title_frame: Any = "",
    fallback_frame: Any = "",
    is_telegram_bot: bool = False,
    raw_config: dict[str, Any] | None = None,
    project_root: str = PROJECT_ROOT,
    asset_resolver: Any = None,
) -> str:
    """Resolve the active intro/title brand frame for ``channel_id`` before any global fallback."""
    clean_id = str(channel_id or "").strip().lstrip("@")
    cfg = (
        raw_config
        if isinstance(raw_config, dict)
        else load_channel_config_raw(clean_id, project_root=project_root)
    )
    intro_disabled = is_channel_frame_disabled(
        clean_id, "intro", raw_config=cfg, project_root=project_root
    )

    if is_telegram_bot:
        tele_cand = _resolve_frame_candidate(
            source_title_frame, is_telegram_bot=True, asset_resolver=asset_resolver
        )
        if tele_cand:
            return tele_cand
    elif not intro_disabled:
        src_cand = _resolve_frame_candidate(source_title_frame, asset_resolver=asset_resolver)
        if src_cand:
            return src_cand

    ch_intro, _ = resolve_channel_frame_paths(clean_id, raw_config=cfg, project_root=project_root)
    if ch_intro:
        return ch_intro

    if not intro_disabled:
        fb_cand = _resolve_frame_candidate(fallback_frame)
        if fb_cand:
            return fb_cand
    return ""


def resolve_channel_body_brand_frame(
    channel_id: str,
    *,
    source_content_frame: Any = "",
    source_title_frame: Any = "",
    fallback_frame: Any = "",
    is_telegram_bot: bool = False,
    allow_intro_fallback: bool = True,
    raw_config: dict[str, Any] | None = None,
    project_root: str = PROJECT_ROOT,
    asset_resolver: Any = None,
) -> str:
    """Resolve the body brand frame for ``channel_id`` while strictly honoring ``frame_content_disabled``.

    When ``frame_content`` is disabled in the channel's ``config.json`` (or missing), falls back
    to the channel's own active intro frame (when ``allow_intro_fallback=True``) rather than
    loading a stale ``frame_content.png`` or another channel's default ``assets/frame.png``.
    """
    clean_id = str(channel_id or "").strip().lstrip("@")
    cfg = (
        raw_config
        if isinstance(raw_config, dict)
        else load_channel_config_raw(clean_id, project_root=project_root)
    )
    content_disabled = is_channel_frame_disabled(
        clean_id, "content", raw_config=cfg, project_root=project_root
    )

    if is_telegram_bot:
        tele_content = _resolve_frame_candidate(
            source_content_frame, is_telegram_bot=True, asset_resolver=asset_resolver
        )
        if tele_content:
            return tele_content
    elif not content_disabled:
        src_content = _resolve_frame_candidate(source_content_frame, asset_resolver=asset_resolver)
        if src_content:
            return src_content
        _, ch_content = resolve_channel_frame_paths(clean_id, raw_config=cfg, project_root=project_root)
        if ch_content:
            return ch_content

    if allow_intro_fallback:
        return resolve_channel_intro_frame(
            clean_id,
            source_title_frame=source_title_frame,
            fallback_frame=fallback_frame,
            is_telegram_bot=is_telegram_bot,
            raw_config=cfg,
            project_root=project_root,
            asset_resolver=asset_resolver,
        )
    return ""


__all__ = [
    "BUILTIN_EDIT_MODE_DEFAULTS",
    "LAYER_OVERRIDE_KEYS",
    "TEXT_AND_SUB_KEYS",
    "is_channel_frame_disabled",
    "load_channel_config_raw",
    "resolve_channel_body_brand_frame",
    "resolve_channel_frame_paths",
    "resolve_channel_intro_frame",
    "resolve_effective_edit_mode",
    "sanitize_edit_mode_config_payload",
]
