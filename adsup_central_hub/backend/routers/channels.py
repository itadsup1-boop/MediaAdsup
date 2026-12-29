"""Unified Channel Onboarding & Multi-Source Registry routes (`/api/channels/*`)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from adsup_central_hub.backend.core.auth_service import (
    allowed_channels_for_user,
    can_access_channel,
    claim_channel_ownership,
    ensure_channel_claimable_or_owned,
    get_channel_owner,
    get_request_user,
    is_admin_user,
)
from adsup_central_hub.backend.core.deps import SUPABASE_LOCK, supabase_client
from adsup_central_hub.backend.services.channel_onboarding import (
    get_onboarding_options,
    list_registered_channels_summary,
    register_channel_bundle,
    sanitize_channel_id,
)

router = APIRouter(tags=["channels"])


@router.get("/api/channels/onboarding/options")
def get_channel_onboarding_options(request: Request):
    try:
        user = get_request_user(request)
        admin_flag = user is None or is_admin_user(user)
        allowed = allowed_channels_for_user(user)
        with SUPABASE_LOCK:
            return get_onboarding_options(
                supabase_client,
                owner_username=str((user or {}).get("username") or "") or None,
                is_admin=admin_flag,
                allowed_channels=allowed,
            )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/api/channels/registered")
def get_registered_channels(request: Request):
    try:
        user = get_request_user(request)
        with SUPABASE_LOCK:
            items = list_registered_channels_summary(supabase_client)
        visible = []
        for item in items:
            ch_id = str(item.get("channel_id") or "")
            if can_access_channel(user, ch_id):
                enriched = dict(item)
                enriched["owner"] = get_channel_owner(ch_id)
                visible.append(enriched)
        return {"items": visible, "total": len(visible)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/api/channels/register")
async def register_channel(request: Request):
    try:
        user = get_request_user(request)
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("Payload phải là JSON object.")

        channel_id = sanitize_channel_id(payload.get("channel_id") or payload.get("tiktok_id") or "")
        admin_flag = user is None or is_admin_user(user)
        allowed_tpl = allowed_channels_for_user(user)
        if not admin_flag:
            # Customers cannot overwrite Admin's or another customer's existing channel
            ensure_channel_claimable_or_owned(
                user, channel_id, supabase_client, claim_if_new=False
            )
            # Prevent customers from copying another user's or Admin's template channel
            raw_tpl = sanitize_channel_id(payload.get("template_channel") or "")
            if raw_tpl and not can_access_channel(user, raw_tpl):
                raise HTTPException(
                    status_code=403,
                    detail=f"Bạn không có quyền sao chép mẫu từ kênh '{raw_tpl}'.",
                )
            # Prevent customers from toggling Admin's shared VNE-GO pipeline
            sources = payload.get("sources")
            if isinstance(sources, dict):
                sources["news_videos"] = False
                if isinstance(sources.get("vnego"), dict):
                    sources["vnego"]["enabled"] = False
                else:
                    sources["vnego"] = {"enabled": False}

        with SUPABASE_LOCK:
            result = register_channel_bundle(
                payload,
                supabase_client,
                owner_username=str((user or {}).get("username") or "") or None,
                is_admin=admin_flag,
                allowed_template_channels=allowed_tpl,
            )
        registered_id = str(result.get("channel_id") or channel_id).strip()
        if not admin_flag and registered_id:
            claim_channel_ownership(registered_id, user["username"])
            result["owner"] = user["username"]
        elif registered_id:
            result["owner"] = get_channel_owner(registered_id)
        return result
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


def _list_visible_channel_hashtags(user) -> list[dict]:
    from shared.core.channels.hashtags import (
        apply_channel_hashtags,
        get_channel_hashtag_config,
        load_all_channel_hashtags,
    )
    from shared.core.channels.registry import get_all_target_channels
    from shared.core.channels.router import get_effective_channel_rules

    with SUPABASE_LOCK:
        registered_items = list_registered_channels_summary(supabase_client)

    reg_map: dict[str, dict] = {}
    ordered_ids: list[str] = []
    seen_lower: set[str] = set()

    def _add(ch_id: str) -> None:
        clean = str(ch_id or "").strip().lstrip("@").strip()
        if not clean:
            return
        low = clean.casefold()
        if low in seen_lower:
            return
        seen_lower.add(low)
        ordered_ids.append(clean)

    for ch in get_all_target_channels():
        _add(ch)
    for item in registered_items:
        cid = str(item.get("channel_id") or "").strip()
        if cid:
            reg_map[cid.casefold()] = item
            _add(cid)
    for ch in load_all_channel_hashtags().keys():
        _add(ch)

    rules = get_effective_channel_rules()
    sample_title = "Tiêu đề video đăng TikTok mẫu"
    rows: list[dict] = []
    for ch_id in ordered_ids:
        if not can_access_channel(user, ch_id):
            continue
        cfg = get_channel_hashtag_config(ch_id)
        reg = reg_map.get(ch_id.casefold()) or {}
        rule = rules.get(ch_id) or {}
        label = str(reg.get("label") or rule.get("label") or ch_id)
        rows.append(
            {
                **cfg,
                "channel_id": ch_id,
                "label": label,
                "owner": get_channel_owner(ch_id),
                "preview": apply_channel_hashtags(
                    sample_title, ch_id, config_override=cfg
                ),
            }
        )
    return rows


@router.get("/api/channels/hashtags")
def get_all_channel_hashtags(request: Request):
    try:
        user = get_request_user(request)
        items = _list_visible_channel_hashtags(user)
        return {
            "items": items,
            "total": len(items),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.put("/api/channels/hashtags/{channel_id}")
async def update_channel_hashtags(channel_id: str, request: Request):
    from shared.core.channels.hashtags import (
        apply_channel_hashtags,
        save_channel_hashtag_config,
    )

    try:
        user = get_request_user(request)
        clean_id = sanitize_channel_id(channel_id)
        if not clean_id:
            raise HTTPException(status_code=400, detail="channel_id không hợp lệ.")
        if not can_access_channel(user, clean_id):
            raise HTTPException(
                status_code=403,
                detail=f"Bạn không có quyền chỉnh sửa hashtag của kênh '{clean_id}'.",
            )
        payload = await request.json()
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="Payload phải là JSON object.")

        raw_tags = payload.get("hashtags") if "hashtags" in payload else payload.get("hashtags_text", "")
        saved = save_channel_hashtag_config(
            clean_id,
            enabled=bool(payload.get("enabled", True)),
            hashtags=raw_tags,
            strip_existing=bool(payload.get("strip_existing", False)),
        )
        return {
            "status": "success",
            "item": {
                **saved,
                "preview": apply_channel_hashtags(
                    "Tiêu đề video đăng TikTok mẫu", clean_id, config_override=saved
                ),
            },
        }
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/api/channels/hashtags/bulk")
async def bulk_update_channel_hashtags(request: Request):
    from shared.core.channels.hashtags import save_bulk_channel_hashtags

    try:
        user = get_request_user(request)
        payload = await request.json()
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            raise HTTPException(status_code=400, detail="Cần danh sách 'items'.")

        authorized_updates: list[dict] = []
        for entry in items:
            if not isinstance(entry, dict):
                continue
            clean_id = sanitize_channel_id(entry.get("channel_id") or "")
            if not clean_id:
                continue
            if not can_access_channel(user, clean_id):
                raise HTTPException(
                    status_code=403,
                    detail=f"Bạn không có quyền chỉnh sửa hashtag của kênh '{clean_id}'.",
                )
            authorized_updates.append({**entry, "channel_id": clean_id})

        saved = save_bulk_channel_hashtags(authorized_updates)
        return {
            "status": "success",
            "saved_count": len(saved),
            "items": _list_visible_channel_hashtags(user),
        }
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/api/channels/hashtags/preview")
async def preview_channel_hashtags(request: Request):
    from shared.core.channels.hashtags import apply_channel_hashtags

    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="Payload phải là JSON object.")
        ch_id = str(payload.get("channel_id") or "").strip().lstrip("@")
        title_tiktok = str(payload.get("title_tiktok") or "").strip()
        override = None
        if any(k in payload for k in ("hashtags", "hashtags_text", "enabled", "strip_existing")):
            override = {
                "enabled": bool(payload.get("enabled", True)),
                "hashtags": payload.get("hashtags") if "hashtags" in payload else payload.get("hashtags_text", ""),
                "strip_existing": bool(payload.get("strip_existing", False)),
            }
        formatted = apply_channel_hashtags(title_tiktok, ch_id, config_override=override)
        return {"status": "success", "formatted_title_tiktok": formatted}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
