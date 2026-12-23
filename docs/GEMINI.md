# LK CueDeck — Agent Rules (Strict & Token-Lean)

## 1. Tech Stack & Scope
- App: **LK CueDeck** (`LKCueDeck`), Windows desktop.
- Stack: Python 3.11+ (venv uses 3.13) | PySide6 (Qt Widgets) | `python-mpv` (`vid="no"`) | FFmpeg CLI | JSON.
- Source of truth: `docs/SPEC.md`. Implement ONLY the Phase the user requests (SPEC §9). If SPEC is ambiguous, ask — do not guess.

## 2. Project Map
- `src/main.py` — entry, paths, `DARK_QSS`, `--smoke-exit`
- `src/core/` — `models.py`, `config.py`, `audio_engine.py`, `waveform.py`
- `src/ui/` — `main_window.py`, `icons.py`, `hotkeys_dialog.py`, `explorer.py`, `playlist.py`, `waveform_bar.py`
- Setup: `python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt`
- Run: `.\.venv\Scripts\python src/main.py`

## 3. Strict Exclusions (NEVER scan or read)
- `bin/`, `data/`, `.venv/`, `__pycache__/`, `.git/`
- Never download or commit `mpv-2.dll` / `ffmpeg.exe`; the user supplies them in `bin/`.

## 4. Code Conventions
- Imports are relative to `src/` (`from core.models import CueTrack`).
- Type hints + dataclasses; PySide6 `Signal`/`Slot`; no extra frameworks or libraries beyond `requirements.txt`.
- One responsibility per file as in the Project Map; no new modules unless SPEC lists them.
- Time display helper lives in `models.py` (`fmt_time`); reuse it, don't duplicate.

## 5. Hard Constraints
- Never block the Qt UI thread: no `time.sleep`, no synchronous `subprocess` on UI thread → use `QTimer` / `QThreadPool`.
- Callbacks from mpv threads / `QRunnable` only `emit` signals; all `mpv.*` calls and widget updates on UI thread.
- Never run FFmpeg waveform extraction on video files (duration probe is allowed).
- `subprocess` on Windows always uses `creationflags=subprocess.CREATE_NO_WINDOW`.
- Missing `mpv-2.dll` / `ffmpeg` must never crash the app.

## 6. Execution Workflow
- **Plan-First:** for multi-file tasks, output a 5–10 line bulleted plan (exact paths + changes), wait for approval.
- **Targeted reads only:** read only files needed for the current step.
- **Verify before done:**
  1. `.\.venv\Scripts\python -m compileall -q src`
  2. `$env:QT_QPA_PLATFORM='offscreen'; .\.venv\Scripts\python src/main.py --smoke-exit` (must exit 0)
  3. Give the user the Phase manual checklist from SPEC §9.
- **Anti-bloat:** no unrequested features, abstractions, unit test suites, or config layers.
- **Concise output:** apply edits via tools; never paste full files in chat; max 2–3 short bullets of explanation.
