"""Local application settings stored in data/settings.json.

API keys never leave the backend: ``public_settings`` masks them before they are
sent to the browser.
"""
from __future__ import annotations

import copy
import json
import threading
from typing import Any

from .config import SETTINGS_PATH

_lock = threading.Lock()

DEFAULTS: dict[str, Any] = {
    "transcription": {
        "model": "auto",          # auto | tiny | base | small | medium | large-v3 | large-v3-turbo | distil-large-v3
        "device": "auto",         # auto | cuda | cpu
        "compute_type": "auto",   # auto | float16 | int8_float16 | int8 | float32
        "beam_size": 5,
        "vad_filter": True,
    },
    "ai": {
        "provider": "none",       # none | ollama | openai | anthropic
        "ollama_url": "http://127.0.0.1:11434",
        "ollama_model": "llama3.1:8b",
        "openai_base_url": "https://api.openai.com/v1",
        "openai_model": "gpt-4o-mini",
        "openai_api_key": "",
        "anthropic_model": "claude-haiku-5-5",
        "anthropic_api_key": "",
        "max_candidates": 30,
    },
    "export": {
        "encoder": "auto",        # auto | nvenc | x264
        "quality": "balanced",    # high | balanced | small
        "resolution": "1080",
        "aspect": "9:16",
        "normalize_audio": True,
    },
    "privacy": {
        "allow_model_downloads": True,
    },
}

SECRET_KEYS = {("ai", "openai_api_key"), ("ai", "anthropic_api_key")}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict[str, Any]:
    with _lock:
        if SETTINGS_PATH.exists():
            try:
                data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            except ValueError:
                data = {}
        else:
            data = {}
    return _merge(DEFAULTS, data)


def save(patch: dict[str, Any]) -> dict[str, Any]:
    current = load()
    patch = {sec: {k: v for k, v in vals.items() if not k.endswith("_set")} if isinstance(vals, dict) else vals
             for sec, vals in patch.items()}
    # An empty string or the masked placeholder for a secret means "unchanged".
    for section, key in SECRET_KEYS:
        val = (patch.get(section) or {}).get(key)
        if val is not None and (val == "" or set(val) <= {"•"} or val.startswith("••••")):
            patch[section].pop(key)
    merged = _merge(current, patch)
    with _lock:
        SETTINGS_PATH.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    return merged


def clear_secret(section: str, key: str) -> None:
    current = load()
    if (section, key) in SECRET_KEYS:
        current[section][key] = ""
        with _lock:
            SETTINGS_PATH.write_text(json.dumps(current, indent=2), encoding="utf-8")


def public_settings() -> dict[str, Any]:
    s = load()
    for section, key in SECRET_KEYS:
        v = s[section].get(key) or ""
        s[section][key] = ("••••" + v[-4:]) if v else ""
        s[section][key + "_set"] = bool(v)
    return s
