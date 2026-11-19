"""Speech transcription with faster-whisper (CTranslate2).

* Audio is read from the 16 kHz WAV in ~10 minute chunks, so an 8 hour stream
  never has to be loaded into RAM.
* Chunk boundaries are moved to the quietest point nearby so words are not cut.
* Each finished chunk is checkpointed; a retried job resumes where it stopped.
* The CUDA path is verified with a real encode; failures fall back step by step
  (float16 -> int8_float16 -> int8 -> CPU) instead of assuming the GPU works.
"""
from __future__ import annotations

import json
import threading
import time
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from .. import cuda_env, hardware, settings_store
from ..config import MODELS_DIR
from ..jobs import JobContext

cuda_env.setup()

SR = 16000
CHUNK_SEC = 600
_model_lock = threading.Lock()
_model: Any = None
_model_key: tuple | None = None

MODEL_SIZES_MB = {"tiny": 75, "base": 145, "small": 485, "medium": 1500, "large-v3": 3100,
                  "large-v3-turbo": 1600, "distil-large-v3": 1500}


def _resolve(cfg: dict) -> tuple[str, str, str]:
    rec = hardware.detect()["recommended"]
    model = cfg.get("model", "auto")
    device = cfg.get("device", "auto")
    compute = cfg.get("compute_type", "auto")
    if device == "auto":
        device = rec["whisper_device"]
    if model == "auto":
        model = rec["whisper_model"] if device == "cuda" else "small"
    if compute == "auto":
        compute = rec["whisper_compute_type"] if device == "cuda" else "int8"
    return model, device, compute


def _load(model: str, device: str, compute: str, allow_download: bool, log: Callable[[str], None]):
    from faster_whisper import WhisperModel
    try:
        return WhisperModel(model, device=device, compute_type=compute, download_root=str(MODELS_DIR),
                            local_files_only=True)
    except Exception as err:  # noqa: BLE001 - not cached yet
        if not allow_download:
            raise RuntimeError(f"Whisper model '{model}' is not downloaded and model downloads are disabled "
                               "in Settings → Privacy.") from err
        log(f"Downloading Whisper model '{model}' (~{MODEL_SIZES_MB.get(model, '?')} MB, first run only) "
            "from Hugging Face…")
        return WhisperModel(model, device=device, compute_type=compute, download_root=str(MODELS_DIR))


def get_model(log: Callable[[str], None] = print):
    """Load (or reuse) the Whisper model, verifying the device actually works."""
    global _model, _model_key
    s = settings_store.load()
    cfg = s["transcription"]
    model, device, compute = _resolve(cfg)
    with _model_lock:
        if _model is not None and _model_key == (model, device, compute):
            return _model
        attempts: list[tuple[str, str]] = []
        if device == "cuda":
            for ct in [compute, "float16", "int8_float16", "int8"]:
                if (("cuda", ct)) not in attempts:
                    attempts.append(("cuda", ct))
        attempts.append(("cpu", "int8"))
        last_err = None
        for dev, ct in attempts:
            try:
                log(f"Loading Whisper '{model}' on {dev.upper()} ({ct})")
                m = _load(model, dev, ct, s["privacy"]["allow_model_downloads"], log)
                # Real verification: one encoder pass over one second of silence.
                segs, _ = m.transcribe(np.zeros(SR, dtype=np.float32), language="en", vad_filter=False,
                                       without_timestamps=True)
                list(segs)
                _model, _model_key = m, (model, device, compute)
                hardware.runtime_status.update({"whisper_device": dev, "whisper_compute_type": ct,
                                                "whisper_model": model, "whisper_error": last_err})
                if dev != device or ct != compute:
                    log(f"Using fallback {dev}/{ct} (preferred {device}/{compute} failed: {last_err})")
                return m
            except Exception as e:  # noqa: BLE001
                last_err = f"{dev}/{ct}: {e}"
                log("Whisper load failed – " + last_err[:300])
        raise RuntimeError(f"Could not load any Whisper configuration. Last error: {last_err}")


def unload() -> None:
    global _model, _model_key
    with _model_lock:
        _model, _model_key = None, None


def _boundaries(total: float, rms_db: np.ndarray | None, hop: float) -> list[tuple[float, float]]:
    cuts = [0.0]
    t = CHUNK_SEC
    while t < total - 30:
        cut = t
        if rms_db is not None and len(rms_db):
            lo, hi = int((t - 20) / hop), int((t + 20) / hop)
            window = rms_db[max(0, lo):min(len(rms_db), hi)]
            if len(window):
                cut = (max(0, lo) + int(np.argmin(window))) * hop
        cuts.append(cut)
        t = cut + CHUNK_SEC
    cuts.append(total)
    return list(zip(cuts[:-1], cuts[1:]))


def _read(wav: wave.Wave_read, start: float, end: float) -> np.ndarray:
    wav.setpos(int(start * SR))
    raw = wav.readframes(int((end - start) * SR))
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def _clean(segments: list[dict]) -> list[dict]:
    """Drop typical Whisper hallucinations (repeats over silence, empty text)."""
    out: list[dict] = []
    for s in segments:
        text = s["text"].strip()
        if not text:
            continue
        if s.get("no_speech_prob", 0) > 0.7 and s.get("avg_logprob", 0) < -1.0:
            continue
        if len(out) >= 2 and out[-1]["text"] == text and out[-2]["text"] == text:
            continue
        out.append(s)
    return out


def transcribe(ctx: JobContext, wav_path: Path, out_dir: Path, language: str | None,
               rms_db: np.ndarray | None, hop: float, on_progress: Callable[[float], None]) -> dict:
    s = settings_store.load()["transcription"]
    model = get_model(ctx.log)
    dev = hardware.runtime_status.get("whisper_device")
    batched = None
    if dev == "cuda":
        from faster_whisper import BatchedInferencePipeline
        batched = BatchedInferencePipeline(model=model)

    with wave.open(str(wav_path), "rb") as wav:
        total = wav.getnframes() / SR
        chunks = _boundaries(total, rms_db, hop)
        ckpt_path = out_dir / "transcript.chunks.jsonl"
        done: dict[int, dict] = {}
        if ckpt_path.exists():
            for line in ckpt_path.read_text(encoding="utf-8").splitlines():
                try:
                    rec = json.loads(line)
                    if rec.get("model") == hardware.runtime_status.get("whisper_model"):
                        done[rec["index"]] = rec
                except ValueError:
                    pass
            if done:
                ctx.log(f"Resuming transcription: {len(done)}/{len(chunks)} chunks already done")
        lang = None if language in (None, "", "auto") else language
        if lang is None and done:
            lang = next(iter(done.values())).get("language")
        t0 = time.time()
        for i, (cs, ce) in enumerate(chunks):
            ctx.check()
            if i in done:
                on_progress(ce / total)
                continue
            audio = _read(wav, cs, ce)
            if audio.size < SR // 2:
                continue
            kwargs: dict[str, Any] = dict(language=lang, word_timestamps=True, beam_size=int(s.get("beam_size", 5)),
                                          condition_on_previous_text=False)
            if batched is not None:
                gen, info = batched.transcribe(audio, batch_size=12, **kwargs)
            else:
                gen, info = model.transcribe(audio, vad_filter=bool(s.get("vad_filter", True)), **kwargs)
            if lang is None:
                lang = info.language
                ctx.log(f"Detected language: {lang} (p={info.language_probability:.2f})")
            segs = []
            for seg in gen:
                ctx.check()
                words = [{"s": round(cs + w.start, 3), "e": round(cs + w.end, 3), "w": w.word,
                          "p": round(w.probability, 3)} for w in (seg.words or [])]
                segs.append({"start": round(cs + seg.start, 3), "end": round(cs + seg.end, 3),
                             "text": seg.text.strip(), "avg_logprob": round(seg.avg_logprob, 3),
                             "no_speech_prob": round(seg.no_speech_prob, 3), "words": words})
                frac = (cs + seg.end) / total
                elapsed = time.time() - t0
                on_progress(frac)
                ctx.op(f"Transcribing {fmt_time(cs + seg.end)} / {fmt_time(total)}"
                       f"  ·  chunk {i + 1}/{len(chunks)}  ·  {elapsed:.0f}s elapsed")
            rec = {"index": i, "start": cs, "end": ce, "language": lang, "segments": segs,
                   "model": hardware.runtime_status.get("whisper_model")}
            with ckpt_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
            done[i] = rec
            on_progress(ce / total)
    segments: list[dict] = []
    for i in sorted(done):
        segments.extend(done[i]["segments"])
    segments = _clean(segments)
    return {"language": lang or "en", "duration": total, "segments": segments,
            "model": hardware.runtime_status.get("whisper_model"),
            "device": hardware.runtime_status.get("whisper_device"),
            "compute_type": hardware.runtime_status.get("whisper_compute_type")}


def fmt_time(t: float) -> str:
    t = int(max(0, t))
    h, r = divmod(t, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
