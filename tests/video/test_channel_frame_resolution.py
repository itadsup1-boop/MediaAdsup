"""Regression tests for channel frame resolution, disabled frame_content guard, and outro-only trimming."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from apps.creator_facebook.facebook_pipeline import render_stage
from apps.creator_facebook.facebook_pipeline.render_stage import (
    _resolve_outro_only_trim_end,
    dispatch_fb_render_and_qa,
)
from apps.creator_vnego import vnego_pipeline
from apps.creator_youtube import youtube_pipeline
from shared.core.video.edit_mode_config import (
    is_channel_frame_disabled,
    resolve_channel_body_brand_frame,
    resolve_channel_frame_paths,
    resolve_channel_intro_frame,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _write_fake_png(path: Path, tag: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + tag)


class TestChannelFrameResolution(unittest.TestCase):
    def test_disabled_frame_content_never_leaks_even_when_stale_file_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            ch_dir = root / "assets" / "channels" / "showbiz124h"
            intro_file = ch_dir / "frame_intro.png"
            stale_content_file = ch_dir / "frame_content.png"
            global_adsup_frame = root / "assets" / "frame.png"

            _write_fake_png(intro_file, b"SHOWBIZ_INTRO")
            _write_fake_png(stale_content_file, b"WRONG_THAM_MY")
            _write_fake_png(global_adsup_frame, b"GLOBAL_ADSUP")
            (ch_dir / "config.json").write_text(
                json.dumps(
                    {
                        "frame_intro_name": "SHOWBIZ.png",
                        "frame_content_name": "24h  tham  my fr.png",
                        "frame_intro_disabled": False,
                        "frame_content_disabled": True,
                        "has_frame_intro": True,
                        "has_frame_content": False,
                    }
                ),
                encoding="utf-8",
            )

            self.assertFalse(is_channel_frame_disabled("showbiz124h", "intro", project_root=tmpdir))
            self.assertTrue(is_channel_frame_disabled("showbiz124h", "content", project_root=tmpdir))

            intro_path, content_path = resolve_channel_frame_paths("showbiz124h", project_root=tmpdir)
            self.assertEqual(intro_path, str(intro_file))
            self.assertEqual(content_path, "")

            # Body brand-frame fallback must skip stale frame_content.png & global assets/frame.png
            # and fall back to the channel's own frame_intro.png.
            body_frame = resolve_channel_body_brand_frame(
                "showbiz124h",
                source_content_frame=str(stale_content_file),
                source_title_frame=str(intro_file),
                fallback_frame=str(global_adsup_frame),
                project_root=tmpdir,
            )
            self.assertEqual(body_frame, str(intro_file))

            # When caller asks for a distinct content frame only (allow_intro_fallback=False),
            # must return "" instead of falling back to global assets/frame.png.
            distinct_body = resolve_channel_body_brand_frame(
                "showbiz124h",
                source_content_frame="",
                source_title_frame=str(intro_file),
                fallback_frame=str(global_adsup_frame),
                allow_intro_fallback=False,
                project_root=tmpdir,
            )
            self.assertEqual(distinct_body, "")

            # Intro resolver prefers channel's own frame_intro.png over global assets/frame.png
            # even when source_title_frame is empty (e.g. Facebook Page/Group sources).
            resolved_intro = resolve_channel_intro_frame(
                "showbiz124h",
                source_title_frame="",
                fallback_frame=str(global_adsup_frame),
                project_root=tmpdir,
            )
            self.assertEqual(resolved_intro, str(intro_file))

    def test_enabled_frame_content_is_used_normally(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            ch_dir = root / "assets" / "channels" / "custom_ch"
            intro_file = ch_dir / "frame_intro.png"
            content_file = ch_dir / "frame_content.png"
            _write_fake_png(intro_file, b"INTRO")
            _write_fake_png(content_file, b"CONTENT")
            (ch_dir / "config.json").write_text(
                json.dumps(
                    {
                        "frame_intro_disabled": False,
                        "frame_content_disabled": False,
                        "has_frame_intro": True,
                        "has_frame_content": True,
                    }
                ),
                encoding="utf-8",
            )

            intro_path, content_path = resolve_channel_frame_paths("custom_ch", project_root=tmpdir)
            self.assertEqual(intro_path, str(intro_file))
            self.assertEqual(content_path, str(content_file))

            body_frame = resolve_channel_body_brand_frame("custom_ch", project_root=tmpdir)
            self.assertEqual(body_frame, str(content_file))

    def test_youtube_and_vnego_source_builders_respect_frame_content_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            ch_dir = root / "assets" / "channels" / "showbiz124h"
            intro_file = ch_dir / "frame_intro.png"
            stale_content_file = ch_dir / "frame_content.png"
            _write_fake_png(intro_file, b"SHOWBIZ_INTRO")
            _write_fake_png(stale_content_file, b"WRONG_THAM_MY")
            (ch_dir / "config.json").write_text(
                json.dumps(
                    {
                        "frame_content_disabled": True,
                        "has_frame_intro": True,
                        "has_frame_content": False,
                    }
                ),
                encoding="utf-8",
            )

            with patch.object(youtube_pipeline, "PROJECT_ROOT", tmpdir):
                yt_src = youtube_pipeline._build_channel_source_dict(
                    "showbiz124h",
                    {"id": "yt_1", "name": "YANNews", "edit_mode": "hook_then_original"},
                    {"url": "https://www.youtube.com/shorts/1sYHA4Hs9mE"},
                )
            self.assertEqual(yt_src["title_frame_path"], str(intro_file))
            self.assertEqual(yt_src["content_frame_path"], "")

            with patch.object(vnego_pipeline, "PROJECT_ROOT", tmpdir):
                vn_src = vnego_pipeline._resolve_channel_source_dict(
                    "showbiz124h",
                    {"url": "https://vnexpress.net/vne-go/1", "source_portal": "vnego"},
                    "hook_then_original",
                )
            self.assertEqual(vn_src["title_frame_path"], str(intro_file))
            self.assertEqual(vn_src["content_frame_path"], "")

    def test_outro_only_trim_helper_matches_1sYHA4Hs9mE_and_guards_mid_or_ai_frames(self) -> None:
        # 1sYHA4Hs9mE exact case: 2.5s outro card at end of 64.63s video, AI saw no full frame
        self.assertEqual(
            _resolve_outro_only_trim_end(
                {"have_frame_ai": False, "frame_intervals": [[61.25, 63.75]]},
                64.63,
            ),
            61.1,
        )
        # Mid-video intervals (OegSyKEiFuY): must NOT treat as outro-only
        self.assertIsNone(
            _resolve_outro_only_trim_end(
                {"have_frame_ai": False, "frame_intervals": [[39.75, 43.0], [47.5, 50.0]]},
                109.3,
            )
        )
        # AI Vision confirmed full-duration overlay: must NOT bypass body frame cover
        self.assertIsNone(
            _resolve_outro_only_trim_end(
                {"have_frame_ai": True, "frame_intervals": [[61.25, 63.75]]},
                64.63,
            )
        )
        # Intro interval: must NOT treat as outro-only
        self.assertIsNone(
            _resolve_outro_only_trim_end(
                {"have_frame_ai": False, "frame_intervals": [[0.0, 5.0]]},
                60.0,
            )
        )

    def test_dispatch_render_trims_outro_only_and_uses_intro_frame_for_mid_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            ch_dir = root / "assets" / "channels" / "showbiz124h"
            intro_file = ch_dir / "frame_intro.png"
            stale_content_file = ch_dir / "frame_content.png"
            global_frame = root / "assets" / "frame.png"
            work_dir = root / "work"
            work_dir.mkdir()
            src_video = work_dir / "source.mp4"
            src_video.write_bytes(b"fake-mp4")
            rendered_mp4 = work_dir / "final_job1.mp4"
            rendered_mp4.write_bytes(b"fake-out-mp4")
            _write_fake_png(intro_file, b"SHOWBIZ_INTRO")
            _write_fake_png(stale_content_file, b"WRONG_THAM_MY")
            _write_fake_png(global_frame, b"GLOBAL_ADSUP")
            (ch_dir / "config.json").write_text(
                json.dumps(
                    {
                        "frame_content_disabled": True,
                        "has_frame_intro": True,
                        "has_frame_content": False,
                    }
                ),
                encoding="utf-8",
            )

            captured_calls: list[dict] = []

            def fake_edit_no_frame(
                source_video,
                hook_voice_path,
                hook_text,
                work_dir,
                job_id,
                source,
                body_frame_path="",
                body_end_sec=None,
                title_on_body=False,
                **kwargs,
            ):
                captured_calls.append(
                    {
                        "body_frame_path": body_frame_path,
                        "body_end_sec": body_end_sec,
                        "title_on_body": title_on_body,
                    }
                )
                return {"final_path": str(rendered_mp4), "source_credit_applied": True}

            fake_lifecycle = SimpleNamespace(advance=lambda stage: None)
            fake_qa = SimpleNamespace(
                passed=True,
                final_decision="PASS",
                blocking_errors=(),
                decision_reason="ok",
                freeze_intervals=(),
                freeze_frame_ok=True,
                source_comparison=None,
                to_dict=lambda: {"passed": True},
            )
            source_dict = {
                "source_type": "youtube",
                "source_name": "YANNews",
                "title_frame_path": str(intro_file),
                # Even if a legacy caller still passed the stale frame_content.png,
                # render_stage MUST ignore it because frame_content_disabled=True.
                "content_frame_path": str(stale_content_file),
            }

            with (
                patch.object(render_stage, "PROJECT_ROOT", tmpdir),
                patch.object(render_stage, "FRAME_PATH", str(global_frame)),
                patch.object(render_stage, "get_media_duration", return_value=64.63),
                patch.object(render_stage, "run_video_qa", return_value=fake_qa),
                patch.object(render_stage, "append_fb_quality_log"),
                patch("shared.core.video.video_qa.resolve_qa_upload_decision", return_value=fake_qa),
            ):
                # Case 1: 1sYHA4Hs9mE (outro-only [61.25, 63.75]) -> trim outro, NO body frame
                dispatch_fb_render_and_qa(
                    lifecycle=fake_lifecycle,
                    dl={"path": str(src_video)},
                    video={"url": "https://www.youtube.com/shorts/1sYHA4Hs9mE"},
                    source=source_dict,
                    ai_result={
                        "have_frame_ai": False,
                        "detected_competitor_frame_end_sec": None,
                        "frame_intervals": [[61.25, 63.75]],
                    },
                    hook="Hook",
                    script_voice="",
                    title="Title",
                    tone="Trung tính",
                    hook_voice_path=None,
                    script_voice_path=None,
                    work_dir=str(work_dir),
                    job_id="job1",
                    target_tiktok_id="showbiz124h",
                    quality_score=8,
                    pass_through=False,
                    title_script=False,
                    intro_frame_clean_ai=False,
                    have_frame=False,
                    channel_force_frame=False,
                    detected_competitor_frame=True,
                    cv_frame_detected=True,
                    hook_then_original=True,
                    title_only=False,
                    edit_with_frame_fn=lambda **kw: None,
                    edit_no_frame_fn=fake_edit_no_frame,
                )

                # Case 2: Mid-video intervals (OegSyKEiFuY) -> cover body with showbiz frame_intro.png
                dispatch_fb_render_and_qa(
                    lifecycle=fake_lifecycle,
                    dl={"path": str(src_video)},
                    video={"url": "https://www.youtube.com/shorts/OegSyKEiFuY"},
                    source=source_dict,
                    ai_result={
                        "have_frame_ai": False,
                        "detected_competitor_frame_end_sec": None,
                        "frame_intervals": [[20.0, 24.0]],
                    },
                    hook="Hook",
                    script_voice="",
                    title="Title",
                    tone="Trung tính",
                    hook_voice_path=None,
                    script_voice_path=None,
                    work_dir=str(work_dir),
                    job_id="job2",
                    target_tiktok_id="showbiz124h",
                    quality_score=8,
                    pass_through=False,
                    title_script=False,
                    intro_frame_clean_ai=False,
                    have_frame=False,
                    channel_force_frame=False,
                    detected_competitor_frame=True,
                    cv_frame_detected=True,
                    hook_then_original=True,
                    title_only=False,
                    edit_with_frame_fn=lambda **kw: None,
                    edit_no_frame_fn=fake_edit_no_frame,
                )

            self.assertEqual(len(captured_calls), 2)
            # Case 1: clean body + trimmed outro
            self.assertEqual(captured_calls[0]["body_frame_path"], "")
            self.assertFalse(captured_calls[0]["title_on_body"])
            self.assertEqual(captured_calls[0]["body_end_sec"], 61.1)
            # Case 2: brand frame fallback uses showbiz frame_intro.png, NOT stale frame_content.png
            self.assertEqual(captured_calls[1]["body_frame_path"], str(intro_file))
            self.assertTrue(captured_calls[1]["title_on_body"])
            self.assertIsNone(captured_calls[1]["body_end_sec"])

    def test_live_showbiz124h_assets_have_no_wrong_tham_my_content_frame(self) -> None:
        ch_dir = PROJECT_ROOT / "assets" / "channels" / "showbiz124h"
        cfg_path = ch_dir / "config.json"
        if not cfg_path.is_file():
            self.skipTest("Live showbiz124h config not present")
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertTrue(cfg.get("frame_content_disabled"))
        self.assertFalse(cfg.get("has_frame_content"))
        self.assertNotIn("tham", str(cfg.get("frame_content_name") or "").lower())
        self.assertFalse((ch_dir / "frame_content.png").exists())


if __name__ == "__main__":
    unittest.main()
