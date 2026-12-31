---
name: clipforge-autoclip
description: Automatically turn a YouTube/VOD URL or local video path pasted by the user into reviewed, quality-checked vertical clips using this ClipForge repository. Use whenever the user sends a video URL or asks to make clips.
---

# ClipForge Autoclip — URL in, finished clips out

## User experience

The user should only need to paste a YouTube/VOD URL (or provide a video file path). Do not ask them to choose timestamps, manually edit JSON, open the UI, or run terminal commands. Use sensible defaults and handle the workflow yourself when the current environment genuinely has access to the ClipForge runtime.

## First: verify that execution is possible

1. Confirm this workspace is the `ickyyrmd-droid/clipforge` repository and inspect the current branch/working tree. Do not overwrite unrelated user changes.
2. Determine whether this is a local Claude Code/workspace with access to the user's actual machine, or merely a GitHub-connected chat/cloud sandbox.
3. Check for a local ClipForge backend at `http://127.0.0.1:8000/api/health`. The CLI starts the backend if it is not running.
4. Find an installed Python environment in this order:
   - Windows: `backend/.venv/Scripts/python.exe`
   - macOS/Linux: `backend/.venv/bin/python`
   - Otherwise, use `python` / `python3` only if it can import the project's installed dependencies.
5. If no local runtime, interpreter, or permission to execute on the user's PC is available, stop and explain the exact limitation. A GitHub connection alone does not grant access to the user's localhost, files, GPU, or Windows desktop. Never pretend that a cloud sandbox run processed the user's PC.
6. Do not silently install large dependencies or AI models in a remote sandbox. On the user's local Windows checkout, the supported first-run setup is `scripts/setup.ps1`; it installs backend/frontend dependencies and may download model files. Explain before triggering a large install if the environment requires user approval.

## Process a pasted URL or file

Use the repository's existing pipeline; do not create a parallel downloader, transcriber, clipper, or renderer.

### 1. Analyze

Run from the repository root, using the detected interpreter:

```text
<python> -I scripts/autoclip.py analyze "<URL-or-file-path>"
```

- Default auto-detection is preferred. The pipeline selects gaming/podcast/general style and clip count from source metadata and duration.
- Do not force podcast mode unless the source metadata or the user makes it clear.
- Wait for completion. Capture the actual console output and project ID.
- Read `data/autoclip/<project_id>/candidates.json` after successful analysis.

### 2. Editorial review

Act as a professional short-form video editor using only the real transcript and candidate metadata.

- Review every candidate's transcript, title, hook, duration, and reason for selection.
- Keep strong moments with a complete thought and enough context. Reject repetitive, misleading, low-context, or weak candidates. Clip-count targets are not quotas.
- Avoid invented quotes, claims, names, facts, or emotional reactions.
- Fix start/end boundaries only when the transcript shows a cut-off sentence or missing context.
- Create `data/autoclip/<project_id>/edits.json` with supported fields:
  `id`, `title`, `hook`, `description`, `hashtags`, `category`, `reject`, `start`, `end`.
- Keep titles compelling but truthful, in the source language unless the user asks otherwise.

### 3. Export

Run:

```text
<python> -I scripts/autoclip.py export <project_id> --edits "data/autoclip/<project_id>/edits.json"
```

Wait until all exports and quality checks finish. Do not report success based only on a job being queued.

### 4. Quality control

- Read the generated `SUMMARY_JSON` and `clip_report.txt`.
- Inspect contact sheets in the output's `metadata/contact_sheets/` directory when image inspection is available. Check face framing, crop, captions, and obvious visual defects.
- Confirm output files exist, are non-empty, and QC passed. The pipeline checks H.264, 1080×1920, audio presence, duration, full decode, black frames, silence, and A/V length.
- Do not claim smooth motion, accurate lip sync, or aesthetic quality unless the rendered video/contact sheets were actually inspected. A contact sheet cannot prove smooth motion; state that limitation.
- If export fails, report the exact failed stage and real error. Do not invent fallback results.
- If YouTube or model downloads fail because of DNS/network restrictions, report that as an environment/network failure. Do not label it a code defect without evidence. Do not repeatedly retry an unchanged DNS failure.
- If no clips are selected, say so and show the actual reason rather than manufacturing clips.

### 5. Deliver

Report:
- number of clips that passed QC and number rejected;
- output folder path;
- each clip's filename, title, and duration;
- processing time;
- any warnings or checks that could not be performed.

## Important runtime boundary

This pipeline talks to a local API at `127.0.0.1:8000` and writes files to the machine running Python. A Claude web chat with GitHub access is not automatically connected to the user's Windows PC. If the current environment is remote and cannot reach the user's local API or files, do not claim to have completed a local render. Ask only for the minimum next step needed to run this in a local Claude Code workspace.

## Safety and project discipline

- Never expose or request API keys, cookies, browser profiles, or account passwords.
- Do not bypass DRM, private/member-only restrictions, or platform access controls.
- Do not modify source code just to get past an external network outage.
- Do not commit generated media, model weights, caches, `.venv`, or user data.
- Do not change Smart Punch-In defaults or unrelated rendering behavior as part of a normal clip request.
- Keep the user's workflow simple: URL first, then do the work and return real results.
