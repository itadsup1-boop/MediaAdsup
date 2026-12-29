"""Tests for TikTok source latest-video calibration snapshots (intro with frame + clean body)."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adsup_central_hub.backend.services import tiktok_source_preview as svc
from shared.core.video.ffmpeg_utils import ffmpeg_command
from shared.core.video.frame_detector import FrameDetectionResult


class TestTikTokSourcePreview(unittest.TestCase):
    def test_pick_sample_timestamps_intro_frame_and_clean_body(self) -> None:
        det = FrameDetectionResult(
            has_frame=True,
            intro_frame_end_sec=4.2,
            intervals=[(0.0, 4.2)],
            duration_sec=16.0,
            frame_mode="intro_only",
            confidence=0.92,
            reason="Phát hiện frame intro 0-4.2s",
        )
        res = svc.pick_sample_timestamps(16.0, det)
        self.assertTrue(res["intro_has_source_frame"])
        self.assertFalse(res["clean_is_fallback"])
        self.assertGreaterEqual(res["intro_sec"], 0.35)
        self.assertLess(res["intro_sec"], 4.0)
        self.assertGreater(res["clean_sec"], 4.5)
        self.assertLess(res["clean_sec"], 15.8)
        self.assertGreaterEqual(res["suggested_content_start"], 4.2)

    def test_pick_sample_timestamps_no_frame_and_full_frame(self) -> None:
        no_frame = FrameDetectionResult(has_frame=False, duration_sec=12.0, frame_mode="none")
        res_clean = svc.pick_sample_timestamps(12.0, no_frame)
        self.assertFalse(res_clean["intro_has_source_frame"])
        self.assertFalse(res_clean["clean_is_fallback"])
        self.assertGreater(res_clean["clean_sec"] - res_clean["intro_sec"], 1.0)

        full_frame = FrameDetectionResult(
            has_frame=True,
            intro_frame_end_sec=None,
            intervals=[(0.0, 14.0)],
            duration_sec=14.0,
            full_frame_mode=True,
            frame_mode="full_duration",
        )
        res_full = svc.pick_sample_timestamps(14.0, full_frame)
        self.assertTrue(res_full["intro_has_source_frame"])
        self.assertTrue(res_full["clean_is_fallback"])
        self.assertGreater(res_full["clean_sec"] - res_full["intro_sec"], 1.0)

    def test_capture_extracts_both_jpegs_cleans_mp4_and_caches(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cache_root = Path(tmpdir) / "cache"
            src_mp4 = Path(tmpdir) / "sample_source.mp4"
            # Generate a tiny 6-second 360x640 test MP4 with ffmpeg
            cmd = ffmpeg_command(
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=duration=6:size=360x640:rate=15",
                "-pix_fmt",
                "yuv420p",
                str(src_mp4),
            )
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr[-400:])

            copied_paths: list[str] = []

            def fake_download(_url: str, target_dir: str, candidate=None):
                dst = os.path.join(target_dir, "dl.mp4")
                Path(dst).write_bytes(src_mp4.read_bytes())
                copied_paths.append(dst)
                return {"original": dst, "ai_studio": dst}

            fake_det = FrameDetectionResult(
                has_frame=True,
                intro_frame_end_sec=2.2,
                intervals=[(0.0, 2.2)],
                duration_sec=6.0,
                frame_mode="intro_only",
            )
            source_url = "https://www.tiktok.com/@auto5.vn"
            with (
                patch(
                    "shared.modules.video_handler.get_channel_video_candidates",
                    return_value=[{"url": "https://www.tiktok.com/@auto5.vn/video/123", "video_id": "123", "title": "Test Car"}],
                ) as mock_crawl,
                patch("shared.modules.video_handler.download_tiktok_video", side_effect=fake_download),
                patch.object(svc, "detect_competitor_frame_timeline", return_value=fake_det),
            ):
                first = svc.capture_tiktok_source_preview(source_url, force=False, cache_root=cache_root)
                self.assertTrue(first["exists"])
                self.assertEqual(first["width"], 360)
                self.assertEqual(first["height"], 640)
                self.assertTrue(first["intro_image_url"].startswith("/api/tiktok/source-sample/image/"))
                self.assertTrue(first["clean_image_url"].startswith("/api/tiktok/source-sample/image/"))
                self.assertEqual(mock_crawl.call_count, 1)
                # Temporary downloaded MP4 must be deleted immediately after extraction
                self.assertEqual(len(copied_paths), 1)
                self.assertFalse(os.path.exists(copied_paths[0]))

                # Cached image resolution & path-traversal safety
                key = first["source_key"]
                self.assertIsNotNone(svc.resolve_preview_image_path(key, "intro", cache_root=cache_root))
                self.assertIsNotNone(svc.resolve_preview_image_path(key, "clean", cache_root=cache_root))
                self.assertIsNone(svc.resolve_preview_image_path("../etc", "intro", cache_root=cache_root))
                self.assertIsNone(svc.resolve_preview_image_path(key, "other", cache_root=cache_root))

                # Second call without force reuses cache without re-crawling
                second = svc.capture_tiktok_source_preview(source_url, force=False, cache_root=cache_root)
                self.assertTrue(second["exists"])
                self.assertEqual(mock_crawl.call_count, 1)

                # Third call with force=True re-captures fresh
                third = svc.capture_tiktok_source_preview(source_url, force=True, cache_root=cache_root)
                self.assertTrue(third["exists"])
                self.assertEqual(mock_crawl.call_count, 2)

    def test_api_endpoints_serve_cached_and_captured_samples(self) -> None:
        from fastapi.testclient import TestClient

        from adsup_central_hub.backend.core.auth_service import create_session_token, ensure_auth_store
        from adsup_central_hub.backend.main import app

        with tempfile.TemporaryDirectory() as tmp:
            cache_root = Path(tmp) / "previews"
            source_url = "https://www.tiktok.com/@auto5.vn"
            key = svc.source_preview_key(source_url)
            folder = cache_root / key
            folder.mkdir(parents=True, exist_ok=True)
            fake_jpg = b"\xff\xd8\xff\xe0" + b"0" * 1024 + b"\xff\xd9"
            (folder / "intro.jpg").write_bytes(fake_jpg)
            (folder / "clean.jpg").write_bytes(fake_jpg)
            (folder / "meta.json").write_text(
                '{"video_id":"123","title":"Xe mới","width":1080,"height":1920,"duration":15.0,"intro_sec":1.2,"clean_sec":7.5,"intro_has_source_frame":true}',
                encoding="utf-8",
            )

            with (
                patch.dict(
                    os.environ,
                    {
                        "HUB_USERS_DB_PATH": os.path.join(tmp, "hub_users.json"),
                        "HUB_AUTH_SECRET_PATH": os.path.join(tmp, ".hub_auth_secret"),
                        "ADMIN_USERNAME": "admin",
                    },
                ),
                patch.object(svc, "CACHE_ROOT", cache_root),
            ):
                ensure_auth_store()
                token = create_session_token("admin", role="admin", token_version=1)
                client = TestClient(app)
                headers = {"Authorization": f"Bearer {token}"}

                r_meta = client.get("/api/tiktok/source-sample", params={"source_url": source_url}, headers=headers)
                self.assertEqual(r_meta.status_code, 200)
                data = r_meta.json()
                self.assertTrue(data["exists"])
                self.assertEqual(data["intro_sec"], 1.2)
                self.assertEqual(data["clean_sec"], 7.5)

                r_img = client.get(f"/api/tiktok/source-sample/image/{key}/intro", headers=headers)
                self.assertEqual(r_img.status_code, 200)
                self.assertEqual(r_img.headers["content-type"], "image/jpeg")
                self.assertEqual(r_img.content, fake_jpg)

                r_bad = client.get(f"/api/tiktok/source-sample/image/{key}/invalid", headers=headers)
                self.assertEqual(r_bad.status_code, 404)


if __name__ == "__main__":
    unittest.main()
