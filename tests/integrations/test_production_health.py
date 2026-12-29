import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from shared.core.runtime.production_health import snapshot, note_run, watermark_evidence
from shared.core.runtime.production_stats import get_live_production_stats
from shared.services.production_check import sheet_check


class TestProductionHealth(unittest.TestCase):
    def test_stats_receipts_dedupe_timezone_and_permissions(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / "data/logs"
            folder.mkdir(parents=True)
            row = dict(created_at="2026-12-25T18:00:00+00:00", channel_id="one", source_url="url",
                       drive_link="link", sheet_row=3, source_type="youtube")
            rows = [row, row, dict(row, channel_id="two", drive_link="file", source_type="vnego")]
            (folder / "production_ledger.jsonl").write_text("\n".join(map(json.dumps, rows)))
            event = dict(ts="2026-12-26T08:00:00+07:00", channel_id="one", source_type="youtube",
                         item_id="url", st="failed", error_code="WATERMARK_DETECTED")
            (folder / "quality_log.jsonl").write_text("\n".join(map(json.dumps, [
                event, dict(event, item_id="pending"), dict(event, item_id="pending")])))
            with patch("shared.core.runtime.production_stats._today_bounds_vn", return_value=("2026-12-26", "")), patch.dict(os.environ, {"SUPABASE_URL": ""}):
                data = get_live_production_stats(root)
                self.assertEqual(data["today"]["total"], 2)
                self.assertEqual(data["today"]["youtube"], 1)
                self.assertEqual(data["health"]["sources"]["youtube"]["review"], 1)
                mine = get_live_production_stats(root, allowed_channels={"one"})
                self.assertEqual(mine["today"]["total"], 1)
                self.assertEqual(mine["all_time"]["vnego"], 0)

    def test_alert_resets_after_success(self):
        from datetime import datetime
        from shared.core.runtime.production_health import VN
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"PRODUCTION_RUNS_DIR":root+"/data/logs"}):
            day = str(datetime.now(VN).date())
            for _ in range(3):
                note_run("tiktok", "a", 0, "one")
            self.assertEqual(snapshot(root, day)[3]["alerts"][0]["runs"], 3)
            self.assertFalse(snapshot(root, day, {"two"})[3]["alerts"])
            note_run("tiktok", "a", 1, "one")
            self.assertFalse(snapshot(root, day)[3]["alerts"])

    def test_sheet_matching(self):
        item = dict(sheet_row=5, channel_id="One", drive_link="https://drive.google.com/file/d/abcd/view")
        data = dict(status="success", row=5, tiktok_id="@one", file_path="https://drive.google.com/open?id=abcd")
        self.assertEqual(sheet_check(item, data), "ok")
        self.assertEqual(sheet_check(item, dict(data, file_path="")), "link_mismatch")
        self.assertEqual(sheet_check(item, dict(data, tiktok_id="other")), "channel_mismatch")

    def test_deeper_scan_does_not_raise_publish_limit(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"shared"))
        from shared.core.tiktok_pipeline import crawl_stage
        old = {"title_key":"old","url":"old"}
        extra = [{"url":str(i),"title_key":str(i)} for i in range(6)]
        with patch.object(crawl_stage,"get_channel_video_candidates", side_effect=[[old],[old,*extra]]) as scan, patch.object(crawl_stage,"rank_candidates", side_effect=lambda items,*a,**kw:items):
            batch, selected = crawl_stage.fetch_and_rank_channel_candidates(Mock(), "source", 3,
                {"crawled_video_titles":["old"]}, set(), {"2"}, {}, False)
            self.assertEqual(len(selected), 3)
            self.assertEqual(len(batch), 5)
            self.assertEqual(scan.call_args.kwargs["limit"],15)

    def test_watermark_evidence(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            movie = tmp + "/short.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=320x180:d=2",movie],check=True)
            path = watermark_evidence(movie, Mock(duration=2, blocking_errors=["WATERMARK_DETECTED"]), "one", tmp)
            self.assertTrue(Path(path).is_file())
