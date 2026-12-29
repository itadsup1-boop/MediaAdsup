"""Read-only remote audit of a Vietnam production day. Store only local verdicts."""
import argparse
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.services.production_check import VN, audit


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=str(datetime.now(VN).date()))
    print(audit(datetime.strptime(parser.parse_args().date, "%Y-%m-%d").date()))
