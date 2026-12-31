import shutil
import subprocess

import numpy as np
import pytest

from app.pipeline import punch, render

S = {**punch.DEFAULTS, "enabled": True}
LOUD = np.full(600, 6.0)


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    path = tmp_path / "punch_in.json"
    monkeypatch.setattr(punch, "CONFIG", path)
    return path


def say(text, at=1.0):
    return [{"w": w, "s": at + i * 0.3, "e": at + i * 0.3 + 0.2} for i, w in enumerate(text.split())]


def hits(text, sens, excite=None, **kw):
    return bool(punch.find(say(text), 0, 30, excite, {**S, "sensitivity": sens, **kw}))


@pytest.mark.parametrize("text,excite,expected", [
    ("ternyata begitu saja.", None, [False, True, True]),
    ("ternyata 3 kali!", LOUD, [True, True, True]),
    ("apa kamu yakin?", LOUD, [False, False, True]),
    ("apa kamu yakin?", None, [False, False, False]),
    ("ada 25 orang.", LOUD, [False, False, False]),
    ("3.", LOUD, [False, False, False]),
    ("?!", LOUD, [False, False, False]),
    ("biasa saja kok.", LOUD, [False, False, False]),
])
def test_triggers_by_sensitivity(text, excite, expected):
    assert [hits(text, s, excite) for s in (0.0, 0.5, 1.0)] == expected


@pytest.mark.parametrize("duration,fits", [(1.0, True), (4.0, False)])
def test_zoom_must_finish_inside_clip(duration, fits):
    s = {**S, "duration": duration}
    assert bool(punch.find(say("penting.", 7), 0, 10, None, s)) is fits
    assert bool(punch.find([], 0, 10, None, {**s, "manual": [7]})) is fits


def test_clip_offset_and_interval():
    words = say("penting.", 101) + say("penting.", 103) + say("penting.", 112)
    assert punch.find(words, 100, 130, None, S) == [1, 12]


@pytest.mark.parametrize("raw", ["{rusak", "[1]", '{"enabled": "yes"}'])
def test_broken_config_is_safe(config, raw):
    config.write_text(raw)
    warn = []
    assert punch.settings({}, warn)["enabled"] is False and warn


def test_bad_values_fall_back(config):
    config.write_text('{"enabled": true, "intensity": 9, "duration": "x", "ramp": 2}')
    s = punch.settings({"punch": {"sensitivity": True, "manual": ["a"]}})
    assert (s["enabled"], s["intensity"], s["duration"], s["ramp"]) == (True, 0.12, 2.0, 1.0)
    assert s["sensitivity"] == 0.5 and s["manual"] == []


def test_config_change_marks_preview_stale(config):
    clip, project = {"id": "c", "start": 0, "end": 10}, {"id": "p", "settings": {}}
    off = render.preview_signature(clip, project)
    config.write_text('{"enabled": true}')
    on = render.preview_signature(clip, project)
    config.write_text('{"enabled": true, "intensity": 0.2}')
    assert len({off, on, render.preview_signature(clip, project)}) == 3


def test_captions_do_not_move(tmp_path):
    """Same subtitle on black, with and without zoom: every frame must be identical."""
    (tmp_path / "s.ass").write_text(
        "[Script Info]\nPlayResX: 270\nPlayResY: 480\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour\n"
        "Style: D,Arial,30,&H00FFFFFF\n[Events]\nFormat: Start, End, Style, Text\n"
        "Dialogue: 0:00:00.00,0:00:03.00,D,SUBTITLE\n")

    def frames(vf):
        return subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
                               "color=black:s=270x480:d=3", "-vf", vf + ",ass=s.ass", "-f", "framemd5", "-"],
                              cwd=tmp_path, check=True, capture_output=True).stdout

    plain = frames("null")
    black = subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=black:s=270x480:d=3",
                            "-f", "framemd5", "-"], check=True, capture_output=True).stdout
    assert plain.split()[-1] != black.split()[-1]  # the caption really was drawn
    assert frames("null" + punch.filters([0.5], 270, 480, S)) == plain
