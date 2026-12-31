"""Clip rendering with FFmpeg filter graphs.

Layouts
  crop             – reframed crop (auto face tracking / center / manual), fills the frame
  fit_blur         – the whole frame fitted, over a blurred copy of itself (no content lost)
  facecam_overlay  – gameplay fills the frame, facecam placed as a picture-in-picture
  split            – facecam panel + gameplay panel stacked (gaming)
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
import time
from pathlib import Path

from .. import db, hardware
from ..config import EXPORTS_DIR, TMP_DIR, clip_dir, project_dir
from ..jobs import JobContext
from . import audio_analysis, captions, punch, reframe
from .media import FFmpegError, detect_active_area, probe, run_ffmpeg

QUALITY = {
    "high": {"cq": 19, "crf": 18, "x264_preset": "slow", "nv_preset": "p6"},
    "balanced": {"cq": 23, "crf": 21, "x264_preset": "medium", "nv_preset": "p5"},
    "small": {"cq": 28, "crf": 26, "x264_preset": "faster", "nv_preset": "p4"},
}


def slug(text: str, n: int = 60) -> str:
    s = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE).strip()
    s = re.sub(r"[\s_-]+", "-", s)[:n].strip("-")
    return s or "clip"


PLATFORMS = {
    "reels": {"label": "Instagram Reels", "aspect": "9:16", "suffix": "reels"},
    "shorts": {"label": "YouTube Shorts", "aspect": "9:16", "suffix": "shorts"},
    "tiktok": {"label": "TikTok", "aspect": "9:16", "suffix": "tiktok"},
    "square": {"label": "Square Social", "aspect": "1:1", "suffix": "square"},
    "landscape": {"label": "YouTube Landscape", "aspect": "16:9", "suffix": "landscape"},
}


def _even(v: float) -> int:
    i = int(round(v))
    return max(2, i - i % 2)


def merged_edit(clip: dict, project: dict) -> dict:
    e = dict(reframe.DEFAULT_EDIT)
    gaming = bool(project["settings"].get("gaming_mode"))
    if gaming:
        fc = (project["analysis"].get("faces") or {}).get("facecam")
        # Gameplay-first defaults: never crop the gameplay unless the user asks for it.
        e.update(layout="split" if fc else "fit_blur", reframe="center", facecam=fc, gameplay_fit="fit",
                 split_ratio=0.35)
    user = clip.get("edit") or {}
    e.update({k: v for k, v in user.items() if v is not None or k == "facecam"})
    fc = e.get("facecam")
    if (gaming and fc and "offset_x" not in user and e["layout"] in ("split", "facecam_overlay")
            and e.get("gameplay_fit") != "fit" and project.get("width") and project.get("height")):
        # Default gameplay framing: slide the gameplay crop so it doesn't show the facecam overlay twice.
        a = reframe.ASPECTS.get(e.get("aspect", "9:16"), 9 / 16)
        if e["layout"] == "split":
            a = a / (1 - float(e.get("split_ratio", 0.4)))
        cw = min(1.0, project["height"] * a / project["width"])
        cx = 0.5
        if fc["x"] + fc["w"] / 2 > 0.5 and 0.5 + cw / 2 > fc["x"]:
            cx = max(cw / 2, fc["x"] - cw / 2)
        elif fc["x"] + fc["w"] / 2 <= 0.5 and 0.5 - cw / 2 < fc["x"] + fc["w"]:
            cx = min(1 - cw / 2, fc["x"] + fc["w"] + cw / 2)
        if abs(cx - 0.5) > 1e-3:
            e.update(reframe="manual", offset_x=round(cx, 4))
    return e


def clip_words(clip: dict, project_words: list[dict]) -> list[dict]:
    if clip.get("words"):
        return clip["words"]
    return [w for w in project_words if w["e"] > clip["start"] and w["s"] < clip["end"]]


def caption_style(clip: dict, project: dict) -> dict:
    gaming = bool(project["settings"].get("gaming_mode"))
    base = dict(project.get("caption_style") or {})
    over = (clip.get("edit") or {}).get("caption_style")
    if over:
        base.update(over)
    return captions.normalize(base, gaming)


def _venc(encoder: str, quality: str, bitrate: float | None) -> list[str]:
    q = QUALITY.get(quality, QUALITY["balanced"])
    if encoder == "h264_nvenc":
        args = ["-c:v", "h264_nvenc", "-preset", q["nv_preset"], "-tune", "hq", "-profile:v", "high"]
        if bitrate:
            args += ["-rc", "vbr", "-b:v", f"{bitrate}M", "-maxrate", f"{bitrate * 1.5:.1f}M",
                     "-bufsize", f"{bitrate * 2:.1f}M"]
        else:
            args += ["-rc", "vbr", "-cq", str(q["cq"]), "-b:v", "0"]
        return args
    args = ["-c:v", "libx264", "-preset", q["x264_preset"], "-profile:v", "high"]
    if bitrate:
        args += ["-b:v", f"{bitrate}M", "-maxrate", f"{bitrate * 1.5:.1f}M", "-bufsize", f"{bitrate * 2:.1f}M"]
    else:
        args += ["-crf", str(q["crf"])]
    return args


def build_graph(info: dict, edit: dict, W: int, H: int, dur: float, track: dict | None, work: Path,
                subs: bool) -> str:
    sw, sh = info["width"], info["height"]
    layout = edit.get("layout", "crop")
    zoom = float(edit.get("zoom") or 1.0)
    ox, oy = float(edit.get("offset_x", 0.5)), float(edit.get("offset_y", 0.5))
    tail = ",setsar=1,format=yuv420p" + (",ass=subs.ass" if subs else "")
    use_track = edit.get("reframe") == "auto" and track and track.get("path") and not edit.get("lock")

    def gameplay_crop(aspect: float, name: str) -> str:
        cw, ch, x, y = reframe.crop_rect(sw, sh, aspect, zoom, ox, oy)
        if use_track and layout == "crop":
            def pos(pcx: float, pcy: float) -> tuple[int, int]:
                # keep the face slightly above center when zoomed in; otherwise honour offset_y
                _, _, px, py = reframe.crop_rect(sw, sh, aspect, zoom, pcx, (pcy + 0.08) if zoom > 1.01 else oy)
                return px, py
            lines, last = [], None
            for t, pcx, pcy in track["path"]:
                if t > dur + 0.2:
                    break
                p = pos(pcx, pcy)
                if p != last:
                    lines.append(f"{t:.2f} {name} x {p[0]}, {name} y {p[1]};")
                    last = p
            (work / "crop.cmd").write_text("\n".join(lines) + "\n", encoding="utf-8")
            x, y = pos(track["path"][0][1], track["path"][0][2])
            return f"sendcmd=f=crop.cmd,{name}=w={cw}:h={ch}:x={x}:y={y}"
        return f"crop=w={cw}:h={ch}:x={x}:y={y}"

    def fit_panel(inp: str, out: str, PW: int, PH: int, valign: str) -> str:
        """Whole source contained in a PWxPH panel over a blurred copy of itself (no black bars).
        zoom > 1 enlarges the picture (crops edges), offset_x pans it."""
        fw, fh = _even(PW * max(1.0, zoom)), _even(PH * max(1.0, zoom))
        bw, bh = _even(PW / 4), _even(PH / 4)
        y = "0" if valign == "top" else ("H-h" if valign == "bottom" else "(H-h)/2")
        return (f"[{inp}]split=2[{out}a][{out}b];"
                f"[{out}a]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},boxblur=8:2,"
                f"scale={PW}:{PH},setsar=1[{out}bg];"
                f"[{out}b]scale={fw}:{fh}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,"
                f"crop='min(iw,{PW})':'min(ih,{PH})':'(iw-ow)*{ox:.4f}':'(ih-oh)/2'[{out}fg];"
                f"[{out}bg][{out}fg]overlay=(W-w)/2:{y},setsar=1[{out}]")

    fit = edit.get("gameplay_fit") == "fit"
    safe = reframe.SAFE_AREAS.get(edit.get("aspect", "9:16"), reframe.SAFE_AREAS["16:9"])
    if layout == "fit_blur":
        return fit_panel("0:v", "fb", W, H, "center") + f";[fb]null{tail}[vout]"
    fc = edit.get("facecam")

    def hide_cam() -> str:
        """Remove the original facecam overlay from the gameplay picture (it is shown separately),
        so the streamer doesn't appear twice. delogo interpolates the area from its border."""
        if not fc or not edit.get("hide_cam_in_gameplay", True):
            return ""
        x, y = max(1, int(fc["x"] * sw)), max(1, int(fc["y"] * sh))
        w = min(int(fc["w"] * sw), sw - x - 2)
        h = min(int(fc["h"] * sh), sh - y - 2)
        return f"delogo=x={x}:y={y}:w={w}:h={h}," if w > 4 and h > 4 else ""
    if layout == "split" and fc:
        fh = _even(H * float(edit.get("split_ratio", 0.4)))
        gh = H - fh
        fcw, fch, fx, fy = reframe.region_crop(sw, sh, fc, W / fh)
        top_first = edit.get("facecam_position", "top") != "bottom"
        order = "[cam][game]" if top_first else "[game][cam]"
        cam = f"[f]crop=w={fcw}:h={fch}:x={fx}:y={fy},scale={W}:{fh}:flags=lanczos,setsar=1[cam];"
        if fit:
            # gameplay-first: full gameplay width right next to the cam, blur fills the rest
            game = f"[g]{hide_cam()}null[g2];" + fit_panel("g2", "game", W, gh, "top" if top_first else "bottom")
        else:
            game = f"[g]{hide_cam()}{gameplay_crop(W / gh, 'crop@g')},scale={W}:{gh}:flags=lanczos,setsar=1[game]"
        return f"[0:v]split=2[g][f];{cam}{game};{order}vstack=inputs=2{tail}[vout]"
    if layout == "facecam_overlay" and fc:
        # facecam_size is a fraction of the frame width on vertical video; wide frames get a smaller cam
        cam_w = _even(min(W, H) * float(edit.get("facecam_size", 0.42)) * (1.0 if W <= H else 0.9))
        fcw, fch, fx, fy = reframe.region_crop(sw, sh, fc, fc["w"] * sw / max(1, fc["h"] * sh))
        pos = edit.get("facecam_position", "top-left")
        if pos in ("top", "bottom"):
            pos = "top-left" if pos == "top" else "bottom-left"
        # keep the cam out of the platform UI zones
        px = str(int(W * safe["left"])) if "left" in pos else f"W-w-{int(W * safe['right'])}"
        py = str(int(H * (safe["top"] + 0.01))) if "top" in pos else f"H-h-{int(H * (safe['bottom'] + 0.01))}"
        if fit:
            bg = f"[g]{hide_cam()}null[g2];" + fit_panel("g2", "bg", W, H, "center")
        else:
            bg = f"[g]{hide_cam()}{gameplay_crop(W / H, 'crop@g')},scale={W}:{H}:flags=lanczos,setsar=1[bg]"
        b = max(2, _even(W / 270))
        return (f"[0:v]split=2[g][f];{bg};"
                f"[f]crop=w={fcw}:h={fch}:x={fx}:y={fy},scale={cam_w}:-2:flags=lanczos,"
                f"pad=iw+{2 * b}:ih+{2 * b}:{b}:{b}:color=white[cam];"
                f"[bg][cam]overlay={px}:{py}{tail}[vout]")
    # default: crop (also the fallback when a facecam layout has no facecam region)
    return f"[0:v]{gameplay_crop(W / H, 'crop@c')},scale={W}:{H}:flags=lanczos{tail}[vout]"


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    k = 2
    while True:
        cand = path.with_name(f"{path.stem} ({k}){path.suffix}")
        if not cand.exists():
            return cand
        k += 1


def _punch_part(clip: dict, project: dict, ps: dict | None) -> list:
    """Punch settings that affect the picture; empty when off so old previews stay valid."""
    edit = merged_edit(clip, project)
    ps = ps or punch.settings(edit)
    return [ps] if ps["enabled"] and edit.get("layout") == "crop" else []


def preview_signature(clip: dict, project: dict, ps: dict | None = None) -> str:
    """Identifies everything that changes how a clip looks — used to detect stale previews."""
    raw = json.dumps([merged_edit(clip, project), caption_style(clip, project), round(clip["start"], 2),
                      round(clip["end"], 2), bool(clip.get("words")), len(clip.get("words") or [])] + _punch_part(clip, project, ps),
                     sort_keys=True, default=str)
    return hashlib.md5(raw.encode()).hexdigest()[:12]


_area_lock = threading.Lock()


def active_area(project: dict, clip: dict) -> list[int] | None:
    """The clip window's picture area without baked-in black bars (cached per clip time range)."""
    start, end = float(clip["start"]), float(clip["end"])
    f = clip_dir(project["id"], clip["id"]) / "active_area.json"
    key = f"{start:.2f}-{end:.2f}"
    with _area_lock:
        try:
            cached = json.loads(f.read_text())
            if cached.get("key") == key:
                return cached.get("area")
        except (OSError, ValueError):
            pass
    try:
        area = detect_active_area(project["media_path"], start, end, int(project["width"]), int(project["height"]))
    except Exception:  # noqa: BLE001 - detection is an optimisation, never a reason to fail a render
        area = None
    with _area_lock:
        f.write_text(json.dumps({"key": key, "area": area}))
    return area


def _remap_to_area(edit: dict, track: dict | None, area: list[int], sw: int, sh: int) -> tuple[dict, dict | None]:
    """Convert full-frame normalized coordinates into the cropped active area."""
    ax, ay, aw, ah = area

    def nx(v: float) -> float:
        return min(1.0, max(0.0, (v * sw - ax) / aw))

    def ny(v: float) -> float:
        return min(1.0, max(0.0, (v * sh - ay) / ah))

    e = dict(edit)
    if "offset_x" in e and e["offset_x"] is not None:
        e["offset_x"] = nx(float(e["offset_x"]))
    if "offset_y" in e and e["offset_y"] is not None:
        e["offset_y"] = ny(float(e["offset_y"]))
    fc = e.get("facecam")
    if fc:
        x0, y0 = nx(fc["x"]), ny(fc["y"])
        x1, y1 = nx(fc["x"] + fc["w"]), ny(fc["y"] + fc["h"])
        e["facecam"] = {**fc, "x": x0, "y": y0, "w": max(0.01, x1 - x0), "h": max(0.01, y1 - y0)}
    if track and track.get("path"):
        track = {**track, "path": [[t, nx(cx), ny(cy)] for t, cx, cy in track["path"]]}
    return e, track


def render_clip(ctx: JobContext, project: dict, clip: dict, opts: dict, preview: bool = False,
                progress=None) -> dict:
    prog = progress or ctx.progress
    src = Path(project["media_path"])
    info = {"width": project["width"], "height": project["height"], "duration": project["duration"],
            "has_audio": True}
    edit = merged_edit(clip, project)
    platform = PLATFORMS.get(opts.get("platform") or "")
    if platform:
        opts = {**opts, "aspect": platform["aspect"]}
    if opts.get("aspect"):
        edit["aspect"] = opts["aspect"]
    if edit["aspect"] == "16:9" and edit["layout"] == "split":
        edit["layout"] = "facecam_overlay"  # a stacked split makes no sense in a landscape frame
    aspect = reframe.ASPECTS.get(edit["aspect"], 9 / 16)
    res = "540" if preview else str(opts.get("resolution", "1080"))
    W, H = reframe.output_size(edit["aspect"], res)
    start, end = float(clip["start"]), float(clip["end"])
    dur = end - start
    cdir = clip_dir(project["id"], clip["id"])

    # 1) camera path for auto reframing
    track = None
    if edit.get("layout") == "crop" and edit.get("reframe") == "auto" and not edit.get("lock"):
        key = reframe.track_key(start, end, edit)
        tpath = cdir / f"track_{key}.json"
        if tpath.exists():
            track = json.loads(tpath.read_text())
        else:
            ctx.op("Tracking faces for auto-reframe")
            exclude = edit.get("facecam") if project["settings"].get("gaming_mode") else None
            track = reframe.compute_track(src, info, start, end, aspect, exclude, ctx,
                                          on_progress=lambda f: prog(0.25 * f))
            tpath.write_text(json.dumps(track))
        ctx.log(f"Face track: {track['face_ratio']:.0%} of samples had a face ({track['detector']})")
    # 1b) trim letterbox/pillarbox bars baked into the source so they never get zoomed into the frame
    area = active_area(project, clip)
    pre = ""
    if area:
        edit, track = _remap_to_area(edit, track, area, info["width"], info["height"])
        info = {**info, "width": area[2], "height": area[3]}
        pre = f"[0:v]crop={area[2]}:{area[3]}:{area[0]}:{area[1]}[src];"
        ctx.log(f"Trimming source borders: active area {area[2]}x{area[3]} at {area[0]},{area[1]}")
    prog(0.25)

    # 2) captions
    style = captions.fit_to_frame(caption_style(clip, project), W, H)
    burn = bool(opts.get("burn_subtitles", True)) and style.get("enabled", True)
    wm = opts.get("watermark") or {}
    work = TMP_DIR / f"render_{ctx.id}_{int(time.time())}"
    work.mkdir(parents=True, exist_ok=True)
    subs = False
    words_path = project_dir(project["id"]) / "transcript.json"
    project_words: list[dict] = []
    if words_path.exists() and not clip.get("words"):
        tr = json.loads(words_path.read_text(encoding="utf-8"))
        project_words = [w for s in tr.get("segments", []) for w in s.get("words", [])]
    if burn or wm.get("text"):
        pages = captions.layout(clip_words(clip, project_words), start, end, style) if burn else []
        if not burn:
            style = dict(style, enabled=False)
        (work / "subs.ass").write_text(captions.to_ass(pages, style, W, H, wm if wm.get("text") else None),
                                       encoding="utf-8")
        subs = True

    # 3) encode
    graph = build_graph(info, edit, W, H, dur, track, work, subs)
    warnings: list[str] = []
    ps = punch.settings(edit, warnings)
    for message in warnings:
        ctx.log(message)
    if ps["enabled"] and edit.get("layout") == "crop":
        if not project_words and words_path.exists():
            tr = json.loads(words_path.read_text(encoding="utf-8"))
            project_words = [w for s in tr.get("segments", []) for w in s.get("words", [])]
        anpz = project_dir(project["id"]) / "audio.npz"
        excite = audio_analysis.load(anpz)["excite"] if anpz.exists() else None
        times = punch.find(clip_words(clip, project_words), start, end, excite, ps)
        # zoom the picture only: insert before the captions so text stays still
        mark = ",setsar=1,format=yuv420p"
        head, sep, rest = graph.rpartition(mark)
        if sep:
            graph = head + punch.filters(times, W, H, ps) + sep + rest
        ctx.log(f"Smart punch-in: {len(times)} zoom(s)")
    if pre:
        graph = pre + graph.replace("[0:v]", "[src]")
    encoder = hardware.best_encoder(opts.get("encoder", "auto"))
    quality = "small" if preview else opts.get("quality", "balanced")
    bitrate = None if preview else (float(opts["bitrate"]) if opts.get("bitrate") else None)
    af = ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"] if opts.get("normalize_audio", True) and not preview else []
    if preview:
        out = cdir / "preview.mp4"
    else:
        folder = EXPORTS_DIR / slug(project["name"], 40)
        folder.mkdir(parents=True, exist_ok=True)
        name = slug(opts.get("filename") or clip.get("title") or f"clip-{clip['rank']}")
        if platform and not opts.get("filename"):
            name = f"{name}-{platform['suffix']}"
        out = folder / f"{name}.mp4"
        if out.exists() and not opts.get("overwrite"):
            out = unique_path(out)
    tmp_out = work / "out.mp4"
    fps = reframe.output_fps(project.get("fps"))
    if preview:
        fps = min(fps, 30.0)

    def encode(enc: str) -> None:
        args = ["-ss", f"{start:.3f}", "-i", str(src), "-t", f"{dur:.3f}", "-filter_complex", graph,
                "-map", "[vout]", "-map", "0:a:0?", *_venc(enc, quality, bitrate), "-pix_fmt", "yuv420p",
                "-fps_mode", "cfr", "-r", f"{fps:g}",
                *af, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart",
                "-max_muxing_queue_size", "4096", str(tmp_out)]
        ctx.op(f"Rendering {W}×{H} @ {fps:g} fps with {'NVENC (GPU)' if enc == 'h264_nvenc' else 'x264 (CPU)'}")
        run_ffmpeg(args, ctx, dur, lambda f: prog(0.25 + 0.72 * f), cwd=work)

    try:
        try:
            encode(encoder)
        except FFmpegError as e:
            if encoder != "h264_nvenc":
                raise
            ctx.log(f"NVENC failed, retrying on CPU (x264): {str(e)[:200]}")
            encode("libx264")
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists() and (preview or opts.get("overwrite")):
            out.unlink()
        elif out.exists():
            out = unique_path(out)  # a parallel export finished first with the same name
        shutil.move(str(tmp_out), str(out))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    # Verify the file we actually wrote, not what we asked FFmpeg for.
    meta = probe(out)
    if (meta["width"], meta["height"]) != (W, H):
        raise RuntimeError(f"Output is {meta['width']}×{meta['height']}, expected {W}×{H}")
    result = {"path": str(out), "width": meta["width"], "height": meta["height"], "fps": meta["fps"],
              "vcodec": meta["vcodec"], "acodec": meta["acodec"], "duration": meta["duration"], "size": meta["size"]}
    ctx.log(f"Verified output: {meta['width']}×{meta['height']} {meta['vcodec']}/{meta['acodec']} "
            f"{(meta['fps'] or 0):.2f} fps, {meta['duration']:.1f}s")
    if preview:
        (cdir / "preview.json").write_text(json.dumps({"sig": preview_signature(clip, project, ps), "width": W,
                                                       "height": H, "aspect": edit["aspect"]}))
    else:
        exp_id = db.new_id()
        db.insert("exports", {"id": exp_id, "project_id": project["id"], "clip_id": clip["id"], "job_id": ctx.id,
                              "path": str(out), "settings": {**opts, "layout": edit["layout"], "aspect": edit["aspect"],
                                                             "width": W, "height": H, "fps": meta["fps"],
                                                             "platform_label": platform["label"] if platform else None},
                              "file_size": meta["size"], "duration": meta["duration"], "created_at": db.now()})
        result["export_id"] = exp_id
    prog(1.0)
    return result
