#!/usr/bin/env python3
"""Simple YouTube video / audio downloader powered by yt-dlp."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Callable

try:
    import yt_dlp
except ImportError:
    print("yt-dlp is not installed. Run:  pip3 install -r requirements.txt")
    sys.exit(1)


DOWNLOADS = Path(__file__).resolve().parent / "downloads"

# Prefer H.264 + AAC in an MP4 container (widely playable). Fall back to any
# mergeable pair, then to a progressive MP4 stream.
QUALITY_PRESETS = {
    "best": (
        "bestvideo[vcodec^=avc1]+bestaudio[ext=m4a]/"
        "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
        "bestvideo+bestaudio/"
        "best[ext=mp4]/best"
    ),
    "1080": (
        "bestvideo[height<=1080][vcodec^=avc1]+bestaudio[ext=m4a]/"
        "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/"
        "bestvideo[height<=1080]+bestaudio/"
        "best[height<=1080][ext=mp4]/best[height<=1080]"
    ),
    "720": (
        "bestvideo[height<=720][vcodec^=avc1]+bestaudio[ext=m4a]/"
        "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/"
        "bestvideo[height<=720]+bestaudio/"
        "best[height<=720][ext=mp4]/best[height<=720]"
    ),
    "480": (
        "bestvideo[height<=480][vcodec^=avc1]+bestaudio[ext=m4a]/"
        "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/"
        "bestvideo[height<=480]+bestaudio/"
        "best[height<=480][ext=mp4]/best[height<=480]"
    ),
    "audio": "bestaudio[ext=m4a]/bestaudio/best",
}


def cli_progress_hook(status: dict) -> None:
    if status.get("status") == "downloading":
        percent = status.get("_percent_str", "").strip()
        speed = status.get("_speed_str", "").strip()
        eta = status.get("_eta_str", "").strip()
        print(f"\r  {percent:>6}  {speed:>10}  ETA {eta:>6}", end="", flush=True)
    elif status.get("status") == "finished":
        print("\r  Download finished, merging/processing…".ljust(60))


def build_opts(
    *,
    quality: str = "best",
    output: str | Path = DOWNLOADS,
    playlist: bool = False,
    audio_format: str = "mp3",
    subtitles: bool = False,
    progress_hooks: list[Callable[[dict], None]] | None = None,
) -> dict[str, Any]:
    out_dir = Path(output).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    fmt = QUALITY_PRESETS[quality]
    opts: dict[str, Any] = {
        "format": fmt,
        "outtmpl": str(out_dir / "%(title)s [%(id)s].%(ext)s"),
        "noplaylist": not playlist,
        "ignoreerrors": False,
        "retries": 5,
        "fragment_retries": 5,
        "progress_hooks": progress_hooks or [],
        "quiet": False,
        "no_warnings": False,
        # Node is available on this machine; deno is the only default runtime.
        "js_runtimes": {"node": {}},
        "extractor_args": {
            "youtube": {
                # Avoid clients that currently return SABR-only / reload errors.
                "player_client": ["default", "android_vr"],
            }
        },
    }

    if quality == "audio":
        opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": audio_format,
                "preferredquality": "192",
            }
        ]
    else:
        opts["merge_output_format"] = "mp4"

    if subtitles:
        opts["writesubtitles"] = True
        opts["writeautomaticsub"] = True
        opts["subtitleslangs"] = ["en", "en-US"]
        opts["embedsubtitles"] = True

    return opts


def _resolve_output_path(ydl: yt_dlp.YoutubeDL, info: dict[str, Any], quality: str) -> Path | None:
    """Find the final on-disk file after download / merge / audio extract."""
    candidates: list[Path] = []

    for entry in info.get("requested_downloads") or []:
        filepath = entry.get("filepath") or entry.get("filename")
        if filepath:
            candidates.append(Path(filepath))

    prepared = Path(ydl.prepare_filename(info))
    candidates.append(prepared)

    # merge_output_format=mp4 / audio extract change the extension
    if quality == "audio":
        for ext in (".mp3", ".m4a", ".opus", ".wav"):
            candidates.append(prepared.with_suffix(ext))
    else:
        candidates.append(prepared.with_suffix(".mp4"))

    seen: set[str] = set()
    for path in candidates:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        if path.is_file() and path.suffix.lower() in {
            ".mp3",
            ".m4a",
            ".opus",
            ".wav",
            ".mp4",
            ".webm",
            ".mkv",
        }:
            return path
    return None


def download_urls(
    urls: list[str],
    *,
    quality: str = "best",
    output: str | Path = DOWNLOADS,
    playlist: bool = False,
    audio_format: str = "mp3",
    subtitles: bool = False,
    progress_hooks: list[Callable[[dict], None]] | None = None,
) -> tuple[int, list[str], str | None]:
    """Download URLs. Returns (exit_code, saved paths, error message)."""
    final_paths: list[str] = []
    last_error: str | None = None
    failures = 0

    opts = build_opts(
        quality=quality,
        output=output,
        playlist=playlist,
        audio_format=audio_format,
        subtitles=subtitles,
        progress_hooks=list(progress_hooks or []),
    )

    with yt_dlp.YoutubeDL(opts) as ydl:
        for url in urls:
            print(f"\n→ {url}")
            try:
                info = ydl.extract_info(url, download=True)
                if info is None:
                    failures += 1
                    last_error = "No video information returned."
                    print("  ✗ Failed: no info")
                    continue

                # Flatten playlists if somehow enabled
                entries = info.get("entries")
                to_resolve = list(entries) if entries else [info]
                found_any = False
                for entry in to_resolve:
                    if not entry:
                        continue
                    path = _resolve_output_path(ydl, entry, quality)
                    if path:
                        final_paths.append(str(path))
                        found_any = True
                if found_any:
                    print("  ✓ Done")
                else:
                    failures += 1
                    last_error = "Download finished but the MP4 file was not found."
                    print("  ✗ Failed: output file missing")
            except yt_dlp.utils.DownloadError as err:
                failures += 1
                last_error = str(err)
                print(f"  ✗ Failed: {err}")

    return (1 if failures else 0, final_paths, last_error)


def download(urls: list[str], args: argparse.Namespace) -> int:
    code, _, _ = download_urls(
        urls,
        quality=args.quality,
        output=args.output,
        playlist=args.playlist,
        audio_format=args.audio_format,
        subtitles=args.subtitles,
        progress_hooks=[cli_progress_hook],
    )
    return code


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download YouTube videos or audio.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 download.py "https://www.youtube.com/watch?v=..."
  python3 download.py -q 720 "https://youtu.be/..."
  python3 download.py -q audio --audio-format mp3 "https://..."
  python3 download.py --playlist "https://www.youtube.com/playlist?list=..."
        """,
    )
    parser.add_argument("urls", nargs="+", help="One or more YouTube URLs")
    parser.add_argument(
        "-q",
        "--quality",
        choices=list(QUALITY_PRESETS),
        default="best",
        help="Video quality preset, or 'audio' for audio-only (default: best)",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=str(DOWNLOADS),
        help=f"Output folder (default: {DOWNLOADS})",
    )
    parser.add_argument(
        "--playlist",
        action="store_true",
        help="Download full playlist when given a playlist URL",
    )
    parser.add_argument(
        "--audio-format",
        choices=["mp3", "m4a", "opus", "wav"],
        default="mp3",
        help="Audio format when -q audio (default: mp3)",
    )
    parser.add_argument(
        "--subtitles",
        action="store_true",
        help="Download and embed English subtitles when available",
    )
    return parser.parse_args(argv)


def main() -> int:
    args = parse_args()
    print(f"Saving to: {Path(args.output).expanduser().resolve()}")
    return download(args.urls, args)


if __name__ == "__main__":
    raise SystemExit(main())
