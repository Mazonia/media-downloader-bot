"""
Telegram Media Downloader Bot with Pre-Download File Size Threshold Check.

If the estimated file size exceeds DELIVERY_THRESHOLD_MB the bot asks BEFORE
downloading whether to keep the file on the PC (admins only) or send it to the
phone.

Hardening
---------
* Access control: ALLOWED_USER_IDS / ADMIN_USER_IDS (see config.py). Only
  admins can store files on the PC or see local paths.
* SSRF protection: links resolving to localhost / LAN / cloud-metadata
  addresses are refused.
* yt-dlp runs in worker threads (the bot stays responsive), with a global
  concurrency cap, per-user hourly rate limit, hard size caps, no playlists.
* Temporary files are always cleaned up, even when an upload fails.
"""

import asyncio
import html
import os
import time
import uuid
from pathlib import Path
from typing import Optional

from loguru import logger
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import config
from downloader import MediaDownloader
from security import RateLimiter, is_admin, is_allowed, is_safe_public_url

try:  # Windows console title for Task Manager identification
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW("Telegram-Media-Downloader")
except Exception:
    pass

URL_CACHE_TTL_SECONDS = 1800
URL_CACHE_MAX = 500
url_cache: dict[str, dict] = {}
rate_limiter = RateLimiter(config.USER_REQUESTS_PER_HOUR)
_download_slots: Optional[asyncio.Semaphore] = None


def _slots() -> asyncio.Semaphore:
    global _download_slots
    if _download_slots is None:
        _download_slots = asyncio.Semaphore(max(1, config.MAX_CONCURRENT_DOWNLOADS))
    return _download_slots


def _prune_cache():
    now = time.time()
    for key in [k for k, v in url_cache.items() if now - v.get("_created", 0) > URL_CACHE_TTL_SECONDS]:
        url_cache.pop(key, None)
    while len(url_cache) > URL_CACHE_MAX:
        url_cache.pop(next(iter(url_cache)))


def _max_mb_for(user_id: int) -> int:
    return config.MAX_DOWNLOAD_MB if is_admin(user_id) else min(config.MAX_DOWNLOAD_MB, config.PUBLIC_MAX_DOWNLOAD_MB)


def format_duration(seconds) -> str:
    try:
        total = int(seconds or 0)
    except (TypeError, ValueError):
        total = 0
    if total <= 0:
        return "Reel/Short"
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _safe_remove(path: Optional[Path]):
    if path is None:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except OSError as e:
        logger.warning(f"Could not delete temp file {path}: {e}")


async def _deny(update: Update):
    uid = update.effective_user.id if update.effective_user else "unknown"
    logger.warning(f"⛔ Unauthorized downloader access from {uid}")
    if update.callback_query:
        await update.callback_query.answer("Not authorized", show_alert=True)
    elif update.effective_message:
        await update.effective_message.reply_text(
            f"⛔ This bot is private. Your user ID is <code>{uid}</code>.", parse_mode="HTML"
        )


async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update.effective_user.id):
        await _deny(update)
        return
    user_name = update.effective_user.first_name or "Friend"
    pc_line = (
        "• For files above <b>{} MB</b> you choose <i>before downloading</i> whether to keep them on the PC "
        "or send them to your phone.".format(config.DELIVERY_THRESHOLD_MB)
        if is_admin(update.effective_user.id)
        else "• Files are delivered straight to this chat (large files arrive in parts)."
    )
    text = (
        f"👋 <b>Welcome {html.escape(user_name)}!</b>\n\n"
        "🎬 <b>All-in-One Social Media Downloader Bot</b>\n\n"
        "Just send me a link from:\n"
        "• 🎵 <b>TikTok</b> • 📸 <b>Instagram</b> • ▶️ <b>YouTube</b> (up to 8K)\n"
        "• 🐦 <b>X / Twitter</b> • <b>Reddit</b> • 📌 <b>Pinterest, Facebook & 1000+ sites</b>\n\n"
        "⚙️ <b>Smart Download Control:</b>\n"
        "• Pick an exact resolution or MP3 audio.\n"
        f"{pc_line}"
    )
    await update.message.reply_text(text, parse_mode="HTML")


async def handle_url_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_allowed(user_id):
        await _deny(update)
        return

    msg_text = (update.message.text or "").strip()
    ok, reason = await asyncio.to_thread(is_safe_public_url, msg_text)
    if not ok:
        await update.message.reply_text(f"⚠️ {reason}. Please send a public media link (YouTube, TikTok, Instagram, X…).")
        return
    if not is_admin(user_id) and not rate_limiter.allow(user_id):
        await update.message.reply_text("⏳ You've reached the hourly limit. Please try again later.")
        return

    msg = await update.message.reply_text("🔍 <b>Probing media formats and file sizes...</b>", parse_mode="HTML")
    data = await asyncio.to_thread(MediaDownloader.get_info_and_resolutions, msg_text)
    if not data:
        await msg.edit_text(
            "❌ <b>Couldn't read that link.</b>\n<i>It may be private, region-locked, removed, or not a supported site.</i>",
            parse_mode="HTML",
        )
        return

    _prune_cache()
    req_id = uuid.uuid4().hex[:10]
    resolutions = data["resolutions"]
    url_cache[req_id] = {
        "url": msg_text,
        "title": data["title"],
        "res_map": {str(r["height"]): r.get("est_mb", 50) for r in resolutions},
        "audio_est_mb": data["audio_est_mb"],
        "user_id": user_id,
        "_created": time.time(),
    }

    button_rows, current_row = [], []
    for res in resolutions:
        est = res.get("est_mb", 0)
        est_txt = f" (~{est} MB)" if est > 0 else ""
        current_row.append(InlineKeyboardButton(f"🎬 {res['label']}{est_txt}", callback_data=f"dl_{res['height']}_{req_id}"))
        if len(current_row) == 2:
            button_rows.append(current_row)
            current_row = []
    if current_row:
        button_rows.append(current_row)
    button_rows.append([InlineKeyboardButton(f"🎵 Extract Audio (MP3 320k) (~{data['audio_est_mb']} MB)",
                                             callback_data=f"dl_mp3_{req_id}")])

    card_text = (
        f"🎬 <b>{html.escape(str(data['title'])[:60])}</b>\n"
        f"👤 <b>Creator:</b> {html.escape(str(data['uploader']))}\n"
        f"⏱ <b>Duration:</b> {format_duration(data['duration'])}\n\n"
        "<i>Select your preferred resolution or audio format:</i>"
    )
    await msg.edit_text(card_text, reply_markup=InlineKeyboardMarkup(button_rows), parse_mode="HTML")


async def deliver_to_phone(query, file_path: Path, title: str, size_mb: int, is_audio: bool = False):
    """Deliver to the chat; files above the Telegram limit are split into numbered parts."""
    limit_bytes = config.MAX_FILE_SIZE_MB * 1024 * 1024
    parts: list[Path] = []
    try:
        if file_path.stat().st_size <= limit_bytes:
            await query.edit_message_text(f"📤 <b>Uploading ({size_mb} MB)...</b>", parse_mode="HTML")
            caption = f"{'🎵' if is_audio else '🎬'} <b>{html.escape(title[:60])}</b>\n📦 Size: {size_mb} MB"
            with open(file_path, "rb") as f:
                if is_audio:
                    await query.message.reply_audio(audio=f, title=title[:40], caption=caption, parse_mode="HTML")
                else:
                    await query.message.reply_video(video=f, caption=caption, parse_mode="HTML", supports_streaming=True)
            return

        await query.edit_message_text(
            f"📤 <b>File is {size_mb} MB (over the {config.MAX_FILE_SIZE_MB} MB Telegram limit)</b>\n"
            f"<i>Sending it in parts…</i>",
            parse_mode="HTML",
        )
        parts = await asyncio.to_thread(MediaDownloader.split_file_for_telegram, file_path,
                                        max(1, config.MAX_FILE_SIZE_MB - 2))
        join_hint = (f"Join the parts on Windows: <code>copy /b {file_path.name}.001+{file_path.name}.002 "
                     f"{file_path.name}</code> (list every part in order)")
        for idx, part_p in enumerate(parts, 1):
            caption = f"📦 <b>{html.escape(title[:45])}</b> — Part {idx}/{len(parts)}"
            if idx == 1:
                caption += f"\n{join_hint}"
            with open(part_p, "rb") as f:
                await query.message.reply_document(document=f, caption=caption, parse_mode="HTML")
    finally:
        for part_p in parts:
            if part_p != file_path:
                _safe_remove(part_p)
        _safe_remove(file_path)


async def execute_download_and_store(query, user_id: int, url: str, res_type: str, dest_target: str, title: str):
    """Download (in a worker thread) and either keep on the PC or deliver to the chat."""
    is_video = res_type != "mp3"
    label = f"{res_type}p Video" if is_video else "MP3 Audio"
    if dest_target == "server" and not is_admin(user_id):
        dest_target = "phone"
    max_mb = _max_mb_for(user_id)

    slots = _slots()
    if slots.locked():
        await query.edit_message_text("⏳ <i>Queued — another download is in progress…</i>", parse_mode="HTML")

    async with slots:
        await query.edit_message_text(f"⏳ <b>Downloading {label}...</b>", parse_mode="HTML")
        if is_video:
            file_path, d_title, size_mb = await asyncio.to_thread(
                MediaDownloader.download_video_at_resolution, url, int(res_type), max_mb)
        else:
            file_path, d_title, size_mb = await asyncio.to_thread(MediaDownloader.download_audio, url, max_mb)

    if not file_path or not file_path.exists():
        await query.edit_message_text(f"❌ Download failed: {html.escape(str(d_title))}", parse_mode="HTML")
        return

    if dest_target == "server":
        await query.edit_message_text(
            "✅ <b>Saved to PC storage!</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🎬 <b>Title:</b> {html.escape(d_title[:60])}\n"
            f"📊 <b>Quality:</b> {label}\n"
            f"📦 <b>Size:</b> <code>{size_mb} MB</code>\n"
            f"📁 <b>Local Path:</b>\n<code>{html.escape(str(file_path))}</code>\n\n"
            "💾 <i>No phone data was used.</i>",
            parse_mode="HTML",
        )
        return

    await deliver_to_phone(query, file_path, d_title, size_mb, is_audio=not is_video)


async def callback_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query:
        return
    user_id = update.effective_user.id
    if not is_allowed(user_id):
        await _deny(update)
        return
    await query.answer()

    parts = (query.data or "").split("_")
    action_type = parts[0] if parts else ""

    try:
        if action_type == "pconf" and len(parts) >= 3:
            choice, req_id = parts[1], parts[2]
            cached = url_cache.get(req_id)
            if not cached or cached.get("user_id") != user_id:
                await query.edit_message_text("⚠️ Selection session expired. Please send the link again.")
                return
            if choice == "cancel" or len(parts) < 4:
                url_cache.pop(req_id, None)
                await query.edit_message_text("❌ <i>Download cancelled.</i>", parse_mode="HTML")
                return
            dest_target = "server" if choice == "pc" else "phone"
            await execute_download_and_store(query, user_id, cached["url"], parts[3], dest_target, cached["title"])
            return

        if action_type == "dl" and len(parts) >= 3:
            res_type, req_id = parts[1], parts[2]
            cached = url_cache.get(req_id)
            if not cached or cached.get("user_id") != user_id:
                await query.message.reply_text("⚠️ Link session expired. Please paste the link again.")
                return
            if res_type != "mp3" and not res_type.isdigit():
                return

            if res_type == "mp3":
                est_mb, label = cached.get("audio_est_mb", 10), "MP3 Audio"
            else:
                est_mb, label = cached.get("res_map", {}).get(res_type, 60), f"{res_type}p Video"

            max_mb = _max_mb_for(user_id)
            if est_mb > max_mb:
                await query.edit_message_text(
                    f"⚠️ Estimated size ~{est_mb} MB is above the {max_mb} MB limit. Please pick a lower quality.")
                return

            if est_mb > config.DELIVERY_THRESHOLD_MB:
                rows = []
                if is_admin(user_id):
                    rows.append([InlineKeyboardButton("💾 Save on PC Only", callback_data=f"pconf_pc_{req_id}_{res_type}")])
                rows.append([InlineKeyboardButton("📱 Download & Send to Phone", callback_data=f"pconf_phone_{req_id}_{res_type}")])
                rows.append([InlineKeyboardButton("❌ Cancel Download", callback_data=f"pconf_cancel_{req_id}")])
                card = (
                    f"⚠️ <b>LARGE FILE CONFIRMATION (~{est_mb} MB)</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    f"🎬 <b>Title:</b> {html.escape(cached['title'][:60])}\n"
                    f"📊 <b>Selected Quality:</b> {label}\n"
                    f"📦 <b>Estimated Size:</b> <code>~{est_mb} MB</code>\n\n"
                    "<b>Before downloading, where do you want this file?</b>"
                )
                await query.edit_message_text(card, reply_markup=InlineKeyboardMarkup(rows), parse_mode="HTML")
                return

            await execute_download_and_store(query, user_id, cached["url"], res_type, "phone", cached["title"])
    except Exception as e:
        logger.exception(f"Callback failed: {e}")
        try:
            await query.edit_message_text("❌ Something went wrong while processing that download.")
        except Exception:
            pass


def main():
    if not config.BOT_TOKEN:
        print("\n⚠️ Error: TELEGRAM_BOT_TOKEN is not set in .env file!\n")
        return
    if not config.ADMIN_USER_IDS:
        logger.warning("ADMIN_USER_IDS is empty — nobody can use 'Save on PC'. Add your Telegram ID to .env.")
    if not config.ALLOWED_USER_IDS:
        logger.warning("ALLOWED_USER_IDS is empty — the bot is PUBLIC (phone delivery only, rate limited).")

    removed = MediaDownloader.cleanup_old_files(config.DOWNLOAD_RETENTION_HOURS)
    if removed:
        logger.info(f"Cleaned up {removed} orphaned temp files")

    app = ApplicationBuilder().token(config.BOT_TOKEN).concurrent_updates(True).build()
    app.add_handler(CommandHandler(["start", "help"], handle_start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_url_message))
    app.add_handler(CallbackQueryHandler(callback_router))

    async def post_init(application):
        try:
            await application.bot.set_my_commands([BotCommand("start", "Help & Supported Platforms")])
        except Exception:
            pass

    app.post_init = post_init
    logger.info("🎬 Media Downloader Bot is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
