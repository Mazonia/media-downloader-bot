"""
Configuration for Telegram Media Downloader
"""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _ids(name: str) -> set[int]:
    raw = os.getenv(name, "")
    return {int(x) for x in (p.strip() for p in raw.split(",")) if x.isdigit() and int(x) != 0}


BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

# Access control
#   ADMIN_USER_IDS   — may use "Save on PC" and see local paths (your own ID)
#   ALLOWED_USER_IDS — who may use the bot at all. Empty = public bot (phone delivery only,
#                      rate limited); admins are always allowed.
ADMIN_USER_IDS: set[int] = _ids("ADMIN_USER_IDS")
ALLOWED_USER_IDS: set[int] = _ids("ALLOWED_USER_IDS")

# Size thresholds
DELIVERY_THRESHOLD_MB = int(os.getenv("DELIVERY_THRESHOLD_MB", "100"))  # ask before downloading above this
MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "50"))             # Telegram bot upload limit per file
MAX_DOWNLOAD_MB = int(os.getenv("MAX_DOWNLOAD_MB", "2000"))             # hard cap per download
PUBLIC_MAX_DOWNLOAD_MB = int(os.getenv("PUBLIC_MAX_DOWNLOAD_MB", "200"))  # cap for non-admin users

# Abuse protection
MAX_CONCURRENT_DOWNLOADS = int(os.getenv("MAX_CONCURRENT_DOWNLOADS", "2"))
USER_REQUESTS_PER_HOUR = int(os.getenv("USER_REQUESTS_PER_HOUR", "20"))
DOWNLOAD_RETENTION_HOURS = int(os.getenv("DOWNLOAD_RETENTION_HOURS", "24"))  # orphaned temp files

DOWNLOAD_DIR = BASE_DIR / os.getenv("DOWNLOAD_DIR", "downloads")
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
