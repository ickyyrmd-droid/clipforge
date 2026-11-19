"""Autopilot runs: paste a link (or a file path) and get finished, organized clips.

A run is a detached process of the same pipeline Claude uses (scripts/autoclip.py, which switches to
scripts/liveclip.py for streams that are still live). It drives this API like the UI does, so every
project/clip/export it makes is visible in the app. Runs are detached so they keep going when the
browser is closed; their state lives in data/autopilot/runs.json and their logs next to it.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from .config import DATA_DIR, ROOT_DIR

RUN_DIR = DATA_DIR / "autopilot"
RUNS_FILE = RUN_DIR / "runs.json"
SCRIPTS = ROOT_DIR / "scripts"
_lock = threading.Lock()

NO_WINDOW = 0x08000000
NEW_GROUP = 0x00000200
BREAKAWAY = 0x01000000  # leave a parent job object if there is one (keeps runs alive independently)


def _load() -> dict[str, dict]:
    try:
        return json.loads(RUNS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(runs: dict[str, dict]) -> None:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    tmp = RUNS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(runs, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(RUNS_FILE)


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


def start(source: str, options: dict | None = None) -> dict:
    source = source.strip().strip('"')
    options = options or {}
    with _lock:
        runs = _load()
        for r in runs.values():  # never run the same source twice at the same time
            if r["source"] == source and pid_alive(r.get("pid")):
                return describe(r)
        rid = uuid.uuid4().hex[:10]
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        log_path = RUN_DIR / f"{rid}.log"
        cmd = [sys.executable, "-I", str(SCRIPTS / "autoclip.py"), "run", source]
        if options.get("gaming") is True:
            cmd.append("--gaming")
        elif options.get("gaming") is False:
            cmd.append("--no-gaming")
        if options.get("count"):
            cmd += ["--count", str(int(options["count"]))]
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
        logf = log_path.open("ab")
        flags = NO_WINDOW | NEW_GROUP if os.name == "nt" else 0
        posix = {} if os.name == "nt" else {"start_new_session": True}  # own process group, survives the API
        try:
            proc = subprocess.Popen(cmd, cwd=ROOT_DIR, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    env=env, creationflags=flags | (BREAKAWAY if os.name == "nt" else 0), **posix)
        except OSError:  # breakaway not permitted by the parent job: start normally
            proc = subprocess.Popen(cmd, cwd=ROOT_DIR, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    env=env, creationflags=flags)
        finally:
            logf.close()
        run = {"id": rid, "source": source, "pid": proc.pid, "status": "running", "started_at": time.time(),
               "ended_at": None, "options": options, "stopped": False}
        runs[rid] = run
        _save(runs)
    return describe(run)


def stop(rid: str) -> dict | None:
    with _lock:
        runs = _load()
        r = runs.get(rid)
        if not r:
            return None
        if pid_alive(r.get("pid")):
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(r["pid"]), "/T", "/F"], capture_output=True,
                               creationflags=NO_WINDOW)
            else:
                import signal
                try:
                    os.killpg(os.getpgid(int(r["pid"])), signal.SIGTERM)
                except OSError:
                    try:
                        os.kill(int(r["pid"]), signal.SIGTERM)
                    except OSError:
                        pass
        r["stopped"] = True
        _save(runs)
    return describe(r)


def remove(rid: str) -> bool:
    with _lock:
        runs = _load()
        r = runs.get(rid)
        if not r or pid_alive(r.get("pid")):
            return False
        runs.pop(rid)
        _save(runs)
    (RUN_DIR / f"{rid}.log").unlink(missing_ok=True)
    return True


def get(rid: str) -> dict | None:
    return _load().get(rid)


def _parse_log(text: str) -> dict:
    out: dict = {"live": "switching to live mode" in text or "Stream: " in text}
    m = re.search(r"(?:Video|Stream): (.+?) \| ", text)
    if m:
        out["title"] = m.group(1).strip()
    for pat in (r"\| output (.+)$", r"Exporting \d+ clips .*?-> (.+)$", r"DONE: \d+ clips in (.+?)(?: \| total.*)?$"):
        ms = re.findall(pat, text, re.M)
        if ms:
            out["folder"] = ms[-1].strip()
    if "STREAM ENDED" in text:
        out["stream_ended"] = True
    m = re.findall(r"^SUMMARY_JSON (.+)$", text, re.M)
    if m:
        try:
            out["summary"] = json.loads(m[-1])
        except ValueError:
            pass
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("SUMMARY_JSON")]
    meaningful = [ln for ln in lines if re.match(r"^\d\d:\d\d:\d\d ", ln)]
    out["phase"] = meaningful[-1][9:] if meaningful else (lines[-1] if lines else "Starting…")
    out["tail"] = lines[-12:]
    errs = [ln for ln in lines if "Error" in ln or "error" in ln or "failed" in ln.lower()]
    out["last_error"] = errs[-1] if errs else None
    return out


def describe(r: dict, with_clips: bool = False) -> dict:
    log_path = RUN_DIR / f"{r['id']}.log"
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    info = _parse_log(text)
    alive = pid_alive(r.get("pid"))
    if alive:
        status = "running"
    elif r.get("stopped"):
        status = "stopped"
    elif info.get("summary") or re.search(r"^\S+ DONE: ", text, re.M):
        status = "completed"
    else:
        status = "failed"
    folder = Path(info["folder"]) if info.get("folder") else None
    clips = []
    if folder and folder.is_dir():
        for mp4 in sorted(folder.glob("clip_*.mp4")):
            meta = {}
            mj = folder / "metadata" / f"{mp4.stem}.json"
            try:
                meta = json.loads(mj.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            clips.append({"file": mp4.name, "title": meta.get("title") or mp4.stem,
                          "duration": meta.get("duration_seconds"), "at": meta.get("source_start"),
                          "at_seconds": meta.get("source_start_seconds"), "hook": meta.get("hook"),
                          "hashtags": meta.get("hashtags") or [], "category": meta.get("category"),
                          "description": meta.get("description"),
                          "thumb": f"thumbnails/{mp4.stem}.jpg" if (folder / "thumbnails" / f"{mp4.stem}.jpg").exists() else None,
                          "size": mp4.stat().st_size})
    out = {"id": r["id"], "source": r["source"], "status": status, "live": info["live"],
           "stream_ended": info.get("stream_ended", False), "title": info.get("title") or r["source"],
           "phase": info["phase"], "folder": str(folder) if folder else None, "clip_count": len(clips),
           "started_at": r["started_at"], "ended_at": r.get("ended_at"), "summary": info.get("summary"),
           "error": info.get("last_error") if status == "failed" else None}
    if status != "running" and not r.get("ended_at"):
        with _lock:
            runs = _load()
            if r["id"] in runs:
                runs[r["id"]]["ended_at"] = time.time()
                runs[r["id"]]["status"] = status
                _save(runs)
        out["ended_at"] = time.time()
    if with_clips:
        out["clips"] = sorted(clips, key=lambda c: (c["at_seconds"] is None, c["at_seconds"] or 0, c["file"]))
        out["log_tail"] = info["tail"]
    return out


def list_runs() -> list[dict]:
    runs = sorted(_load().values(), key=lambda r: -r["started_at"])
    return [describe(r) for r in runs]


def file_path(rid: str, rel: str) -> Path | None:
    r = get(rid)
    if not r:
        return None
    d = describe(r)
    if not d.get("folder"):
        return None
    base = Path(d["folder"]).resolve()
    p = (base / rel).resolve()
    if base not in p.parents or p.suffix.lower() not in (".mp4", ".jpg", ".txt", ".json"):
        return None
    return p if p.is_file() else None
