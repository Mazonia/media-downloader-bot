# Media Downloader Bot

A Telegram bot that downloads video (480p up to 8K where the source has it) and 320 kbps MP3 audio from a link to YouTube, TikTok, Instagram, X, Reddit, Facebook and other sites supported by yt-dlp. Large files can be saved on the computer instead of sent to your phone, so you do not spend mobile data.

## In short

- Who it is for: anyone who wants to save videos or audio they are allowed to download, from their own Telegram chat.
- What you need: Python 3.10 or newer, FFmpeg, and a Telegram bot token.
- Who can use it: you choose. Admins can save to the PC; other allowed users get chat delivery with size caps and an hourly limit.
- Respect copyright and each site's terms. Download only what you have the right to keep.

## Quick start

```bash
git clone https://github.com/Mazonia/media-downloader-bot.git
cd media-downloader-bot
cp .env.example .env            # add TELEGRAM_BOT_TOKEN and your user ID
pip install -r requirements.txt
python bot.py                   # on Windows you can run run.bat instead
```

Send `/start` to your bot, paste a link and pick a quality. FFmpeg set-up and the token steps are in [Prerequisites](#prerequisites--setup-guide).

## Contents

- [Key features](#key-features)
- [Security and abuse protection](#security--abuse-protection)
- [Tests](#tests)
- [Prerequisites](#prerequisites--setup-guide)
- [Installation and running](#installation--running)
- [FAQ](#faq---frequently-asked-questions)

## Key Features
-  Universal Platform Support: YouTube (Shorts & 4K/8K Videos), TikTok (watermark-free), Instagram (Reels, Carousels, Posts), X/Twitter, Reddit (with synced audio), Facebook, Pinterest, Vimeo, and 1000+ sites powered by yt-dlp.
-  Dynamic Resolution Ladder: Automatically probes media streams and displays buttons for available source qualities: `480p`, `720p`, `1080p`, `1440p (2K)`, `2160p (4K)`, and `4320p (8K)`.
-  Studio Quality Audio Extraction: Convert any video to high-bitrate MP3 (320 kbps) with embedded metadata.
-  Pre-Download 100MB Threshold Guard: Calculates estimated file size *before* downloading. If estimated size > 100MB, the bot asks you:
  -  Save to PC / Server Only: Saves to local `downloads/` folder; leaves your mobile data untouched.
  -  Download & Send to Phone: Downloads and delivers directly to Telegram chat.
  -  Cancel Download: Aborts without writing any file.
-  Automatic Chunk Splitter: Bypasses Telegram's 50MB single-file bot limit by automatically splitting large mobile deliveries into sequential 48MB parts.
-  Dedicated Windows Process Name: Runs as `media-downloader.exe` with console title `Telegram-Media-Downloader` for easy identification in Windows Task Manager.

---

## Security & Abuse Protection

- Access control, `ADMIN_USER_IDS` (you) can save files on the PC; `ALLOWED_USER_IDS` limits who can use the bot. Leave it empty for a public bot: public users only get chat delivery, smaller size caps and an hourly rate limit.
- SSRF protection, links that resolve to `localhost`, LAN ranges, link-local / cloud-metadata or other internal addresses are refused, so nobody can use the bot to probe your network.
- Responsive under load, downloads run in worker threads with a concurrency cap; one big download no longer freezes the bot for everyone.
- Hard limits, no playlist mass-downloads, per-download size cap, automatic cleanup of temp files (also after failed uploads) and of orphaned files on start-up.
- Split delivery, files above Telegram's 50 MB bot limit arrive as numbered parts (`.001`, `.002`, …) with join instructions.

## Tests

```bash
pip install pytest
python -m pytest tests -q
```

## Prerequisites & Setup Guide

### 1. Getting a Telegram Bot Token (Step-by-Step)
1. Open Telegram and search for the official **[@BotFather](https://t.me/BotFather)** (look for the verified blue checkmark).
2. Start the chat by pressing **Start** or typing `/start`.
3. Send the command `/newbot`.
4. Choose a friendly display name for your bot (e.g. `My Media Downloader`).
5. Choose a unique username ending in `bot` (e.g. `john_media_dl_bot`).
6. BotFather will reply with congratulations and provide your **HTTP API Token**:
   ```
   123456789:ABCdefGHIjklMNOpqrsTUVwxyz
   ```
7. Copy this token. You will paste it into your `.env` file.

### 2. Finding Your Telegram User ID
1. In Telegram, search for **[@userinfobot](https://t.me/userinfobot)**.
2. Send `/start`.
3. The bot will reply with your numeric **Id** (e.g., `987654321`).

### 3. Installing FFmpeg (Crucial for 1080p+, 4K & MP3)
`yt-dlp` requires FFmpeg to merge high-resolution video streams with separate high-quality audio streams.
- Windows (Recommended via Winget):
  ```powershell
  winget install Gyan.FFmpeg
  ```
- Windows (Chocolatey):
  ```powershell
  choco install ffmpeg
  ```
- Manual: Download the release archive from [gyan.dev/ffmpeg/builds](https://www.gyan.dev/ffmpeg/builds/), extract it, and add the `bin` folder to your Windows System `PATH`.
- Verify installation in PowerShell:
  ```powershell
  ffmpeg -version
  ```

---

## Installation & Running

1. Clone the repository:
   ```bash
   git clone https://github.com/Mazonia/media-downloader-bot.git
   cd media-downloader-bot
   ```

2. Create and configure your `.env` file:
   Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
   Edit `.env` with your favorite text editor:
   ```env
   TELEGRAM_BOT_TOKEN=123456789:ABCdefGHIjklMNOpqrsTUVwxyz
   DELIVERY_THRESHOLD_MB=100
   DOWNLOAD_DIR=./downloads
   ```

3. Install Python dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. Launch the bot:
   - Option A (Recommended): Double-click `run.bat` or run:
     ```powershell
     .\run.bat
     ```
     *(This launches under `media-downloader.exe` in Windows Task Manager)*
   - Option B:
     ```powershell
     python bot.py
     ```

5. Using the Bot:
   - Send `/start` in your Telegram chat with the bot.
   - Paste any video link (YouTube, TikTok, Instagram, X, etc.).
   - Choose your desired resolution or MP3 audio from the interactive buttons!

---

## FAQ - Frequently Asked Questions

### What platforms can this Telegram bot download from?
The bot supports YouTube (Shorts and up to 8K videos), TikTok (without watermark), Instagram (Reels, Stories, and Carousels), Twitter / X, Reddit, Facebook, Pinterest, Vimeo, and over 1000+ websites supported by yt-dlp.

### How does the bot bypass Telegram's 50MB file size limit?
When a requested video exceeds Telegram's 50MB file limit, the bot automatically chunks the media into seamless 48MB parts. Alternatively, the pre-download size guard gives users the choice to save the full uncompressed file directly onto their PC disk without consuming mobile data.

### Is FFmpeg required to run this bot?
Yes. FFmpeg is essential for high-resolution video streams (1080p, 2K, 4K, 8K) and studio-quality 320 kbps MP3 audio conversion, as platforms like YouTube store high-res video and audio on separate DASH streams.

---

## License

This project is licensed under the GNU Affero General Public License v3.0 - see the [LICENSE](LICENSE) file for details.