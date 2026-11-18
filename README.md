# ClipForge Studio

A local AI video-clipping studio. It turns long videos, YouTube/VOD links and multi-hour livestream
recordings into vertical short clips with face-tracked reframing and animated captions. It runs
entirely on your own computer at **http://localhost:3000**. There's no cloud service and no account,
and nothing is uploaded.

## Quick start (Windows)

1. Double-click **`start.bat`**.
   * The first run installs everything automatically (Python packages, GPU libraries if an NVIDIA
     card is present, the face-detection model, and the UI build). It takes a few minutes.
   * The first transcription downloads the Whisper speech model once (large-v3-turbo ≈ 1.6 GB on
     GPU, small ≈ 0.5 GB on CPU).
2. Your browser opens at http://localhost:3000.
3. **`stop.bat`** shuts everything down. **`setup.bat`** repairs or reinstalls dependencies.

Requirements: Windows 10/11, Python 3.10+ (tested with 3.14), Node.js 20+ (tested with 22), and
FFmpeg on PATH (`winget install Gyan.FFmpeg`; setup offers to install it). An NVIDIA GPU is optional.

`start.bat` checks dependencies, rebuilds the UI if its source changed, and starts the API
(127.0.0.1:8000) and UI (127.0.0.1:3000) in two minimized log windows. It never starts a second copy:
if the app is already running, it reuses it and just opens the browser.

## Workflow

1. **New Project.** Pick one of three sources:
   * **YouTube / URL**: paste a link, press *Check link* to see the title, thumbnail, duration and
     source, then import.
   * **Local video**: drag and drop MP4/MOV/MKV/WEBM/AVI (anything FFmpeg reads). Shows upload
     progress, resolution, duration and size.
   * **Livestream recording**: point to a file on disk (used in place, no copy; best for 1–8 h
     streams), upload it, or paste a finished VOD link.
2. **Clip preferences.** Choose the content style, **Gaming Mode**, clip length (15/30/45/60/90 s or
   custom), number of clips or density, preferred moment types, language and caption preset.
3. **Start AI analysis.** The project page shows the live stages: importing → extracting audio →
   transcribing → analyzing → finding moments → generating clips. Progress comes from the actual work
   (FFmpeg time, transcribed seconds, frames analyzed). Jobs can be cancelled and retried, and a retry
   reuses finished stages and transcript chunks.
4. **Review.** Every clip shows a thumbnail, title, timestamps, duration, tags, a 0–100 ranking score
   with a per-dimension breakdown, the reason it was picked, the transcript, and social suggestions.
   You can select or reject clips, preview the original segment, add a manual clip, re-detect with
   new settings, or ask for fresh candidates.
5. **Edit.** The editor has a live 9:16/1:1/16:9 preview of the exact FFmpeg layout, playback,
   timeline trimming with a waveform, precise timestamp inputs, and these panels:
   * **Reframe**: auto face tracking, center or manual crop, zoom, drag-to-position, lock crop;
     layouts *Reframe crop*, *Full frame + blur*, *Facecam + gameplay split* and *Gameplay + cam
     overlay*; facecam box editing.
   * **Captions**: 7 presets plus custom font, size, colors, highlight, outline, shadow, box
     background, position, characters per line, lines, and the animations highlight / pop / karaoke /
     word-by-word / fade.
   * **Text**: edit the transcript (captions update), adjust timing offsets.
   * **Social**: title, hook, Shorts title, description, hashtags and caption, with copy buttons.
   * **Export**: 1080/720/480p, aspect, quality or bitrate, NVENC or CPU, burned or no subtitles,
     loudness normalization, text watermark, file name, a real FFmpeg preview render, and the list of
     past exports.
6. **Export.** Export one clip, the checked/selected clips, or ZIP them. Existing files are never
   overwritten without asking: a single export asks *Overwrite / Keep both*, and batch exports always
   keep both.
7. **Clip Library.** Every exported MP4 across projects, with inline playback, download, *Show in
   Explorer* and ZIP. The second tab lists every selected clip.

Keyboard shortcuts in the editor: `Space` play/pause, `←/→` seek 1 s (`Shift` = 5 s), `I`/`O` set the
start/end at the playhead.

## How clips are found (no API key needed)

```
video ─▶ FFmpeg ─▶ 16 kHz WAV ─▶ loudness / silence / excitement (10 Hz)
                     │
                     └▶ faster-whisper (10-min chunks, cut at quiet points, checkpointed) ─▶ words
video ─▶ FFmpeg 96px gray @2 fps ─▶ scene cuts + motion     (runs in parallel with transcription)
video ─▶ 36 sampled frames ─▶ YuNet faces ─▶ face presence + facecam rectangle (persistent-edge refinement)

words ─▶ sentences ─▶ candidate windows
         • sentence-aligned (start and end on sentence boundaries, within min/max duration)
         • reaction-anchored (loud-voice / motion peaks, with lead-in context, snapped to pauses)
      ─▶ 10 scores: hook, context completeness, emotion, information, story, audio clarity,
                    visual quality, engagement, ending quality, standalone clarity
      ─▶ content-style weights (podcast, gaming, educational, …), duration fit, silence and
         intro/outro penalties, preferred-moment boosts
      ─▶ greedy selection without overlap or repeated ideas (topic-word overlap) ─▶ boundary
         refinement (drop leading "um", include the reaction that follows)
```

* **Excitement** is loudness relative to a robust local baseline of the speaker's own voice (40th
  percentile of voiced frames, ±3 min). Shouting and reactions are +6–15 dB above it, so this works
  equally for whisper-quiet podcasts and loud streamers.
* **Scores are an internal ranking indicator**, not a prediction of views. Every clip's *reason*
  lists the concrete evidence (the hook phrase, laughter, the reaction peak time, the % of loud
  frames, and warnings such as "starts with 'so'").
* **Titles, hooks and hashtags** are built from the clip's own transcript and keywords, so nothing
  is invented.

### Gaming Mode

* Moment detection weights voice excitement, on-screen motion bursts, reaction vocabulary (rage,
  fails, wins, clutch, jumpscares) and GTA-specific terms (cops, wanted, heist, chase, …).
  Reaction-anchored candidates include the gameplay lead-up, so each clip contains both the event
  and the reaction.
* The **facecam is detected automatically**: a small, stable face cluster away from the frame center,
  with its overlay border located from straight edges that persist across frames. Then:
  * The default layout is **Facecam + gameplay split** (cam on top), or *Full frame + blur* when no
    cam is found.
  * The gameplay crop slides away from the cam region so the facecam isn't shown twice.
  * Auto face-reframing ignores the facecam, so the crop never chases the streamer's face off the
    gameplay.
* All four gaming layouts are available: full gameplay vertical crop, gameplay + facecam overlay,
  split, and any of them with animated captions (Gaming caption preset).

### Optional AI review

In *Settings → AI analysis* you can add a model that re-ranks the top candidates and writes the
titles:

* **Ollama** runs on this PC, so transcripts never leave the computer.
* **Claude API** (Anthropic SDK, default `claude-opus-5-5`, low effort, structured JSON output).
* **Any OpenAI-compatible endpoint.**

Only the **transcript text** of the top candidates is sent, never video or audio. The final score is
55% AI and 45% local. If the AI call fails, the local result is used and the failure is shown on the
project. API keys are stored in `data/settings.json` and are never sent to the browser.

## Architecture

```
frontend/  Next.js 16 + React 19 + Tailwind 4 (client-rendered UI, port 3000)
backend/   FastAPI on 127.0.0.1:8000
  app/main.py            REST API, range-streamed media, host-header guard (anti DNS-rebinding)
  app/jobs.py            durable SQLite job queue, 2 worker lanes (analysis | render), cancel/retry
  app/hardware.py        OS/CPU/RAM/GPU/CUDA/FFmpeg/encoder/disk detection (real test encodes)
  app/pipeline/
    importer.py          yt-dlp metadata + download (no cookies, refuses DRM/live/playlists)
    media.py             ffprobe, FFmpeg runner with real progress, audio extraction, proxies
    transcribe.py        faster-whisper, chunked + checkpointed, GPU verification + fallback chain
    audio_analysis.py    RMS, silence, excitement
    visual_analysis.py   scene cuts, motion, face survey, facecam detection
    faces.py             YuNet (OpenCV DNN) with Haar fallback
    moments.py           candidate generation, 10-dimension scoring, selection, reasons
    social.py            local titles / hooks / hashtags
    llm.py               optional Ollama / Claude / OpenAI-compatible review
    reframe.py           crop geometry, face tracking, active-speaker heuristic, smoothing
    captions.py          caption layout (shared by preview + export), ASS generation, transcript edits
    render.py            FFmpeg filter graphs for all layouts, NVENC→x264 fallback, exports
    process.py           job handlers (process / render / zip)
data/      (created at runtime) clipforge.db, settings.json, projects/, exports/, models/, tmp/
```

* **Long recordings:** audio is streamed into a WAV and analyzed in 1-minute blocks. Whisper reads
  10-minute chunks, and each finished chunk is checkpointed. Visual analysis pipes tiny grayscale
  frames from FFmpeg (keyframes only for streams over 3 h). Nothing loads the whole video into memory.
* **Preview = export:** the editor draws each layout on a canvas using the same crop math as the
  FFmpeg graph, and captions are laid out by the backend for both the preview overlay and the
  burned-in ASS file.
* **Hardware:** the GPU is used only after a real test. CUDA transcription runs a probe encode and
  falls back float16 → int8_float16 → int8 → CPU. NVENC is verified with a test encode, and a failed
  NVENC export is retried on x264 automatically.

## Privacy

* The API and UI listen on 127.0.0.1 only. CORS only allows the local UI, and the API rejects
  foreign Host headers.
* There's no telemetry or analytics. Next.js telemetry is disabled and Hugging Face telemetry is off.
* Network access happens only for URL imports you start, the one-time model downloads (which can be
  disabled in Settings), and an online AI provider if you enable one.
* Deleting a project removes its folder in `data/projects`. Files you referenced in place are never
  touched.

## Limitations (honest list)

* **Speaker identification** is visual (which tracked face's mouth is moving). There's no audio
  diarization, because pyannote needs a Hugging Face account token and PyTorch.
* **Emotion and tone** come from loudness dynamics plus phrase lexicons. There's no
  acoustic-emotion model.
* The local phrase lexicons are English. Other languages get accurate transcription and the
  audio/visual signals, but weaker text-based scoring; an AI provider fixes that.
* Game-specific visual understanding (kill feeds, wanted stars) isn't parsed. Gaming detection relies
  on voice reactions, motion bursts and scene cuts.
* Caption fonts are system fonts referenced by name, so other machines need the same fonts installed.

See [docs/RESEARCH.md](docs/RESEARCH.md) for the component evaluation and licenses.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Backend offline" in the sidebar | Look at the minimized *ClipForge API* window; restart with `start.bat`. |
| Transcription runs on CPU although you have an NVIDIA GPU | *Settings → Hardware* shows the fallback reason. Run `setup.bat` to (re)install `nvidia-cublas-cu12` and update the NVIDIA driver. |
| A URL import fails | Private, members-only, age-restricted, DRM-protected and live-in-progress videos are refused by design. Download the file yourself if you have the rights, then import it locally. |
| Port 3000/8000 busy | `stop.bat`, or close the other program using the port. |
| Want a different data location | Set the `CLIPFORGE_DATA_DIR` environment variable before `start.bat`. |
