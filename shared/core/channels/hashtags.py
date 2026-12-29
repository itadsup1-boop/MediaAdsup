"""Per-channel TikTok hashtag configuration & safe publish-title formatter.

Architecture rule:
- Imports ONLY stdlib and ``shared.infra``.
- Hashtags are applied strictly to the TikTok publish caption (``title_tiktok``)
  at Google Sheet / upload webhook boundaries — NEVER to ``hook``, ``script_voice``,
  or on-screen intro/body titles so TTS voices never read hashtags aloud.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

from shared.infra.database import atomic_write_json, load_json_safe
from shared.infra.paths import CHANNEL_HASHTAGS_JSON

CHANNEL_HASHTAGS_PATH = str(CHANNEL_HASHTAGS_JSON)
_VN_TZ = timezone(timedelta(hours=7))
_MAX_HASHTAGS_PER_CHANNEL = 30
_HASHTAG_TOKEN_RE = re.compile(r"#[^\s#]+")
# TikTok hashtags accept Unicode letters, digits, and underscores (dots/punctuation break tags).
_INVALID_TAG_CHARS_RE = re.compile(r"[^\w]+", re.UNICODE)


def _clean_channel_id(channel_id: str) -> str:
    return str(channel_id or "").strip().lstrip("@").strip()


def normalize_hashtag(raw: Any) -> str:
    """Normalize a single raw tag into a valid TikTok ``#tag`` string, or ``""``."""
    text = unicodedata.normalize("NFC", str(raw or "")).strip()
    if not text:
        return ""
    text = text.lstrip("#").strip()
    cleaned = _INVALID_TAG_CHARS_RE.sub("", text)
    if not cleaned:
        return ""
    return f"#{cleaned}"


def parse_hashtags(raw: Any) -> list[str]:
    """Parse a list or whitespace/comma/newline-delimited string into deduplicated ``#tags``."""
    if raw is None:
        return []
    raw_tokens: list[str] = []
    if isinstance(raw, (list, tuple, set)):
        for item in raw:
            raw_tokens.extend(re.split(r"[\s,;]+", str(item or "")))
    else:
        raw_tokens.extend(re.split(r"[\s,;]+", str(raw or "")))

    expanded: list[str] = []
    for tok in raw_tokens:
        tok = tok.strip()
        if not tok:
            continue
        # Handle run-together tags like "#adsup#tintuc"
        if "#" in tok[1:]:
            for part in tok.split("#"):
                if part.strip():
                    expanded.append(part.strip())
        else:
            expanded.append(tok)

    result: list[str] = []
    seen: set[str] = set()
    for token in expanded:
        tag = normalize_hashtag(token)
        if not tag:
            continue
        key = tag.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(tag)
        if len(result) >= _MAX_HASHTAGS_PER_CHANNEL:
            break
    return result


def _normalize_entry(channel_id: str, raw: Any) -> dict[str, Any]:
    clean_id = _clean_channel_id(channel_id)
    if isinstance(raw, list):
        tags = parse_hashtags(raw)
        return {
            "channel_id": clean_id,
            "enabled": bool(tags),
            "hashtags": tags,
            "hashtags_text": " ".join(tags),
            "strip_existing": False,
            "updated_at": "",
        }
    if not isinstance(raw, Mapping):
        return {
            "channel_id": clean_id,
            "enabled": True,
            "hashtags": [],
            "hashtags_text": "",
            "strip_existing": False,
            "updated_at": "",
        }
    tags = parse_hashtags(raw.get("hashtags") if "hashtags" in raw else raw.get("hashtags_text"))
    return {
        "channel_id": clean_id,
        "enabled": bool(raw.get("enabled", True)),
        "hashtags": tags,
        "hashtags_text": " ".join(tags),
        "strip_existing": bool(raw.get("strip_existing", False)),
        "updated_at": str(raw.get("updated_at") or "").strip(),
    }


def load_all_channel_hashtags(
    *,
    path: str | Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Load all saved per-channel hashtag configs keyed by channel_id."""
    target = Path(path) if path else Path(CHANNEL_HASHTAGS_PATH)
    raw = load_json_safe(target, default={})
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for ch_key, entry in raw.items():
        clean_id = _clean_channel_id(ch_key)
        if not clean_id:
            continue
        out[clean_id] = _normalize_entry(clean_id, entry)
    return out


def get_channel_hashtag_config(
    channel_id: str,
    *,
    path: str | Path | None = None,
) -> dict[str, Any]:
    """Return normalized hashtag config for ``channel_id`` (case-insensitive lookup)."""
    clean_id = _clean_channel_id(channel_id)
    if not clean_id:
        return _normalize_entry("", {})
    all_cfg = load_all_channel_hashtags(path=path)
    if clean_id in all_cfg:
        return all_cfg[clean_id]
    lower = clean_id.casefold()
    for key, val in all_cfg.items():
        if key.casefold() == lower:
            return val
    return _normalize_entry(clean_id, {})


def save_channel_hashtag_config(
    channel_id: str,
    *,
    enabled: bool = True,
    hashtags: Any = (),
    strip_existing: bool = False,
    path: str | Path | None = None,
) -> dict[str, Any]:
    """Persist per-channel hashtag settings atomically to ``config/channel_hashtags.json``."""
    clean_id = _clean_channel_id(channel_id)
    if not clean_id:
        raise ValueError("channel_id không được để trống.")
    target = Path(path) if path else Path(CHANNEL_HASHTAGS_PATH)
    existing = load_all_channel_hashtags(path=target)

    # Preserve existing canonical key casing on case-insensitive match
    canonical_key = clean_id
    for k in list(existing.keys()):
        if k.casefold() == clean_id.casefold():
            canonical_key = k
            break

    tags = parse_hashtags(hashtags)
    now_iso = datetime.now(_VN_TZ).isoformat()
    record = {
        "enabled": bool(enabled),
        "hashtags": tags,
        "strip_existing": bool(strip_existing),
        "updated_at": now_iso,
    }

    to_write: dict[str, Any] = {}
    for k, v in existing.items():
        to_write[k] = {
            "enabled": bool(v.get("enabled", True)),
            "hashtags": list(v.get("hashtags") or []),
            "strip_existing": bool(v.get("strip_existing", False)),
            "updated_at": str(v.get("updated_at") or ""),
        }
    to_write[canonical_key] = record
    atomic_write_json(target, to_write, indent=2)
    return _normalize_entry(canonical_key, record)


def save_bulk_channel_hashtags(
    updates: list[Mapping[str, Any]],
    *,
    path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Persist multiple channel hashtag updates in a single atomic write."""
    target = Path(path) if path else Path(CHANNEL_HASHTAGS_PATH)
    existing = load_all_channel_hashtags(path=target)
    to_write: dict[str, Any] = {
        k: {
            "enabled": bool(v.get("enabled", True)),
            "hashtags": list(v.get("hashtags") or []),
            "strip_existing": bool(v.get("strip_existing", False)),
            "updated_at": str(v.get("updated_at") or ""),
        }
        for k, v in existing.items()
    }
    now_iso = datetime.now(_VN_TZ).isoformat()
    saved: list[dict[str, Any]] = []
    for item in updates or []:
        if not isinstance(item, Mapping):
            continue
        clean_id = _clean_channel_id(str(item.get("channel_id") or ""))
        if not clean_id:
            continue
        canonical_key = clean_id
        for k in to_write.keys():
            if k.casefold() == clean_id.casefold():
                canonical_key = k
                break
        tags = parse_hashtags(item.get("hashtags") if "hashtags" in item else item.get("hashtags_text"))
        record = {
            "enabled": bool(item.get("enabled", True)),
            "hashtags": tags,
            "strip_existing": bool(item.get("strip_existing", False)),
            "updated_at": now_iso,
        }
        to_write[canonical_key] = record
        saved.append(_normalize_entry(canonical_key, record))

    atomic_write_json(target, to_write, indent=2)
    return saved


def apply_channel_hashtags(
    title_tiktok: str,
    channel_id: str,
    *,
    fallback_title: str = "",
    config_override: Mapping[str, Any] | None = None,
    path: str | Path | None = None,
) -> str:
    """Append a channel's configured hashtags to ``title_tiktok`` (idempotent, deduplicated).

    Only call this for the TikTok publish caption going to Google Sheet / upload webhook —
    NEVER for ``hook``, ``script_voice``, or on-screen overlay titles.
    """
    raw_title = str(title_tiktok or "")
    cfg = (
        _normalize_entry(channel_id, config_override)
        if config_override is not None
        else get_channel_hashtag_config(channel_id, path=path)
    )
    tags: list[str] = list(cfg.get("hashtags") or [])
    if not cfg.get("enabled", True) or not tags:
        return raw_title

    base = raw_title.strip() or str(fallback_title or "").strip()
    if cfg.get("strip_existing"):
        base = " ".join(_HASHTAG_TOKEN_RE.sub(" ", base).split()).strip()

    existing_folded: set[str] = set()
    for match in _HASHTAG_TOKEN_RE.findall(base):
        norm_existing = normalize_hashtag(match)
        if norm_existing:
            existing_folded.add(norm_existing.casefold())

    to_append = [tag for tag in tags if tag.casefold() not in existing_folded]
    if not to_append:
        return base
    suffix = " ".join(to_append)
    return f"{base} {suffix}".strip() if base else suffix


__all__ = [
    "CHANNEL_HASHTAGS_PATH",
    "apply_channel_hashtags",
    "get_channel_hashtag_config",
    "load_all_channel_hashtags",
    "normalize_hashtag",
    "parse_hashtags",
    "save_bulk_channel_hashtags",
    "save_channel_hashtag_config",
]
