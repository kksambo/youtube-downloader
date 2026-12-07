# Tape — YouTube Downloader

Download YouTube videos or extract audio with a web UI or CLI, built on [yt-dlp](https://github.com/yt-dlp/yt-dlp).

Only download content you have the right to download (your own uploads, Creative Commons, etc.). Respect YouTube’s Terms of Service and copyright law.

## Setup

Needs Python 3.11+ (this project uses a local `.venv` with Homebrew Python 3.14).

```bash
cd ~/Desktop/youtube-downloader
/opt/homebrew/bin/python3.14 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`ffmpeg` merges video+audio into MP4 (Homebrew: `brew install ffmpeg`). Node.js is used as yt-dlp’s JS runtime.

## Web UI

```bash
source .venv/bin/activate
python app.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000), paste a YouTube URL, choose quality, and download as MP4.

## Deploy on Render

1. Go to [Render Dashboard](https://dashboard.render.com) → **New** → **Blueprint**
2. Connect `kksambo/youtube-downloader` and apply `render.yaml`
3. Or create a **Web Service** manually:
   - Runtime: **Docker**
   - Repo: `kksambo/youtube-downloader`
   - Branch: `main`

The Dockerfile installs Python, ffmpeg, and Node (needed by yt-dlp).

**Note:** YouTube often blocks datacenter IPs, so some downloads may fail on Render even when they work locally. Free instances also sleep when idle.

## CLI

```bash
# Best quality video → downloads/
python3 download.py "https://www.youtube.com/watch?v=VIDEO_ID"

# Cap at 720p
python3 download.py -q 720 "https://youtu.be/VIDEO_ID"

# Audio only as MP3
python3 download.py -q audio --audio-format mp3 "https://www.youtube.com/watch?v=VIDEO_ID"

# Whole playlist
python3 download.py --playlist "https://www.youtube.com/playlist?list=PLAYLIST_ID"

# Custom output folder + subtitles
python3 download.py -o ~/Movies --subtitles "https://www.youtube.com/watch?v=VIDEO_ID"
```

## Options (CLI)

| Flag | Meaning |
|------|---------|
| `-q best\|1080\|720\|480\|audio` | Quality / audio-only |
| `-o PATH` | Output directory (default: `./downloads`) |
| `--playlist` | Download full playlist |
| `--audio-format mp3\|m4a\|opus\|wav` | Format when `-q audio` |
| `--subtitles` | Embed English subs when available |
