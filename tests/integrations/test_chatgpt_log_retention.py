import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from shared.core.chatgpt_logger import (
    cleanup_chatgpt_temp_artifacts,
    prune_chatgpt_logs,
    save_chatgpt_log,
)


class ChatGPTLogRetentionTests(unittest.TestCase):
    def test_save_chatgpt_log_is_noop_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "chatgpt_logs"
            with (
                patch.dict(os.environ, {}, clear=False),
                patch("shared.core.runtime.chatgpt_logger.CHATGPT_LOG_DIR", str(root)),
                patch("shared.core.runtime.chatgpt_logger.HISTORY_LOG_PATH", str(root / "chatgpt_history.jsonl")),
            ):
                os.environ.pop("SAVE_CHATGPT_LOGS", None)
                saved = save_chatgpt_log(
                    "prompt",
                    "raw",
                    {"hook": "hello"},
                    id_tiktok="Adsupnews",
                    source_url="https://example.com/1",
                )
            self.assertEqual(saved, "")
            self.assertFalse(root.exists())

    def test_cleanup_chatgpt_temp_artifacts_removes_logs_and_error_screenshots(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            log_dir = base / "chatgpt_logs"
            shot_dir = base / "logs"
            log_dir.mkdir()
            shot_dir.mkdir()

            removable = [
                log_dir / "chatgpt_20261226_120000_000000_Adsupnews.json",
                log_dir / "reader_debug_123_Adsupnews.json",
                log_dir / "article_reader_debug_456_Adsupnews.json",
                log_dir / "chatgpt_history.jsonl",
                shot_dir / "chatgpt_upload_failed_123.png",
                shot_dir / "chatgpt_send_failed_456.png",
                base / "chatgpt_error.png",
            ]
            preserved = [
                shot_dir / "other_service.log",
            ]
            for path in removable + preserved:
                path.write_text("x", encoding="utf-8")

            with patch.dict(os.environ, {"SAVE_CHATGPT_LOGS": "0", "SAVE_CHATGPT_DEBUG_FILES": "0"}, clear=False):
                res = cleanup_chatgpt_temp_artifacts(
                    log_dir=log_dir,
                    screenshot_dir=shot_dir,
                    project_root=base,
                )

            self.assertEqual(res["deleted"], len(removable))
            for path in removable:
                self.assertFalse(path.exists(), f"Should be deleted: {path}")
            for path in preserved:
                self.assertTrue(path.exists(), f"Should be preserved: {path}")

    def test_prune_keeps_recent_success_failure_and_debug_budgets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def write_log(name: str, *, channel: str, status: str, mtime: int) -> None:
                path = root / name
                path.write_text(
                    json.dumps({"id_tiktok": channel, "status": status}),
                    encoding="utf-8",
                )
                os.utime(path, (mtime, mtime))

            for index in range(4):
                write_log(
                    f"chatgpt_20260101_00000{index}_000000_channel-a.json",
                    channel="channel-a",
                    status="SUCCESS",
                    mtime=100 + index,
                )
            for index in range(3):
                write_log(
                    f"chatgpt_20260101_00001{index}_000000_channel-a.json",
                    channel="channel-a",
                    status="JSON_DECODE_ERROR",
                    mtime=200 + index,
                )
            for index in range(4):
                path = root / f"reader_debug_{index}_channel-a.json"
                path.write_text("{}", encoding="utf-8")
                os.utime(path, (300 + index, 300 + index))

            result = prune_chatgpt_logs(
                force=True,
                log_dir=root,
                success_keep_per_channel=2,
                failure_keep_per_channel=1,
                reader_debug_keep_total=2,
            )

            self.assertEqual(result["deleted"], 6)
            remaining = {path.name for path in root.glob("*.json")}
            self.assertEqual(len(remaining), 5)
            self.assertIn("chatgpt_20260101_000003_000000_channel-a.json", remaining)
            self.assertIn("chatgpt_20260101_000012_000000_channel-a.json", remaining)
            self.assertIn("reader_debug_3_channel-a.json", remaining)


if __name__ == "__main__":
    unittest.main()
