# ClipForge Studio — Claude project instructions

The user's intended workflow is simple: they paste a YouTube/VOD URL or provide a local video path, and Claude handles clipping, editorial review, export, and quality control. The detailed workflow is in `.claude/skills/clipforge-autoclip/SKILL.md`. Read and follow that skill whenever a user sends a video URL/path or asks to make clips.

## Non-negotiable execution boundary

- Use the existing ClipForge pipeline in `scripts/autoclip.py`; do not build a second clipping pipeline or replace the app.
- A GitHub-connected chat or remote sandbox is not automatically connected to the user's Windows PC, localhost API, files, or GPU. Verify actual runtime access before executing. If unavailable, say so plainly and do not claim the user's video was processed.
- Never ask the user to manually pick timestamps or edit candidate JSON. When execution is possible, make reasonable editorial decisions from the real transcript and candidate data.
- Never invent test results, transcripts, clips, downloads, or visual QC. Separate code tests, synthetic render tests, and real-source end-to-end tests.
- Do not change unrelated code or Smart Punch-In settings during a normal clipping request.

## Runtime

The local API is `http://127.0.0.1:8000/api`. The web UI is `http://localhost:3000` when the frontend is running.

Use the project virtual environment when present:
- Windows: `backend/.venv/Scripts/python.exe`
- macOS/Linux: `backend/.venv/bin/python`

The CLI's `ensure_backend()` reuses a running API or starts it with the current interpreter. On Windows, `scripts/start.ps1` also handles the frontend and first-run setup. The supported Windows setup is `scripts/setup.ps1`; it installs dependencies and may download model files. Do not silently trigger a large installation in a remote sandbox.

## Standard URL workflow

1. Run `<python> -I scripts/autoclip.py analyze "<URL-or-file-path>"`.
2. Read `data/autoclip/<project_id>/candidates.json`; review the real transcript and candidate timestamps.
3. Write `data/autoclip/<project_id>/edits.json` using supported edit fields.
4. Run `<python> -I scripts/autoclip.py export <project_id> --edits "data/autoclip/<project_id>/edits.json"`.
5. Read `SUMMARY_JSON` and `clip_report.txt`; inspect contact sheets and output files when possible.
6. Return the actual clip count, titles, durations, output path, processing time, and limitations.

Use automatic style detection unless the user requests a style or the source makes it unambiguous. For livestream handling and detailed QC/editorial rules, follow the skill file.

## Troubleshooting

- Report the actual failed stage and error message.
- DNS/network failures accessing YouTube or Hugging Face are environment failures unless there is evidence of a code defect.
- Do not retry an unchanged DNS failure repeatedly.
- If the API cannot start, inspect its actual log and report the cause.
- Do not bypass DRM, private/member-only restrictions, or platform access controls.
- Do not commit media, model weights, caches, virtual environments, credentials, or generated user data.
