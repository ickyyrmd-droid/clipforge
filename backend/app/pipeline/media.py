"""FFmpeg / FFprobe helpers.  All heavy work is streamed from disk."""
from __future__ import annotations

import json
import subprocess
import threading
from collections import deque
from pathlib import Path
from typing import Callable

from .. import hardware
from ..jobs import Cancelled, JobContext

NO_WINDOW = hardware.NO_WINDOW
BROWSER_VCODECS = {"h264", "vp8", "vp9", "av1"}
BROWSER_ACODECS = {"aac", "mp3", "opus", "vorbis", None}
BROWSER_CONTAINERS = {"mp4", "mov", "webm", "m4v"}


class FFmpegError(RuntimeError):
    pass


def ffmpeg() -> str:
    b = hardware.ffmpeg_bin()
    if not b:
        raise FFmpegError("FFmpeg was not found on PATH. Install it (winget install Gyan.FFmpeg) and restart.")
    return b


def ffprobe() -> str:
    b = hardware.ffprobe_bin()
    if not b:
        raise FFmpegError("FFprobe was not found on PATH. Install FFmpeg (winget install Gyan.FFmpeg).")
    return b


def probe(path: str | Path) -> dict:
    r = subprocess.run([ffprobe(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                        str(path)], capture_output=True, text=True, creationflags=NO_WINDOW,
                       encoding="utf-8", errors="replace", timeout=120)
    if r.returncode != 0:
        raise FFmpegError(f"Could not read media file: {r.stderr.strip()[-400:]}")
    data = json.loads(r.stdout or "{}")
    fmt = data.get("format", {})
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"
              and not (s.get("disposition") or {}).get("attached_pic")), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    fps = None
    if v:
        for key in ("avg_frame_rate", "r_frame_rate"):
            num, _, den = (v.get(key) or "0/0").partition("/")
            try:
                if float(den or 0) > 0 and float(num) > 0:
                    fps = float(num) / float(den)
                    break
            except ValueError:
                pass
    duration = float(fmt.get("duration") or (v or {}).get("duration") or 0)
    rotation = 0
    if v:
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd:
                rotation = int(sd["rotation"])
    w, h = (int(v.get("width", 0)), int(v.get("height", 0))) if v else (0, 0)
    if abs(rotation) in (90, 270):
        w, h = h, w
    return {
        "duration": duration,
        "width": w, "height": h, "fps": fps,
        "vcodec": v.get("codec_name") if v else None,
        "acodec": a.get("codec_name") if a else None,
        "pix_fmt": v.get("pix_fmt") if v else None,
        "has_audio": a is not None,
        "has_video": v is not None,
        "format": fmt.get("format_name", ""),
        "size": int(fmt.get("size") or 0),
        "bit_rate": int(fmt.get("bit_rate") or 0),
    }


def browser_playable(info: dict, path: str | Path) -> bool:
    """True if every common browser (Chrome *and* Edge without extra codec packs) can play the file.

    AV1/HEVC are excluded on purpose: Edge on Windows needs optional Store extensions for them.
    """
    ext = Path(path).suffix.lower().lstrip(".")
    v, a = info.get("vcodec"), info.get("acodec")
    if info.get("pix_fmt") not in ("yuv420p", "yuvj420p", None):
        return False
    if ext in ("mp4", "m4v", "mov"):
        return v == "h264" and a in ("aac", "mp3", None)
    if ext == "webm":
        return v in ("vp8", "vp9") and a in ("opus", "vorbis", None)
    return False


def run_ffmpeg(args: list[str], ctx: JobContext | None = None, duration: float | None = None,
               on_progress: Callable[[float], None] | None = None, cwd: str | Path | None = None,
               log_cmd: bool = True) -> None:
    """Run ffmpeg, parsing ``-progress`` output into real 0..1 progress."""
    cmd = [ffmpeg(), "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats", *args]
    if ctx and log_cmd:
        ctx.log("ffmpeg " + " ".join(args)[:1500])
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd,
                            creationflags=NO_WINDOW, text=True, encoding="utf-8", errors="replace")
    if ctx:
        ctx.register(proc)
    tail: deque[str] = deque(maxlen=40)

    def drain():
        assert proc.stderr
        for line in proc.stderr:
            tail.append(line.rstrip())

    t = threading.Thread(target=drain, daemon=True)
    t.start()
    try:
        assert proc.stdout
        for line in proc.stdout:
            if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                try:
                    us = int(line.split("=", 1)[1])
                except ValueError:
                    continue
                if duration and duration > 0 and on_progress:
                    on_progress(max(0.0, min(1.0, us / 1e6 / duration)))
        proc.wait()
        t.join(timeout=5)
    finally:
        if ctx:
            ctx.unregister(proc)
    if ctx and ctx.cancelled:
        raise Cancelled()
    if proc.returncode != 0:
        msg = "\n".join(tail)
        if ctx:
            ctx.log(msg[-3000:])
        raise FFmpegError(f"FFmpeg failed (exit {proc.returncode}): {msg[-800:]}")


def extract_audio(src: str | Path, dst: str | Path, ctx: JobContext | None, duration: float,
                  on_progress: Callable[[float], None] | None = None) -> None:
    """16 kHz mono PCM WAV – what Whisper expects. Streamed, never held in RAM."""
    tmp = Path(str(dst) + ".part.wav")
    run_ffmpeg(["-i", str(src), "-vn", "-sn", "-dn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                "-rf64", "auto", str(tmp)], ctx, duration, on_progress)
    tmp.replace(dst)


def make_thumbnail(src: str | Path, dst: str | Path, t: float, width: int = 480) -> None:
    subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0, t):.3f}",
                    "-i", str(src), "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "4", str(dst)],
                   capture_output=True, creationflags=NO_WINDOW, timeout=120)


def make_proxy(src: str | Path, dst: str | Path, ctx: JobContext, duration: float,
               on_progress: Callable[[float], None] | None = None) -> None:
    """Browser-friendly 540p H.264 preview used by the editor (originals stay untouched)."""
    enc = hardware.best_encoder()
    venc = (["-c:v", "h264_nvenc", "-preset", "p2", "-cq", "28"] if enc == "h264_nvenc"
            else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "26"])
    tmp = Path(str(dst) + ".part.mp4")
    run_ffmpeg(["-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-vf", "scale=-2:540,format=yuv420p",
                *venc, "-g", "60", "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-movflags", "+faststart",
                str(tmp)], ctx, duration, on_progress)
    tmp.replace(dst)
