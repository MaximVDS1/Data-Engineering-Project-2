import json, os
from datetime import datetime, timezone

LOG_DIR = "logs"
LOG_FILE = os.path.join(LOG_DIR, "api_responses.log")
os.makedirs(LOG_DIR, exist_ok=True)

def log_api_response(classgroup: str, response_data, status: int | None = None):
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"\n[{ts}] Classgroup: {classgroup} | HTTP {status or '?'}\n")
        try:
            f.write(json.dumps(response_data, indent=2, ensure_ascii=False) + "\n")
        except Exception:
            f.write(str(response_data) + "\n")
        f.write("-" * 60 + "\n")
