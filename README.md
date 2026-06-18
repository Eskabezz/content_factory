# 🎬 Content Factory

An automated content pipeline in **Python**: a Telegram bot that cuts vertical
video shorts and auto-publishes AI-generated photo posts to **Telegram, VK and
Pinterest** on a schedule.

> Pet project built to automate my own content production: runs **10+ channels**,
> **500+ clips** processed. Manually editing a one-hour video used to take 2+ hours —
> now it happens automatically.

## Features

**Video pipeline**
- Downloads the source (yt-dlp) and subtitles
- Picks the "hot" moments via an LLM (Claude) + audio-peak analysis
- Vertical cutting (FFmpeg), auto-subtitles (faster-whisper), hook, watermark, music
- Telegram bot: task queue and clip delivery

**Photo factory**
- Topic → copy (Claude) → image (Flux / fal.ai) → card render (Pillow)
- QA stage + content deduplication (perceptual hash)
- Moderation in Telegram (✅ / 🔁 / ❌) → auto-posting to TG / VK / Pinterest
- AI budget control and stats collection

**Web control panel (FastAPI)**
- Password login, channel & niche management, token monitoring

## 🧱 Stack

Python 3.11 · aiogram · FastAPI · Starlette · Jinja2 · SQLite · Pillow · requests · customtkinter
**AI:** LLM integration (Claude / OpenAI API), image generation via fal.ai (Flux)
**Video:** yt-dlp, FFmpeg, faster-whisper
**Infra:** pytest, deployed to a Linux VPS (systemd)

## 📁 Structure

```
app/            video pipeline core
app/photo/      photo factory (generation, QA, publishing)
app/control/    web control panel (FastAPI)
deploy/         systemd units & timers
```

## ▶️ Running

```bash
pip install -r requirements.txt
# also requires system tools: ffmpeg, yt-dlp

cp app/config.example.json app/config.json   # fill in tokens (do NOT commit!)
python app/bot.py            # video factory Telegram bot
python -m app.control.app    # web control panel
```

## 🧪 Tests

```bash
pytest
```

## 🔐 Secrets

API keys and tokens are kept **outside the repository** (excluded via `.gitignore`).
`config.json` holds only non-secret settings; the template is `config.example.json`.
