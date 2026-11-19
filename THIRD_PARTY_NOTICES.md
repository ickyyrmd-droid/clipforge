# Third-party notices

ClipForge Studio is MIT-licensed (see [LICENSE](LICENSE)). It builds on the open-source projects
below. Python and npm packages are installed from their registries by `setup.bat`, so they aren't
redistributed in this repository. Their own licenses apply. See [docs/RESEARCH.md](docs/RESEARCH.md)
for why each component was chosen.

## Bundled in this repository

| File | Project | License |
|---|---|---|
| `backend/assets/face_detection_yunet_2023mar.onnx` | YuNet face detector, [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) (Shiqi Yu et al.) | MIT ([license file](https://github.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/LICENSE)) |

## External programs (not bundled)

| Program | Use | License |
|---|---|---|
| [FFmpeg / FFprobe](https://ffmpeg.org/) | Decoding, filtering, encoding (run as a separate process, never linked) | LGPL-2.1+ / GPL depending on the build you install |
| libass (inside FFmpeg) | Burned-in subtitles | ISC |

## Runtime dependencies

| Package | License |
|---|---|
| faster-whisper, CTranslate2 | MIT |
| Whisper model weights (OpenAI, converted by Systran / Mobius Labs), downloaded on first use | MIT |
| OpenCV (`opencv-python-headless`) | Apache-2.0 (the wheels bundle FFmpeg under LGPL) |
| yt-dlp | Unlicense |
| FastAPI, Pydantic | MIT |
| Uvicorn, Starlette, httpx, NumPy, psutil | BSD-3-Clause |
| python-multipart | Apache-2.0 |
| Anthropic Python SDK (optional AI review) | MIT |
| onnxruntime, PyAV (pulled in by faster-whisper) | MIT, BSD-3-Clause |
| nvidia-cublas-cu12 (installed only with an NVIDIA GPU) | NVIDIA Software License (runtime redistribution permitted) |
| Next.js, React, Tailwind CSS | MIT |
| lucide-react | ISC |
| Geist font (`geist` npm package) | SIL Open Font License 1.1 |
| clsx | MIT |

Caption fonts are referenced by name (fonts that ship with Windows) and aren't included.

Product names mentioned in documentation (YouTube, Instagram, TikTok, Opus Clip, …) are trademarks
of their owners. ClipForge Studio isn't affiliated with any of them.
