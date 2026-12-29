"""Tests for per-channel hashtag management, Google Sheet payload injection, and TTS/voice safety."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(PROJECT_ROOT), str(PROJECT_ROOT / "shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from shared.core.channels import hashtags as hashtags_mod
from shared.core.publishing.policies import (
    build_article_sheet_payload,
    build_facebook_sheet_payload,
)
from shared.services import sheet_api


class TestChannelHashtags(unittest.TestCase):
    def test_parse_and_normalize_hashtags(self):
        tags = hashtags_mod.parse_hashtags(
            "showbiz124h, #Showbiz124H  #tin_tuc#vBIZ;\n#đời_sống! #gbn.car.24h ##"
        )
        self.assertEqual(
            tags,
            ["#showbiz124h", "#tin_tuc", "#vBIZ", "#đời_sống", "#gbncar24h"],
        )

    def test_save_load_case_insensitive_and_apply_idempotent(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = Path(tmpdir) / "channel_hashtags.json"
            saved = hashtags_mod.save_channel_hashtag_config(
                "Adsupnews",
                enabled=True,
                hashtags=["adsupnews", "#tintuc24h", "#AdsupNews"],
                strip_existing=False,
                path=store,
            )
            self.assertEqual(saved["hashtags"], ["#adsupnews", "#tintuc24h"])

            # Case-insensitive lookup including leading '@'
            loaded = hashtags_mod.get_channel_hashtag_config("@adsupnews", path=store)
            self.assertEqual(loaded["hashtags"], ["#adsupnews", "#tintuc24h"])

            # Append without duplicating existing hashtag
            out1 = hashtags_mod.apply_channel_hashtags(
                "Cư dân Thanh Đa chống ngập #tintuc24h",
                "@Adsupnews",
                path=store,
            )
            self.assertEqual(out1, "Cư dân Thanh Đa chống ngập #tintuc24h #adsupnews")

            # Idempotent on second call
            out2 = hashtags_mod.apply_channel_hashtags(out1, "Adsupnews", path=store)
            self.assertEqual(out2, out1)

            # strip_existing replaces AI-generated tags with channel tags only
            hashtags_mod.save_channel_hashtag_config(
                "Adsupnews",
                enabled=True,
                hashtags=["#adsupnews", "#xahoi"],
                strip_existing=True,
                path=store,
            )
            replaced = hashtags_mod.apply_channel_hashtags(
                "Cư dân Thanh Đa chống ngập #randomai #oldtag",
                "Adsupnews",
                path=store,
            )
            self.assertEqual(replaced, "Cư dân Thanh Đa chống ngập #adsupnews #xahoi")

            # Disabled channel leaves title untouched
            hashtags_mod.save_channel_hashtag_config(
                "Adsupnews",
                enabled=False,
                hashtags=["#adsupnews"],
                path=store,
            )
            disabled_out = hashtags_mod.apply_channel_hashtags(
                "Cư dân Thanh Đa chống ngập", "Adsupnews", path=store
            )
            self.assertEqual(disabled_out, "Cư dân Thanh Đa chống ngập")

    def test_sheet_writers_attach_hashtags_only_to_title_tiktok_never_voice_or_hook(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = Path(tmpdir) / "channel_hashtags.json"
            hashtags_mod.save_channel_hashtag_config(
                "showbiz124h",
                enabled=True,
                hashtags=["#showbiz124h", "#saoviet"],
                path=store,
            )
            with patch.object(hashtags_mod, "CHANNEL_HASHTAGS_PATH", str(store)):
                # 1. save_to_sheet (Facebook, YouTube, VNE-GO, TikTok Matrix, Telegram)
                captured_payload = {}

                def _fake_idempotent(_url, payload, **_kwargs):
                    captured_payload.update(payload)
                    return {"status": "success", "row": 999}

                with patch.object(sheet_api, "save_idempotent_to_sheet", side_effect=_fake_idempotent):
                    sheet_api.save_to_sheet(
                        script_url="https://script.google.com/macros/s/fake/exec",
                        link="https://example.com/v1",
                        title="Hook cho voice đọc tuyệt đối không hashtag",
                        script="Nội dung kịch bản voice đọc hoàn chỉnh.",
                        combined_hints="Hook cho voice đọc tuyệt đối không hashtag",
                        original_video="vid_1",
                        title_tiktok="Mỹ Tâm gây sốt tại đêm nhạc cuối năm",
                        tiktok_id="showbiz124h",
                        file_path="https://drive.google.com/file/d/abc",
                    )

                self.assertEqual(
                    captured_payload["title_tiktok"],
                    "Mỹ Tâm gây sốt tại đêm nhạc cuối năm #showbiz124h #saoviet",
                )
                # Voice/overlay title and script MUST NOT contain hashtags
                self.assertNotIn("#", captured_payload["title"])
                self.assertNotIn("#", captured_payload["script"])
                self.assertNotIn("#", captured_payload["combined_hints"])

                # 2. build_facebook_sheet_payload
                ai_res = {
                    "hook": "Câu hook ngắn cho voice AI đọc",
                    "script_voice": "Kịch bản đọc phần thân video",
                    "title_tiktok": "Khoảnh khắc hậu trường đáng chú ý",
                }
                fb_payload = build_facebook_sheet_payload(
                    ai_res,
                    video_url="https://facebook.com/watch/?v=1",
                    source_name="Fanpage A",
                    id_tiktok="showbiz124h",
                )
                self.assertEqual(
                    fb_payload["title_tiktok"],
                    "Khoảnh khắc hậu trường đáng chú ý #showbiz124h #saoviet",
                )
                self.assertNotIn("#", fb_payload["hook"])
                self.assertNotIn("#", fb_payload["script_voice"])
                # Original ai_result dict is never mutated
                self.assertEqual(ai_res["title_tiktok"], "Khoảnh khắc hậu trường đáng chú ý")

                # 3. build_article_sheet_payload
                art_payload = build_article_sheet_payload(
                    ai_res,
                    article_url="https://vnexpress.net/demo.html",
                    id_tiktok="showbiz124h",
                )
                self.assertEqual(
                    art_payload["title_tiktok"],
                    "Khoảnh khắc hậu trường đáng chú ý #showbiz124h #saoviet",
                )
                self.assertNotIn("#", art_payload["title"])
                self.assertNotIn("#", art_payload["script"])

    def test_tiktok_pipeline_create_sheet_row_keeps_title_text_clean_for_tts_and_render(self):
        from shared.core.tiktok_pipeline.publish_stage import create_sheet_script_row

        with tempfile.TemporaryDirectory() as tmpdir:
            store = Path(tmpdir) / "channel_hashtags.json"
            hashtags_mod.save_channel_hashtag_config(
                "adsup_sport",
                enabled=True,
                hashtags=["#adsup_sport", "#thethao"],
                path=store,
            )
            captured = {}

            def _fake_idempotent(_url, payload, **_kwargs):
                captured.update(payload)
                return {"status": "success", "row": 123}

            ai_res = {
                "hook": "Cú dứt điểm đẹp mắt phút bù giờ",
                "script_voice": "Nội dung tường thuật trận đấu.",
                "title_tiktok": "Cầu thủ trẻ ghi bàn phút 90 khiến khán đài vỡ òa",
            }
            from services import sheet_api as legacy_sheet_api

            with (
                patch.object(hashtags_mod, "CHANNEL_HASHTAGS_PATH", str(store)),
                patch.object(sheet_api, "save_idempotent_to_sheet", side_effect=_fake_idempotent),
                patch.object(legacy_sheet_api, "save_idempotent_to_sheet", side_effect=_fake_idempotent),
            ):
                row_data = create_sheet_script_row(
                    ctx=type("Ctx", (), {"logger": type("L", (), {"error": lambda *_a: None})()})(),
                    ai_result=ai_res,
                    vid_url="https://tiktok.com/@x/video/1",
                    src_url="https://tiktok.com/@x",
                    target_tid="adsup_sport",
                    target_sheet_name="tổng",
                    sheet_url="https://script.google.com/macros/s/fake/exec",
                )

            self.assertIsNotNone(row_data)
            # Sheet gets hashtags on title_tiktok ONLY
            self.assertEqual(
                captured["title_tiktok"],
                "Cầu thủ trẻ ghi bàn phút 90 khiến khán đài vỡ òa #adsup_sport #thethao",
            )
            self.assertNotIn("#", captured["title"])
            # row_data["title_text"] used by TTS & video renderer is 100% clean
            self.assertEqual(row_data["title_text"], "Cú dứt điểm đẹp mắt phút bù giờ")
            self.assertNotIn("#", row_data["title_text"])

    def test_hub_channel_hashtags_endpoints_and_rbac(self):
        from fastapi.testclient import TestClient
        from adsup_central_hub.backend.main import app
        from adsup_central_hub.backend.core import auth_service

        with tempfile.TemporaryDirectory() as tmpdir:
            store = Path(tmpdir) / "channel_hashtags.json"
            admin_user = {"username": "admin", "role": "admin", "channels": []}
            customer_user = {"username": "khach1", "role": "user", "channels": ["showbiz124h"]}

            with (
                patch.object(hashtags_mod, "CHANNEL_HASHTAGS_PATH", str(store)),
                patch.object(
                    auth_service, "verify_session_token", return_value=admin_user
                ),
                patch(
                    "adsup_central_hub.backend.main.verify_session_token",
                    return_value=admin_user,
                ),
                patch(
                    "adsup_central_hub.backend.routers.channels.list_registered_channels_summary",
                    return_value=[],
                ),
            ):
                client = TestClient(app)
                headers = {"Authorization": "Bearer fake-token"}

                # GET lists all built-in channels
                res_get = client.get("/api/channels/hashtags", headers=headers)
                self.assertEqual(res_get.status_code, 200, res_get.text)
                ch_ids = [x["channel_id"] for x in res_get.json()["items"]]
                self.assertIn("Adsupnews", ch_ids)
                self.assertIn("showbiz124h", ch_ids)

                # PUT saves hashtags for a single channel
                res_put = client.put(
                    "/api/channels/hashtags/showbiz124h",
                    headers=headers,
                    json={
                        "enabled": True,
                        "hashtags": ["showbiz124h", "#saoviet"],
                        "strip_existing": False,
                    },
                )
                self.assertEqual(res_put.status_code, 200, res_put.text)
                self.assertEqual(
                    res_put.json()["item"]["hashtags"], ["#showbiz124h", "#saoviet"]
                )

                # POST bulk updates multiple channels at once
                res_bulk = client.post(
                    "/api/channels/hashtags/bulk",
                    headers=headers,
                    json={
                        "items": [
                            {"channel_id": "Adsupnews", "enabled": True, "hashtags": ["#adsupnews"]},
                            {"channel_id": "adsup_sport", "enabled": True, "hashtags": ["#thethao24h"]},
                        ]
                    },
                )
                self.assertEqual(res_bulk.status_code, 200, res_bulk.text)
                self.assertEqual(res_bulk.json()["saved_count"], 2)

                # POST preview returns formatted title_tiktok
                res_prev = client.post(
                    "/api/channels/hashtags/preview",
                    headers=headers,
                    json={"channel_id": "Adsupnews", "title_tiktok": "Tin nhanh trong ngày"},
                )
                self.assertEqual(res_prev.status_code, 200)
                self.assertEqual(
                    res_prev.json()["formatted_title_tiktok"],
                    "Tin nhanh trong ngày #adsupnews",
                )

            # Non-admin customer blocked from editing another channel
            with (
                patch.object(hashtags_mod, "CHANNEL_HASHTAGS_PATH", str(store)),
                patch.object(
                    auth_service, "verify_session_token", return_value=customer_user
                ),
                patch(
                    "adsup_central_hub.backend.main.verify_session_token",
                    return_value=customer_user,
                ),
                patch(
                    "adsup_central_hub.backend.routers.channels.can_access_channel",
                    side_effect=lambda _u, cid: cid == "showbiz124h",
                ),
            ):
                client = TestClient(app)
                headers = {"Authorization": "Bearer customer-token"}
                res_forbidden = client.put(
                    "/api/channels/hashtags/Adsupnews",
                    headers=headers,
                    json={"enabled": True, "hashtags": ["#hack"]},
                )
                self.assertEqual(res_forbidden.status_code, 403)


if __name__ == "__main__":
    unittest.main()
