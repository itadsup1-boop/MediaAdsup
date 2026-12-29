import os
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(APP_DIR)) # /home/giang-adsup/Documents/mannyAccount

sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, APP_DIR)

import time
import subprocess
from datetime import datetime
import json
from shared.services.tele_reporter import TeleReporter
from shared.services.supabase_api import SupabaseAPI

MAX_CONCURRENT_WORKERS = 2
MAX_CONCURRENT_WORKERS_HARD_LIMIT = 2
try:
    WORKER_TIMEOUT_SECONDS = max(
        300,
        int(os.getenv("MATRIX_WORKER_TIMEOUT_SECONDS", "2400")),
    )
except (TypeError, ValueError):
    WORKER_TIMEOUT_SECONDS = 2400

def get_max_concurrent_workers(schedule_config=None):
    raw_value = None
    if isinstance(schedule_config, dict):
        raw_value = schedule_config.get("max_concurrent_workers")
    if raw_value is None:
        raw_value = os.getenv("MATRIX_MAX_CONCURRENT_WORKERS", MAX_CONCURRENT_WORKERS)
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        value = MAX_CONCURRENT_WORKERS
    return max(1, min(MAX_CONCURRENT_WORKERS_HARD_LIMIT, value))

def get_active_accounts():
    try:
        local_machine_file = os.path.join(PROJECT_ROOT, "config", "local_machine.json")
        try:
            with open(local_machine_file, "r") as f:
                local_machine_id = json.load(f).get("machine_id", "1")
        except:
            local_machine_id = "1"

        accounts = SupabaseAPI.get_all_active_accounts()
        active_ids = [
            acc["tiktok_id"]
            for acc in accounts
            if acc.get("active") and str(acc.get("machine_id", "1")) == str(local_machine_id)
        ]
        return active_ids
    except Exception as e:
        print(f"❌ Lỗi khi lấy danh sách account: {e}")
        return []

def _drain_worker_console_lines(
    acc_id: str,
    console_path: str,
    offsets: dict[str, int],
    partial_buf: dict[str, str],
    *,
    flush_partial: bool = False,
) -> int:
    """Stream newly appended lines from ``worker_console.log`` straight to Hub stdout."""
    printed = 0
    if os.path.isfile(console_path):
        try:
            file_size = os.path.getsize(console_path)
            pos = offsets.get(acc_id, 0)
            if file_size < pos:
                pos = 0
            if file_size > pos:
                with open(console_path, "rb") as fh:
                    fh.seek(pos)
                    chunk = fh.read(file_size - pos)
                offsets[acc_id] = pos + len(chunk)
                text = partial_buf.get(acc_id, "") + chunk.decode("utf-8", errors="replace")
                lines = text.splitlines(keepends=True)
                remainder = ""
                for raw_line in lines:
                    if raw_line.endswith(("\n", "\r")):
                        clean = raw_line.rstrip("\r\n")
                        if clean.strip():
                            print(f"   [{acc_id}] {clean}", flush=True)
                            printed += 1
                    else:
                        remainder = raw_line
                partial_buf[acc_id] = remainder
        except OSError:
            pass
    if flush_partial:
        leftover = partial_buf.pop(acc_id, "").strip()
        if leftover:
            print(f"   [{acc_id}] {leftover}", flush=True)
            printed += 1
    return printed


def run_worker_batch(account_ids):
    processes = []
    console_paths: dict[str, str] = {}
    offsets: dict[str, int] = {}
    partial_buf: dict[str, str] = {}
    print(f"   🚀 Đang khởi động {len(account_ids)} luồng song song...", flush=True)

    for acc_id in account_ids:
        worker_script = os.path.join(PROJECT_ROOT, "shared", "core", "worker.py")
        # -u is important here: stdout is redirected to a per-account log and
        # otherwise Python buffers prints until the worker exits, making a live
        # run look frozen in both the scheduler terminal and worker log.
        cmd = [sys.executable, "-u", worker_script, acc_id]

        try:
            # Worker không được kế thừa stdout pipe của Hub. Giữ cả các
            # print() của TTS/Drive trong file riêng để tra cứu link khi cần,
            # đồng thời scheduler sẽ tail trực tiếp ra console Hub theo thời gian thực.
            console_dir = os.path.join(PROJECT_ROOT, "shared", "data", acc_id)
            os.makedirs(console_dir, exist_ok=True)
            console_path = os.path.join(console_dir, "worker_console.log")
            start_offset = os.path.getsize(console_path) if os.path.isfile(console_path) else 0
            with open(console_path, "a", encoding="utf-8") as console_file:
                p = subprocess.Popen(
                    cmd,
                    cwd=PROJECT_ROOT,
                    stdout=console_file,
                    stderr=subprocess.STDOUT,
                    close_fds=True,
                )
            console_paths[acc_id] = console_path
            offsets[acc_id] = start_offset
            partial_buf[acc_id] = ""
            processes.append((acc_id, p))
            print(f"      ▶️  Đã kích hoạt: {acc_id} (PID: {p.pid})", flush=True)
        except Exception as e:
            print(f"      ❌ Lỗi kích hoạt {acc_id}: {e}", flush=True)

    print(f"   ⏳ Đang chờ {len(processes)} luồng hoàn tất xử lý...", flush=True)
    finished_count = 0
    total = len(processes)
    started_at = time.monotonic()
    reported_finished = set()
    last_activity_at = started_at

    while finished_count < total:
        time.sleep(1)
        now = time.monotonic()
        emitted_lines = 0
        for acc_id, process in processes:
            return_code = process.poll()
            is_done = return_code is not None
            if acc_id not in reported_finished:
                emitted_lines += _drain_worker_console_lines(
                    acc_id,
                    console_paths.get(acc_id, ""),
                    offsets,
                    partial_buf,
                    flush_partial=is_done,
                )
            if is_done and acc_id not in reported_finished:
                reported_finished.add(acc_id)
                if return_code == 0:
                    print(f"      ✅ Worker hoàn tất: {acc_id} (PID: {process.pid})", flush=True)
                else:
                    print(
                        f"      ⚠️ Worker kết thúc lỗi: {acc_id} "
                        f"(PID: {process.pid}, exit={return_code})",
                        flush=True,
                    )
        if emitted_lines > 0:
            last_activity_at = now
        finished_count = len(reported_finished)
        if finished_count < total and now - last_activity_at >= 60:
            running = [acc_id for acc_id, process in processes if process.poll() is None]
            elapsed = int(now - started_at)
            print(f"   ⏳ Đang xử lý ({elapsed}s): {running}...", flush=True)
            last_activity_at = now
        if finished_count < total and time.monotonic() - started_at >= WORKER_TIMEOUT_SECONDS:
            print(
                f"   ⚠️ Batch quá thời gian cho phép ({WORKER_TIMEOUT_SECONDS}s); "
                "dừng worker còn treo để không khóa các batch sau.",
                flush=True,
            )
            for acc_id, process in processes:
                if process.poll() is None:
                    try:
                        process.terminate()
                        print(f"      🛑 Đã yêu cầu dừng worker treo: {acc_id} (PID: {process.pid})", flush=True)
                    except Exception as error:
                        print(f"      ⚠️ Không dừng được worker {acc_id}: {error}", flush=True)
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and any(
                process.poll() is None for _, process in processes
            ):
                time.sleep(1)
            for acc_id, process in processes:
                _drain_worker_console_lines(
                    acc_id,
                    console_paths.get(acc_id, ""),
                    offsets,
                    partial_buf,
                    flush_partial=True,
                )
                if process.poll() is None:
                    try:
                        process.kill()
                        print(f"      🛑 Đã kill worker vẫn còn treo: {acc_id} (PID: {process.pid})", flush=True)
                    except Exception:
                        pass
            break

    print(f"   ✅ Đợt chạy này đã hoàn tất ({finished_count}/{total} worker kết thúc).", flush=True)

def start_schedule_loop():
    print("="*60)
    print(f"🤖 MATRIX SCHEDULER - FULL CLOUD (SUPABASE)")
    print(f"⚡ Max Concurrent Workers: {MAX_CONCURRENT_WORKERS_HARD_LIMIT}")
    print("="*60)

    last_run_time = ""

    while True:
        try:
            now = datetime.now()
            current_hhmm = now.strftime("%H:%M")

            sch_config = SupabaseAPI.get_system_config("schedule_config") or {}
            crawl_times = sch_config.get("crawl_times", [])
            max_workers = get_max_concurrent_workers(sch_config)

            if current_hhmm in crawl_times and current_hhmm != last_run_time:
                sys.stdout.write("\033[K")
                print(f"\n⏰ [TRIGGER] Đã đến giờ chạy theo lịch Supabase: {current_hhmm}")
                last_run_time = current_hhmm

                active_ids = get_active_accounts()

                if not active_ids:
                    print("   ⚠️ Không có tài khoản nào đang Active trên Supabase.")
                else:
                    print(f"   📋 Danh sách chạy: {active_ids}")

                    total_accs = len(active_ids)
                    for i in range(0, total_accs, max_workers):
                        batch = active_ids[i : i + max_workers]
                        total_batches = (total_accs + max_workers - 1) // max_workers
                        print(f"\n   📦 [BATCH] Chạy nhóm {i//max_workers + 1}/{total_batches}: {batch}")
                        run_worker_batch(batch)
                        if i + max_workers < total_accs:
                            print("   💤 Nghỉ 10s trước khi chạy nhóm tiếp theo...")
                            time.sleep(10)

                print(f"\n🏁 [SESSION DONE] Đã chạy xong lịch trình {current_hhmm}\n")
                try:
                    TeleReporter.send_summary_report(current_hhmm)
                except Exception as e:
                    print(f"   ⚠️ Lỗi khi gửi báo cáo Tele: {e}")
            if now.second % 10 == 0:
                print(f"⏳ [{current_hhmm}] Đang chờ lịch (Lịch trên DB: {crawl_times})...", end="\r", flush=True)
            time.sleep(1)
        except KeyboardInterrupt:
            print("\n🛑 Đã dừng thủ công.")
            break
        except Exception as e:
            print(f"\n❌ Lỗi Scheduler Main Loop: {e}")
            time.sleep(5)

if __name__ == "__main__":
    start_schedule_loop()
