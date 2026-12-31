"""Smart punch-in: brief zooms on emphasised sentences (text first, loudness second)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

CONFIG = Path(__file__).resolve().parents[3] / "punch_in.json"
DEFAULTS = {"enabled": False, "intensity": 0.12, "duration": 2.0, "ramp": 0.3,
            "min_interval": 6.0, "sensitivity": 0.5, "manual": []}  # manual: seconds from clip start
EMPHASIS = re.compile(r"\b(ternyata|justru|jangan|penting|bayangkan|serius|gila|rahasia|masalahnya|"
                      r"intinya|never|secret|crazy|actually|important|imagine)\b", re.I)


RANGES = {"intensity": (0.0, 0.3), "duration": (0.5, 8.0), "ramp": (0.05, 2.0),
          "min_interval": (0.0, 60.0), "sensitivity": (0.0, 1.0)}


def _apply(s: dict, data, source: str, warn: list[str]) -> None:
    """Copy only valid values; anything else is reported and ignored."""
    if not isinstance(data, dict):
        warn.append(f"{source}: must be a JSON object, ignored")
        return
    for k, v in data.items():
        number = isinstance(v, (int, float)) and not isinstance(v, bool)
        if k == "enabled" and isinstance(v, bool):
            s[k] = v
        elif k in RANGES and number and RANGES[k][0] <= v <= RANGES[k][1]:
            s[k] = float(v)
        elif k == "manual" and isinstance(v, list) and len(v) <= 20 and all(
                isinstance(t, (int, float)) and not isinstance(t, bool) and 0 <= t < 36000 for t in v):
            s[k] = v
        else:
            warn.append(f"{source}: invalid '{k}', using default")


def settings(edit: dict, warn: list[str] | None = None) -> dict:
    warn = [] if warn is None else warn
    s = dict(DEFAULTS)
    if CONFIG.exists():
        try:
            _apply(s, json.loads(CONFIG.read_text(encoding="utf-8-sig")), "punch_in.json", warn)
        except (OSError, ValueError) as e:
            warn.append(f"punch_in.json unreadable, punch-in off: {e}")
    if edit.get("punch") is not None:
        _apply(s, edit["punch"], "clip setting", warn)
    s["ramp"] = min(s["ramp"], s["duration"] / 2)
    return s


def find(words: list[dict], start: float, end: float, excite, s: dict, hz: int = 10) -> list[float]:
    """Punch times relative to the clip start; every zoom finishes inside the clip.

    Sensitivity 0: emphasis word plus strong extra signals. 0.5: emphasis word.
    Near 1: also punctuation with raised voice. Numbers or loudness alone never trigger.
    """
    length, dur = end - start, s["duration"]
    if s["manual"]:
        return sorted({float(t) for t in s["manual"] if t + dur <= length})
    sentences, cur = [], []
    for w in words:
        cur.append(w)
        if str(w["w"]).strip().endswith((".", "!", "?")):
            sentences.append(cur)
            cur = []
    if cur:
        sentences.append(cur)
    threshold = 0.9 - 0.7 * s["sensitivity"]
    scored = []
    for sen in sentences:
        text = " ".join(str(w["w"]).strip() for w in sen)
        keyword = bool(EMPHASIS.search(text))
        punct = text.endswith(("!", "?")) and any(c.isalpha() for c in text)
        loud = 0.0
        if excite is not None:
            seg = excite[max(0, int(sen[0]["s"] * hz)):int(sen[-1]["e"] * hz) + 1]
            if len(seg):
                loud = float(np.clip(np.percentile(seg, 90) / 6, 0, 1))
        if not keyword and not (punct and loud >= 0.5 and len(sen) >= 3):
            continue
        score = 0.55 * keyword + 0.2 * punct + 0.05 * bool(re.search(r"\d", text)) + 0.25 * loud
        t = sen[0]["s"] - start
        if score >= threshold - 1e-9 and -0.3 <= t and max(t, 0) + dur <= length:
            scored.append((score, max(t, 0.0)))
    picked: list[float] = []
    for _, t in sorted(scored, key=lambda x: (-x[0], x[1])):
        if all(abs(t - p) >= s["min_interval"] for p in picked):
            picked.append(t)
    return sorted(picked)


def filters(times: list[float], W: int, H: int, s: dict) -> str:
    """FFmpeg filter chain that eases in and out around each time. Empty if nothing to do."""
    if not times:
        return ""
    r, d = max(0.05, float(s["ramp"])), float(s["duration"])
    env = "+".join(f"clip((t-{t:.2f})/{r},0,1)*clip(({t + d:.2f}-t)/{r},0,1)" for t in times)
    z = f"(1+{min(0.3, float(s['intensity'])):.3f}*min(1,{env}))"
    return (f",scale=w='2*trunc({W}*{z}/2)':h='2*trunc({H}*{z}/2)':eval=frame,"
            f"crop={W}:{H}:x='({W}*{z}-{W})/2':y='({H}*{z}-{H})*0.4'")
