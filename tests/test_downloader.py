"""Tests for the media downloader bot: SSRF guard, access control, sizing and cleanup."""

import asyncio
import os
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import config
from downloader import MediaDownloader
from security import RateLimiter, is_allowed, is_admin, is_public_ip, is_safe_public_url


def _resolver(mapping):
    return lambda host: mapping[host]


# ── SSRF guard ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("url", [
    "http://localhost:8080/api/close-all",
    "http://127.0.0.1:8080/",
    "http://192.168.1.1/admin",
    "http://169.254.169.254/latest/meta-data/",
    "http://[::1]/",
    "http://10.0.0.5/",
    "file:///C:/Windows/win.ini",
    "ftp://example.com/x",
    "https://user:pass@youtube.com/watch?v=x",
    "http://printer.local/",
])
def test_internal_or_unsafe_urls_rejected(url):
    resolver = _resolver({"localhost": ["127.0.0.1"], "127.0.0.1": ["127.0.0.1"], "192.168.1.1": ["192.168.1.1"],
                          "169.254.169.254": ["169.254.169.254"], "::1": ["::1"], "10.0.0.5": ["10.0.0.5"],
                          "youtube.com": ["142.250.0.1"], "example.com": ["93.184.216.34"]})
    ok, _ = is_safe_public_url(url, resolver=resolver)
    assert not ok


def test_dns_pointing_to_private_ip_rejected():
    ok, reason = is_safe_public_url("https://evil.example/", resolver=_resolver({"evil.example": ["10.1.2.3"]}))
    assert not ok and "Private" in reason


def test_public_url_accepted():
    ok, _ = is_safe_public_url("https://www.youtube.com/watch?v=abc",
                               resolver=_resolver({"www.youtube.com": ["142.250.0.1", "2a00:1450::1"]}))
    assert ok


def test_ipv4_mapped_ipv6_loopback_is_not_public():
    assert not is_public_ip("::ffff:127.0.0.1")
    assert is_public_ip("8.8.8.8")


# ── access control ───────────────────────────────────────────────────────

def test_roles():
    assert is_admin(1) and not is_admin(2)
    assert is_allowed(1) and is_allowed(2) and not is_allowed(3)


def test_rate_limiter_window():
    rl = RateLimiter(2, window_seconds=10)
    assert rl.allow(5, now=0) and rl.allow(5, now=1)
    assert not rl.allow(5, now=2)
    assert rl.allow(5, now=12)


def test_unauthorized_user_cannot_trigger_probe():
    import bot
    upd = MagicMock()
    upd.effective_user.id = 99
    upd.callback_query = None
    upd.message.text = "https://www.youtube.com/watch?v=x"
    upd.effective_message.reply_text = AsyncMock()
    with patch.object(MediaDownloader, "get_info_and_resolutions") as probe:
        asyncio.run(bot.handle_url_message(upd, MagicMock()))
        probe.assert_not_called()


def test_non_admin_cannot_save_on_pc(tmp_path):
    import bot
    f = tmp_path / "vid_x.mp4"
    f.write_bytes(b"0" * 10)
    query = MagicMock()
    query.edit_message_text = AsyncMock()
    query.message.reply_video = AsyncMock()
    with patch.object(MediaDownloader, "download_video_at_resolution", return_value=(f, "T", 1)):
        asyncio.run(bot.execute_download_and_store(query, 2, "https://x", "720", "server", "T"))
    query.message.reply_video.assert_awaited()       # delivered to chat instead
    texts = " ".join(str(c.args[0]) for c in query.edit_message_text.call_args_list)
    assert "Local Path" not in texts
    assert not f.exists()                            # temp file cleaned up


def test_temp_file_removed_even_if_upload_fails(tmp_path):
    import bot
    f = tmp_path / "vid_y.mp4"
    f.write_bytes(b"0" * 10)
    query = MagicMock()
    query.edit_message_text = AsyncMock()
    query.message.reply_video = AsyncMock(side_effect=RuntimeError("network"))
    with pytest.raises(RuntimeError):
        asyncio.run(bot.deliver_to_phone(query, f, "T", 1))
    assert not f.exists()


def test_session_bound_to_requesting_user():
    import bot
    bot.url_cache["abc"] = {"url": "https://x", "title": "T", "res_map": {"720": 10}, "audio_est_mb": 1,
                            "user_id": 1, "_created": time.time()}
    upd = MagicMock()
    upd.effective_user.id = 2
    upd.callback_query.data = "dl_720_abc"
    upd.callback_query.answer = AsyncMock()
    upd.callback_query.message.reply_text = AsyncMock()
    with patch.object(bot, "execute_download_and_store", new=AsyncMock()) as ex:
        asyncio.run(bot.callback_router(upd, MagicMock()))
        ex.assert_not_awaited()


# ── helpers ──────────────────────────────────────────────────────────────

def test_format_duration_handles_floats_and_hours():
    import bot
    assert bot.format_duration(65.7) == "1:05"
    assert bot.format_duration(3725) == "1:02:05"
    assert bot.format_duration(None) == "Reel/Short"


def test_split_file_parts_roundtrip(tmp_path):
    f = tmp_path / "vid_big.mp4"
    payload = os.urandom(3 * 1024 * 1024 + 123)
    f.write_bytes(payload)
    parts = MediaDownloader.split_file_for_telegram(f, max_part_size_mb=1)
    assert [p.name for p in parts][:2] == ["vid_big.mp4.001", "vid_big.mp4.002"]
    assert b"".join(p.read_bytes() for p in parts) == payload


def test_cleanup_old_files_only_removes_stale_temp_files():
    d = config.DOWNLOAD_DIR
    old, new, other = d / "vid_old.mp4", d / "aud_new.mp3", d / "keep.txt"
    for p in (old, new, other):
        p.write_bytes(b"x")
    stale = time.time() - 48 * 3600
    os.utime(old, (stale, stale))
    os.utime(other, (stale, stale))
    assert MediaDownloader.cleanup_old_files(24) == 1
    assert not old.exists() and new.exists() and other.exists()


def test_download_opts_disable_playlists_and_cap_size():
    opts = MediaDownloader._common_opts(100)
    assert opts["noplaylist"] is True and opts["max_filesize"] == 100 * 1024 * 1024
