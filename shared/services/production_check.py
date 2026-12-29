"""Read-only Google receipt checks for the production dashboard."""
import json
import os
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]

from shared.core.production_ledger import load_production_ledger
from shared.services.sheet_api import DEFAULT_FACEBOOK_SHEET_URL
from dotenv import dotenv_values

VN = timezone(timedelta(hours=7))


def drive_id(link):
    match = re.search(r"(?:/d/|[?&]id=)([\w-]+)", str(link))
    return match.group(1) if match else ""


def sheet_check(row, data):
    if data.get("status") != "success" or str(data.get("row")) != str(row["sheet_row"]):
        return "unknown"
    if str(data.get("tiktok_id", "")).strip().lstrip("@").lower() != row["channel_id"].lower().lstrip("@"):
        return "channel_mismatch"
    if not drive_id(data.get("file_path")) or drive_id(data["file_path"]) != drive_id(row["drive_link"]):
        return "link_mismatch"
    return "ok"


def audit(day):
    from shared.modules.upload_drive import authenticate_google_drive, TOKEN_FILE

    env = dotenv_values(ROOT / ".env")
    url = env.get("GOOGLE_SHEET_URL") or env.get("SHEET_URL") or DEFAULT_FACEBOOK_SHEET_URL
    rows = [r for r in load_production_ledger() if r.get("drive_link") and r.get("sheet_row")
            and datetime.fromisoformat(r["created_at"]).astimezone(VN).date() == day]
    try:
        service = authenticate_google_drive() if os.path.isfile(TOKEN_FILE) else None
    except Exception as exc:
        print("Drive unavailable", type(exc).__name__)
        service = None

    def check_sheet(row):
        try:
            response = requests.post(url, json={"action": "read", "row": int(row["sheet_row"]),
                                                "sheet_name": "tổng"}, timeout=35)
            response.raise_for_status()
            return sheet_check(row, response.json())
        except Exception:
            return "unknown"

    def check_file(row):
        file_id = drive_id(row["drive_link"])
        if not service or not file_id:
            return "unknown"
        try:
            file = service.files().get(fileId=file_id, fields="id,trashed,size,mimeType",
                                       supportsAllDrives=True).execute(num_retries=1)
            if file.get("trashed"):
                return "trashed"
            return "ok" if int(file.get("size", 0)) and file.get("mimeType", "").startswith("video/") else "check_file"
        except Exception as exc:
            return "not_visible" if getattr(getattr(exc, "resp", None), "status", None) == 404 else "unknown"

    with ThreadPoolExecutor(3) as pool:
        sheets = [pool.submit(check_sheet, row) for row in rows]
        files = [check_file(row) for row in rows]
    result = [{"id": r["content_id"], "source": r["source_type"], "row": r["sheet_row"],
               "channel": r["channel_id"], "drive": f, "sheet": s.result()} for r, f, s in zip(rows, files, sheets)]
    path = ROOT / "data" / "logs" / f"production_check_{day}.json"
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"checked_at": datetime.now(VN).isoformat(timespec="seconds"), "rows": result}))
    tmp.replace(path)
    return dict(Counter("verified" if r["drive"] == r["sheet"] == "ok" else "check_required" for r in result))


