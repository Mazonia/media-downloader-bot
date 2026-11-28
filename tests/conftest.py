import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="media_dl_tests_"))
os.environ.update({
    "TELEGRAM_BOT_TOKEN": "",
    "ADMIN_USER_IDS": "1",
    "ALLOWED_USER_IDS": "1,2",
    "DOWNLOAD_DIR": str(_TMP / "downloads"),
    "USER_REQUESTS_PER_HOUR": "3",
})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
