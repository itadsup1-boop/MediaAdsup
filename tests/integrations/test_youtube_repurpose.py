"""Unit tests for cross-channel niche repurposing of previously processed YouTube Shorts."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from apps.creator_youtube import repurpose

VN_TZ = timezone(timedelta(hours=7))


class TestYouTubeRepurpose(unittest.TestCase):
    def test_plan_candidates_strict_niche_routing_enrichment_dedup_and_age(self) -> None:
        now = datetime(2026, 12, 28, 14, 30, tzinfo=VN_TZ)
        old_ts = (now - timedelta(days=6)).isoformat()
        recent_ts = (now - timedelta(days=1)).isoformat()

        history = [
            # 1) Car video originally misrouted to tintucthammy24h -> must move to gbn.car.24h
            {
                "source_id": "yt_1",
                "source_name": "Tin nhanh",
                "video_id": "vid_car_1",
                "url": "https://www.youtube.com/shorts/vid_car_1",
                "title": "Electric car incident #shorts",
                "target_channel": "tintucthammy24h",
                "status": "done",
                "processed_at": old_ts,
            },
            # 2) Pickleball video originally on tintucthammy24h, only 1 day ago -> filtered when min_age_days=3
            {
                "source_id": "yt_1",
                "source_name": "Tin nhanh",
                "video_id": "vid_sport_recent",
                "url": "https://www.youtube.com/shorts/vid_sport_recent",
                "title": "Thanh niên cọc tính khi chơi Pickleball thua",
                "target_channel": "tintucthammy24h",
                "status": "done",
                "processed_at": recent_ts,
            },
            # 3) Car video ALREADY published on BOTH tintucthammy24h AND gbn.car.24h -> must NOT re-propose
            {
                "source_id": "yt_1",
                "source_name": "Tin nhanh",
                "video_id": "vid_car_done_both",
                "url": "https://www.youtube.com/shorts/vid_car_done_both",
                "title": "Hai ô tô va chạm trên đường",
                "target_channel": "tintucthammy24h",
                "status": "done",
                "processed_at": old_ts,
            },
            {
                "source_id": "yt_1",
                "source_name": "Tin nhanh",
                "video_id": "vid_car_done_both",
                "url": "https://www.youtube.com/shorts/vid_car_done_both",
                "title": "Hai ô tô va chạm trên đường",
                "target_channel": "gbn.car.24h",
                "status": "done",
                "processed_at": old_ts,
            },
            # 4) Generic clip with no niche keywords -> must be excluded when strict_niche_only=True
            {
                "source_id": "yt_1",
                "source_name": "Tin nhanh",
                "video_id": "vid_generic",
                "url": "https://www.youtube.com/shorts/vid_generic",
                "title": "Random funny moment #shorts",
                "target_channel": "gbn.car.24h",
                "status": "done",
                "processed_at": old_ts,
            },
            # 5) Out-of-scope policy/legal clip -> blocked by P0 domestic scope gate
            {
                "source_id": "yt_1",
                "source_name": "Tin nhanh",
                "video_id": "vid_legal_oos",
                "url": "https://www.youtube.com/shorts/vid_legal_oos",
                "title": "Khởi tố bị cáo vi phạm quy định xử phạt ô tô",
                "target_channel": "tintucthammy24h",
                "status": "done",
                "processed_at": old_ts,
            },
        ]

        all_chs = [
            "Adsupnews",
            "adsup_sport",
            "gbn.car.24h",
            "taichinh24444h",
            "showbiz124h",
            "tintucthammy24h",
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            ledger_path = Path(tmpdir) / "production_ledger.jsonl"
            ledger_rows = [
                {
                    "source_type": "youtube",
                    "source_url": "https://www.youtube.com/shorts/vid_car_1",
                    "channel_id": "tintucthammy24h",
                    "title_tiktok": "Đi xe điện mới tinh mà ý thức vẫn như thế này đây",
                    "hook": "Chủ xe điện vừa mua đã đỗ chắn lối đi",
                    "script_voice": "",
                    "created_at": old_ts,
                },
            ]
            ledger_path.write_text(
                "\n".join(json.dumps(r, ensure_ascii=False) for r in ledger_rows) + "\n",
                encoding="utf-8",
            )

            # Strict niche + min_age_days=3 -> only vid_car_1 qualifies (enriched via VN ledger!)
            res_strict = repurpose.plan_youtube_repurpose_candidates(
                target_channels=all_chs,
                all_routing_channels=all_chs,
                min_age_days=3,
                strict_niche_only=True,
                history=history,
                ledger_path=str(ledger_path),
                now=now,
            )
            self.assertEqual([x["video_id"] for x in res_strict["items"]], ["vid_car_1"])
            self.assertEqual(res_strict["items"][0]["target_channel"], "gbn.car.24h")
            self.assertEqual(res_strict["items"][0]["from_channels"], ["tintucthammy24h"])
            self.assertGreaterEqual(res_strict["items"][0]["age_days"], 5.9)

            # With min_age_days=0 -> vid_sport_recent also qualifies for adsup_sport
            res_now = repurpose.plan_youtube_repurpose_candidates(
                target_channels=all_chs,
                all_routing_channels=all_chs,
                min_age_days=0,
                strict_niche_only=True,
                history=history,
                ledger_path=str(ledger_path),
                now=now,
            )
            by_vid = {x["video_id"]: x for x in res_now["items"]}
            self.assertEqual(set(by_vid.keys()), {"vid_car_1", "vid_sport_recent"})
            self.assertEqual(by_vid["vid_sport_recent"]["target_channel"], "adsup_sport")

            # Filtering target_channels=["adsup_sport"] must NEVER force vid_car_1 into adsup_sport
            res_sport_only = repurpose.plan_youtube_repurpose_candidates(
                target_channels=["adsup_sport"],
                all_routing_channels=all_chs,
                min_age_days=0,
                strict_niche_only=True,
                history=history,
                ledger_path=str(ledger_path),
                now=now,
            )
            self.assertEqual([x["video_id"] for x in res_sport_only["items"]], ["vid_sport_recent"])

    def test_api_repurpose_preview_requires_auth_and_returns_candidates(self) -> None:
        from fastapi.testclient import TestClient

        from adsup_central_hub.backend.core.auth_service import (
            create_session_token,
            ensure_auth_store,
        )
        from adsup_central_hub.backend.main import app

        fake_plan = {
            "total_scanned": 10,
            "total_candidates": 1,
            "by_target": {"gbn.car.24h": 1},
            "items": [
                {
                    "video_id": "vid_car_1",
                    "url": "https://www.youtube.com/shorts/vid_car_1",
                    "source_id": "yt_1",
                    "source_name": "Tin nhanh",
                    "title_vi": "Đi xe điện mới tinh",
                    "orig_title": "Electric car",
                    "from_channels": ["tintucthammy24h"],
                    "target_channel": "gbn.car.24h",
                    "confidence": 0.8,
                    "method": "rule_scored",
                    "is_default_fallback": False,
                    "reason": "Khớp chủ đề Tin tức xe hơi 24h (xe điện).",
                    "age_days": 5.0,
                }
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch.dict(
                    os.environ,
                    {
                        "HUB_USERS_DB_PATH": os.path.join(tmp, "hub_users.json"),
                        "HUB_AUTH_SECRET_PATH": os.path.join(tmp, ".hub_auth_secret"),
                        "ADMIN_USERNAME": "admin",
                    },
                ),
                patch.object(repurpose, "plan_youtube_repurpose_candidates", return_value=fake_plan),
            ):
                ensure_auth_store()
                client = TestClient(app)
                admin_token = create_session_token("admin", role="admin", token_version=1)
                resp = client.post(
                    "/api/youtube/repurpose/preview",
                    json={"target_channels": ["gbn.car.24h"], "min_age_days": 3, "strict_niche_only": True},
                    headers={"Authorization": f"Bearer {admin_token}"},
                )
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                self.assertEqual(data["status"], "success")
                self.assertEqual(data["total_candidates"], 1)
                self.assertEqual(data["items"][0]["target_channel"], "gbn.car.24h")

    def test_video_vector_dedup_channel_scope_blocks_same_channel_allows_other_channel(self) -> None:
        from shared.core.dedup.video_vector_dedup import (
            VIDEO_VECTOR_DIM,
            check_duplicate_video_vector,
            record_processed_video_vector,
        )

        vec = [0.0] * VIDEO_VECTOR_DIM
        vec[0] = 1.0
        fake_sig = {
            "duration": 12.0,
            "frame_hashes": ["0f0f0f0f0f0f0f0f"] * 8,
            "vector": vec,
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            store_path = os.path.join(tmpdir, "video_vectors.json")
            record_processed_video_vector(
                fake_sig,
                video_url="https://www.tiktok.com/@source/video/999",
                channel_id="gbn.car.24h",
                title="Xe điện đỗ chắn đường",
                store_path=store_path,
            )
            with patch(
                "shared.core.dedup.video_vector_dedup.build_video_signature",
                return_value=fake_sig,
            ):
                # Same channel (even with @ prefix & completely different YouTube URL) -> MUST block!
                same_res, _ = check_duplicate_video_vector(
                    "/tmp/fake.mp4",
                    video_url="https://www.youtube.com/shorts/vid_car_reup",
                    channel_id="@gbn.car.24h",
                    scope="channel",
                    store_path=store_path,
                )
                self.assertTrue(same_res.is_duplicate)

                # Different channel -> ALLOWED for cross-channel repurpose!
                other_res, _ = check_duplicate_video_vector(
                    "/tmp/fake.mp4",
                    video_url="https://www.youtube.com/shorts/vid_car_reup",
                    channel_id="tintucthammy24h",
                    scope="channel",
                    store_path=store_path,
                )
                self.assertFalse(other_res.is_duplicate)

                # Recording same URL on Channel B must NOT erase Channel A's signature
                shared_url = "https://www.youtube.com/shorts/shared_vid_1"
                record_processed_video_vector(
                    fake_sig,
                    video_url=shared_url,
                    channel_id="tintucthammy24h",
                    store_path=store_path,
                )
                record_processed_video_vector(
                    fake_sig,
                    video_url=shared_url,
                    channel_id="gbn.car.24h",
                    store_path=store_path,
                )
                still_dup_a, _ = check_duplicate_video_vector(
                    "/tmp/fake.mp4",
                    video_url=shared_url,
                    channel_id="tintucthammy24h",
                    scope="channel",
                    store_path=store_path,
                )
                still_dup_b, _ = check_duplicate_video_vector(
                    "/tmp/fake.mp4",
                    video_url=shared_url,
                    channel_id="gbn.car.24h",
                    scope="channel",
                    store_path=store_path,
                )
                self.assertTrue(still_dup_a.is_duplicate)
                self.assertTrue(still_dup_b.is_duplicate)

    def test_story_and_semantic_dedup_channel_scope_preserves_both_channels(self) -> None:
        import numpy as np

        from shared.core.dedup.semantic_vector_db import search_semantic_duplicate, upsert_story_vector
        from shared.core.dedup.story_dedup import check_duplicate_story, record_processed_story

        unit_vec = np.zeros(16, dtype=np.float32)
        unit_vec[0] = 1.0

        with tempfile.TemporaryDirectory() as tmpdir:
            fp_path = os.path.join(tmpdir, "story_fingerprints.json")
            db_path = os.path.join(tmpdir, "semantic_vectors.db")
            shared_url = "https://www.youtube.com/shorts/vid_car_shared"

            record_processed_story(
                title="Chủ xe điện VinFast VF3 độ lại nội thất cực chất tại Hà Nội",
                body="Một chủ xe điện VinFast VF3 tại Hà Nội chi 50 triệu đồng độ lại toàn bộ nội thất da.",
                url=shared_url,
                channel_id="tintucthammy24h",
                store_path=fp_path,
                use_semantic=False,
            )
            upsert_story_vector(
                title="Chủ xe điện VinFast VF3 độ lại nội thất cực chất tại Hà Nội",
                body="Một chủ xe điện VinFast VF3 tại Hà Nội chi 50 triệu đồng độ lại toàn bộ nội thất da.",
                url=shared_url,
                channel_id="tintucthammy24h",
                db_path=db_path,
                embed_fn=lambda _t: unit_vec,
            )

            # Different channel -> allowed by both fingerprint and semantic DB in channel scope
            self.assertFalse(
                check_duplicate_story(
                    title="Chủ xe điện VinFast VF3 độ lại nội thất cực chất tại Hà Nội",
                    body="Một chủ xe điện VinFast VF3 tại Hà Nội chi 50 triệu đồng độ lại toàn bộ nội thất da.",
                    url=shared_url,
                    channel_id="@gbn.car.24h",
                    scope="channel",
                    store_path=fp_path,
                    use_semantic=False,
                ).is_duplicate
            )
            self.assertFalse(
                search_semantic_duplicate(
                    title="Chủ xe điện VinFast VF3 độ lại nội thất cực chất tại Hà Nội",
                    body="Một chủ xe điện VinFast VF3 tại Hà Nội chi 50 triệu đồng độ lại toàn bộ nội thất da.",
                    url=shared_url,
                    channel_id="@gbn.car.24h",
                    scope="channel",
                    db_path=db_path,
                    embed_fn=lambda _t: unit_vec,
                ).is_duplicate
            )

            # Once published on gbn.car.24h too -> BOTH channels must now be strictly blocked!
            record_processed_story(
                title="Chủ xe điện VinFast VF3 độ lại nội thất cực chất tại Hà Nội",
                body="Một chủ xe điện VinFast VF3 tại Hà Nội chi 50 triệu đồng độ lại toàn bộ nội thất da.",
                url=shared_url,
                channel_id="gbn.car.24h",
                store_path=fp_path,
                use_semantic=False,
            )
            upsert_story_vector(
                title="Chủ xe điện VinFast VF3 độ lại nội thất cực chất tại Hà Nội",
                body="Một chủ xe điện VinFast VF3 tại Hà Nội chi 50 triệu đồng độ lại toàn bộ nội thất da.",
                url=shared_url,
                channel_id="gbn.car.24h",
                db_path=db_path,
                embed_fn=lambda _t: unit_vec,
            )
            for ch in ("@tintucthammy24h", "gbn.car.24h"):
                self.assertTrue(
                    check_duplicate_story(
                        title="Chủ xe điện VinFast VF3 độ lại nội thất cực chất tại Hà Nội",
                        body="Một chủ xe điện VinFast VF3 tại Hà Nội chi 50 triệu đồng độ lại toàn bộ nội thất da.",
                        url="https://www.facebook.com/reel/different_url_same_story",
                        channel_id=ch,
                        scope="channel",
                        store_path=fp_path,
                        use_semantic=False,
                    ).is_duplicate
                )
                self.assertTrue(
                    search_semantic_duplicate(
                        title="Chủ xe điện VinFast VF3 độ lại nội thất cực chất tại Hà Nội",
                        body="Một chủ xe điện VinFast VF3 tại Hà Nội chi 50 triệu đồng độ lại toàn bộ nội thất da.",
                        url=shared_url,
                        channel_id=ch,
                        scope="channel",
                        db_path=db_path,
                        embed_fn=lambda _t: unit_vec,
                    ).is_duplicate
                )

    def test_is_processed_and_claim_slot_check_ledger_and_cross_mode_leases(self) -> None:
        from apps.creator_youtube import config as yt_cfg

        with tempfile.TemporaryDirectory() as tmpdir:
            hist_path = os.path.join(tmpdir, "youtube_history.json")
            lease_path = os.path.join(tmpdir, "youtube_active_leases.json")
            ledger_path = os.path.join(tmpdir, "production_ledger.jsonl")

            # Video exists ONLY in production_ledger.jsonl for gbn.car.24h (e.g. after history rollover)
            Path(ledger_path).write_text(
                json.dumps(
                    {
                        "source_type": "telegram",
                        "source_url": "https://www.youtube.com/shorts/vid_ledger_only",
                        "channel_id": "gbn.car.24h",
                        "title_tiktok": "Xe điện vượt đèn đỏ",
                    },
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )
            Path(hist_path).write_text("[]", encoding="utf-8")

            self.assertTrue(
                yt_cfg.is_youtube_video_processed(
                    "vid_ledger_only",
                    "gbn.car.24h",
                    distribution_mode="broadcast",
                    history=[],
                    ledger_path=ledger_path,
                )
            )
            self.assertFalse(
                yt_cfg.is_youtube_video_processed(
                    "vid_ledger_only",
                    "adsup_sport",
                    distribution_mode="broadcast",
                    history=[],
                    ledger_path=ledger_path,
                )
            )

            # Cross-mode concurrent lease collision: round_robin claims vid_race on gbn.car.24h,
            # then broadcast/repurpose from another PID MUST NOT claim the same (vid_race, gbn.car.24h)!
            with (
                patch.object(yt_cfg, "HISTORY_PATH", hist_path),
                patch.object(yt_cfg, "_is_pid_alive", return_value=True),
            ):
                st_rr, chs_rr, _ = yt_cfg.claim_youtube_processing_slot(
                    source_id="yt_1",
                    video_id="vid_race_1",
                    target_channels=["gbn.car.24h"],
                    distribution_mode="round_robin",
                    pid=11111,
                    ledger_path=ledger_path,
                )
                self.assertEqual(st_rr, "claimed")
                self.assertEqual(chs_rr, ["gbn.car.24h"])

                st_bc, chs_bc, _ = yt_cfg.claim_youtube_processing_slot(
                    source_id="yt_1",
                    video_id="vid_race_1",
                    target_channels=["gbn.car.24h"],
                    distribution_mode="broadcast",
                    pid=22222,
                    ledger_path=ledger_path,
                )
                self.assertEqual(st_bc, "duplicate")
                self.assertEqual(chs_bc, [])

    def test_plan_excludes_story_already_on_target_channel_from_another_source(self) -> None:
        from shared.core.dedup.story_dedup import record_processed_story

        now = datetime(2026, 12, 28, 15, 0, tzinfo=VN_TZ)
        old_ts = (now - timedelta(days=5)).isoformat()
        all_chs = ["Adsupnews", "adsup_sport", "gbn.car.24h", "tintucthammy24h"]

        history = [
            {
                "source_id": "yt_1",
                "source_name": "Tin nhanh",
                "video_id": "vid_car_fb_dup",
                "url": "https://www.youtube.com/shorts/vid_car_fb_dup",
                "title": "Xe điện VinFast VF3 độ nội thất tại Hà Nội",
                "target_channel": "tintucthammy24h",
                "status": "done",
                "processed_at": old_ts,
            },
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            ledger_path = Path(tmpdir) / "production_ledger.jsonl"
            story_store = os.path.join(tmpdir, "story_fingerprints.json")
            ledger_path.write_text(
                json.dumps(
                    {
                        "source_type": "youtube",
                        "source_url": "https://www.youtube.com/shorts/vid_car_fb_dup",
                        "channel_id": "tintucthammy24h",
                        "title_tiktok": "Chủ xe điện VinFast VF3 độ lại nội thất cực chất tại Hà Nội",
                        "hook": "Chi 50 triệu độ nội thất da cho chiếc xe điện VinFast VF3 ở Hà Nội",
                        "script_voice": "",
                        "created_at": old_ts,
                    },
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )
            # gbn.car.24h ALREADY published this exact story via Facebook Reel!
            record_processed_story(
                title="Chủ xe điện VinFast VF3 độ lại nội thất cực chất tại Hà Nội",
                body="Chi 50 triệu độ nội thất da cho chiếc xe điện VinFast VF3 ở Hà Nội",
                url="https://www.facebook.com/reel/88888888",
                channel_id="gbn.car.24h",
                store_path=story_store,
                use_semantic=False,
            )

            plan = repurpose.plan_youtube_repurpose_candidates(
                target_channels=all_chs,
                all_routing_channels=all_chs,
                min_age_days=0,
                strict_niche_only=True,
                history=history,
                ledger_path=str(ledger_path),
                story_store_path=story_store,
                now=now,
            )
            self.assertEqual(plan["items"], [])

    def test_script_stage_enforces_channel_scope_dedup_during_broadcast(self) -> None:
        from apps.creator_facebook.facebook_pipeline.script_stage import download_dedup_and_transcribe_fb
        from shared.core.dedup.video_vector_dedup import VideoVectorMatchResult

        video = {
            "video_id": "vid_bc_1",
            "url": "https://www.youtube.com/shorts/vid_bc_1",
            "caption": "Test caption",
            "pre_downloaded": {"path": "/tmp/fake_vid.mp4", "hash": "abc", "title": ""},
            "pre_transcript": "test transcript",
            "allow_cross_channel_broadcast": True,
        }
        source = {
            "source_type": "youtube",
            "source_name": "YouTube",
            "id_tiktok": "gbn.car.24h",
        }
        seen_kwargs: dict[str, object] = {}

        def _fake_check(path, **kwargs):
            seen_kwargs.update(kwargs)
            return (
                VideoVectorMatchResult(
                    is_duplicate=True,
                    similarity=0.98,
                    matched_url="https://www.tiktok.com/@a/video/1",
                    matched_channel="gbn.car.24h",
                    reason="Trùng hình ảnh Video 98%",
                ),
                {"vector": [1.0]},
            )

        with patch(
            "apps.creator_facebook.facebook_pipeline.script_stage.check_duplicate_video_vector",
            side_effect=_fake_check,
        ):
            out = download_dedup_and_transcribe_fb(
                video,
                source,
                is_vnego_source=True,
                keep_all=False,
                check_hash_exists_fn=lambda _h, _s: False,
            )
        self.assertEqual(out["status"], "duplicate")
        self.assertEqual(seen_kwargs.get("scope"), "channel")
        self.assertEqual(seen_kwargs.get("channel_id"), "gbn.car.24h")

    def test_run_youtube_repurpose_skips_immediately_when_sheet_already_has_row(self) -> None:
        fake_plan = {
            "total_scanned": 1,
            "total_candidates": 1,
            "by_target": {"gbn.car.24h": 1},
            "items": [
                {
                    "video_id": "vid_sheet_dup",
                    "url": "https://www.youtube.com/shorts/vid_sheet_dup",
                    "source_id": "yt_1",
                    "source_name": "Tin nhanh",
                    "title_vi": "Xe điện đỗ chắn đường",
                    "orig_title": "Electric car",
                    "hook_vi": "Chủ xe điện đỗ chắn lối đi",
                    "upload_date": "20261220",
                    "duration": 25.0,
                    "thumbnail": "",
                    "from_channels": ["tintucthammy24h"],
                    "target_channel": "gbn.car.24h",
                    "confidence": 0.85,
                    "method": "rule_scored",
                    "is_default_fallback": False,
                    "reason": "Khớp chủ đề Tin tức xe hơi 24h",
                    "age_days": 8.0,
                }
            ],
        }
        recorded: list[dict] = []
        with (
            patch.object(repurpose, "plan_youtube_repurpose_candidates", return_value=fake_plan),
            patch.object(repurpose, "load_youtube_sources", return_value=[]),
            patch.object(repurpose, "resolve_available_channels_for_youtube", return_value=["gbn.car.24h"]),
            patch.object(
                repurpose,
                "claim_youtube_processing_slot",
                return_value=("claimed", ["gbn.car.24h"], 0),
            ),
            patch.object(repurpose, "release_youtube_processing_slot"),
            patch.object(repurpose, "is_youtube_video_processed", return_value=False),
            patch.object(repurpose, "_check_sheet_duplicate_for_channel", return_value=123),
            patch.object(repurpose, "record_youtube_history", side_effect=recorded.append),
            patch.object(repurpose, "download_youtube_short") as mock_dl,
            patch("apps.creator_facebook.fb_pipeline.FBNewsPipeline"),
        ):
            stats = repurpose.run_youtube_repurpose(target_channels=["gbn.car.24h"], limit=5)

        self.assertEqual(stats["success"], 0)
        self.assertEqual(stats["skipped"], 1)
        mock_dl.assert_not_called()
        self.assertEqual(len(recorded), 1)
        self.assertEqual(recorded[0]["status"], "duplicate")
        self.assertEqual(recorded[0]["target_channel"], "gbn.car.24h")

    def test_publish_stage_never_resets_existing_sheet_row_when_deduplicated(self) -> None:
        from types import SimpleNamespace

        from apps.creator_facebook.facebook_pipeline.publish_stage import publish_or_stage_fb_video

        fake_qa = SimpleNamespace(duration=15.0, to_dict=lambda: {"verdict": "PASS"})
        fake_lifecycle = SimpleNamespace(advance=lambda _s: None)
        fake_scope = SimpleNamespace(passed=True, decision="PASS", primary_category="domestic_life", reason="")

        with tempfile.TemporaryDirectory() as tmpdir:
            work_dir = os.path.join(tmpdir, "job_x")
            os.makedirs(work_dir, exist_ok=True)
            final_mp4 = os.path.join(work_dir, "final.mp4")
            Path(final_mp4).write_bytes(b"fake")

            with (
                patch("shared.core.video.video_qa.upload_verdict", return_value="PASS"),
                patch("shared.core.editorial.domestic_scope.evaluate_final_publish_scope", return_value=fake_scope),
                patch("shared.modules.upload_drive.upload_video_to_drive", return_value="https://drive.google.com/file/d/123"),
                patch("apps.creator_facebook.facebook_pipeline.publish_stage.append_fb_quality_log"),
                patch(
                    "shared.services.sheet_api.save_to_sheet",
                    return_value={"status": "success", "row": 88, "deduplicated": True},
                ),
                patch("shared.services.sheet_api.update_final_result") as mock_update_final,
            ):
                res = publish_or_stage_fb_video(
                    lifecycle=fake_lifecycle,
                    source={"source_type": "youtube", "source_name": "YT", "id_tiktok": "gbn.car.24h"},
                    video={"video_id": "vid_dup_sheet", "url": "https://www.youtube.com/shorts/vid_dup_sheet", "_caller_owns_download": True},
                    dl={"path": final_mp4},
                    ai_result={"title_tiktok": "Xe điện", "hook": "Xe điện", "script_voice": "Nội dung"},
                    final_path=final_mp4,
                    work_dir=work_dir,
                    job_id="x",
                    qa_result=fake_qa,
                    quality_score=9,
                    caption="Xe điện",
                    target_tiktok_id="gbn.car.24h",
                    computed_video_sig=None,
                    hook_then_original=False,
                    edit_mode="intro_frame_body_clean_ai_voice",
                    have_frame=False,
                    detected_competitor_frame=False,
                    record_id=None,
                    finalize_video_record_fn=lambda *a, **k: None,
                )

        self.assertEqual(res, "duplicate")
        mock_update_final.assert_not_called()

    def test_repurpose_preview_cache_reuses_and_invalidates_on_history_change(self) -> None:
        all_chs = ["Adsupnews", "adsup_sport", "gbn.car.24h", "tintucthammy24h"]
        old_ts = (datetime.now(VN_TZ) - timedelta(days=5)).isoformat()
        row1 = {
            "source_id": "yt_1",
            "source_name": "Tin nhanh",
            "video_id": "vid_cache_car",
            "url": "https://www.youtube.com/shorts/vid_cache_car",
            "title": "Xe điện VinFast đỗ chắn lối đi",
            "target_channel": "tintucthammy24h",
            "status": "done",
            "processed_at": old_ts,
        }
        row2 = {
            "source_id": "yt_1",
            "source_name": "Tin nhanh",
            "video_id": "vid_cache_sport",
            "url": "https://www.youtube.com/shorts/vid_cache_sport",
            "title": "Thanh niên cọc tính khi chơi Pickleball thua",
            "target_channel": "tintucthammy24h",
            "status": "done",
            "processed_at": old_ts,
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            hist_path = Path(tmpdir) / "youtube_history.json"
            hist_path.write_text(json.dumps([row1], ensure_ascii=False), encoding="utf-8")
            ledger_path = Path(tmpdir) / "production_ledger.jsonl"
            ledger_path.write_text("", encoding="utf-8")
            story_path = Path(tmpdir) / "story_fingerprints.json"
            story_path.write_text("[]", encoding="utf-8")

            repurpose._REPURPOSE_CACHE.clear()
            with (
                patch.object(repurpose._yt_cfg, "HISTORY_PATH", str(hist_path)),
                patch.object(repurpose, "DEFAULT_STORY_STORE_PATH", str(story_path)),
                patch.object(repurpose, "resolve_data_file", return_value=ledger_path),
                patch.object(repurpose, "load_youtube_history", side_effect=lambda: json.loads(hist_path.read_text(encoding="utf-8"))),
                patch.object(repurpose, "_compute_repurpose_base_scan", wraps=repurpose._compute_repurpose_base_scan) as spy_scan,
            ):
                r1 = repurpose.plan_youtube_repurpose_candidates(
                    target_channels=all_chs,
                    all_routing_channels=all_chs,
                    min_age_days=0,
                    strict_niche_only=True,
                )
                r2 = repurpose.plan_youtube_repurpose_candidates(
                    target_channels=["gbn.car.24h"],
                    all_routing_channels=all_chs,
                    min_age_days=3,
                    strict_niche_only=True,
                )
                self.assertEqual(spy_scan.call_count, 1)
                self.assertEqual([x["video_id"] for x in r1["items"]], ["vid_cache_car"])
                self.assertEqual([x["video_id"] for x in r2["items"]], ["vid_cache_car"])

                # force_refresh=True must bypass cache even when file stat has not changed
                repurpose.plan_youtube_repurpose_candidates(
                    target_channels=all_chs,
                    all_routing_channels=all_chs,
                    min_age_days=0,
                    strict_niche_only=True,
                    force_refresh=True,
                )
                self.assertEqual(spy_scan.call_count, 2)

                # Updating history file (size & mtime) must automatically invalidate cache
                hist_path.write_text(json.dumps([row1, row2], ensure_ascii=False), encoding="utf-8")
                r3 = repurpose.plan_youtube_repurpose_candidates(
                    target_channels=all_chs,
                    all_routing_channels=all_chs,
                    min_age_days=0,
                    strict_niche_only=True,
                )
                self.assertEqual(spy_scan.call_count, 3)
                self.assertEqual({x["video_id"] for x in r3["items"]}, {"vid_cache_car", "vid_cache_sport"})

    def test_story_channel_index_and_sparse_cosine_match_exact_compare(self) -> None:
        from shared.core.dedup.story_dedup import (
            StoryChannelIndex,
            _reconstruct_title_vector,
            _reconstruct_vector,
            _sparse_cosine_similarity,
            build_story_fingerprint,
            compare_story_fingerprints,
            vector_cosine_similarity,
        )

        fp_a = build_story_fingerprint(
            title="Chủ xe điện VinFast VF3 độ lại nội thất da 50 triệu tại Hà Nội",
            body="Một chủ xe điện VinFast VF3 tại Hà Nội chi 50 triệu đồng độ lại toàn bộ nội thất.",
            url="https://example.com/a",
            channel_id="gbn.car.24h",
        )
        fp_b = build_story_fingerprint(
            title="Xe điện VinFast VF3 ở Hà Nội chi 50 triệu độ full nội thất da cực chất",
            body="Chiếc VinFast VF3 tại Hà Nội được chủ nhân bỏ 50 triệu đồng nâng cấp toàn bộ ghế da.",
            url="https://example.com/b",
            channel_id="gbn.car.24h",
        )
        fp_other = build_story_fingerprint(
            title="Giải Pickleball phong trào thu hút 200 vận động viên tham dự cuối tuần",
            body="Hơn 200 tay vợt tranh tài tại sân thi đấu ngoài trời.",
            url="https://example.com/c",
            channel_id="gbn.car.24h",
        )

        # Sparse cosine must match dense numpy cosine within rounding precision
        sparse_t = _sparse_cosine_similarity(fp_a["title_vector_sparse"], fp_b["title_vector_sparse"])
        dense_t = vector_cosine_similarity(_reconstruct_title_vector(fp_a), _reconstruct_title_vector(fp_b))
        self.assertIsNotNone(sparse_t)
        self.assertAlmostEqual(float(sparse_t), dense_t, places=4)

        sparse_c = _sparse_cosine_similarity(fp_a["vector_sparse"], fp_b["vector_sparse"])
        dense_c = vector_cosine_similarity(_reconstruct_vector(fp_a), _reconstruct_vector(fp_b))
        self.assertIsNotNone(sparse_c)
        self.assertAlmostEqual(float(sparse_c), dense_c, places=4)

        # StoryChannelIndex must match compare_story_fingerprints on both duplicate and non-duplicate
        idx = StoryChannelIndex([fp_other, fp_a])
        dup_match = idx.find_duplicate(fp_b)
        self.assertIsNotNone(dup_match)
        self.assertTrue(dup_match.is_duplicate)
        self.assertTrue(compare_story_fingerprints(fp_b, fp_a).is_duplicate)
        self.assertIsNone(idx.find_duplicate(build_story_fingerprint(
            title="Món phở bò gia truyền mở bán từ 4 giờ sáng tại Nam Định",
            body="Quán ăn lâu năm thu hút thực khách địa phương.",
            url="https://example.com/d",
            channel_id="gbn.car.24h",
        )))


if __name__ == "__main__":
    unittest.main()
