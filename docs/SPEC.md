# LK CueDeck (MVP) — Technical Specification (v1.1)

## 1. Overview
Build a lightweight, responsive Windows desktop audio player (**LK CueDeck**) for live events (weddings, conferences).
Core value: **Built-in File Explorer** + **Playlist with per-track Cue In/Out** + **Waveform for audio** + **Audio-only playback for video files** + **Reliable window-level hotkeys**.

Non-goals (MVP): video output, crossfade/auto-advance, multiple decks, cloud sync, installer, unit test suite.

## 2. Tech Stack & Dependencies
- **Language & UI:** Python 3.11+ (tested on 3.13), **PySide6 ≥ 6.6 (Qt Widgets)**, dark theme via QSS.
- **Playback:** `libmpv` via `python-mpv ≥ 1.0.7`, requires `bin/mpv-2.dll` (user-supplied).
  - Init: `vid="no"`, `keep_open="yes"`, `idle="yes"`, `audio_display="no"`.
  - Load DLL with `os.add_dll_directory(bin/)` + prepend `bin/` to `PATH` **before** `import mpv`; wrap import in `try`.
- **Waveform / Probe:** `ffmpeg.exe` (`bin/` first, then system `PATH`), run via `subprocess` inside `QRunnable` with `CREATE_NO_WINDOW`.
- **Persistence:** Local JSON (no database).
- **Environment:** `.venv` at project root; `requirements.txt`:
  ```
  PySide6>=6.6
  python-mpv>=1.0.7
  ```

## 3. Project Structure
```text
LKCueDeck/
├── bin/                    # User-supplied: mpv-2.dll, ffmpeg.exe (git-ignored)
├── data/                   # Runtime, created on startup (git-ignored)
│   ├── playlists/          # <name>.json
│   ├── workspaces/         # <name>.json + _session.json (auto-saved session)
│   ├── cache/              # Waveform peaks <md5>.json
│   └── config.json         # App state
├── docs/
│   ├── SPEC.md             # Source of truth
│   └── GEMINI.md           # Agent rules
├── src/
│   ├── main.py             # Entry, paths (ROOT/BIN_DIR/DATA_DIR), DARK_QSS, --smoke-exit
│   ├── core/
│   │   ├── models.py       # CueTrack, Playlist, format helpers
│   │   ├── config.py       # Load/save config.json (Phase 4)
│   │   ├── audio_engine.py # libmpv wrapper, cue enforcement, fade-out
│   │   └── waveform.py     # Async FFmpeg peaks + duration probe + cache
│   └── ui/
│       ├── main_window.py  # QMainWindow, splitter, deck, shortcuts, controller logic
│       ├── icons.py        # Inline vector SVG icon renderer (PySide6.QtSvg)
│       ├── hotkeys_dialog.py # Custom hotkey manager dialog & live capture
│       ├── explorer.py     # QTreeView + QFileSystemModel + filter + drag source
│       ├── playlist.py     # PlaylistModel (QAbstractTableModel) + PlaylistPanel
│       └── waveform_bar.py # QPainter waveform / flat seekbar + markers
├── requirements.txt
└── .gitignore
```

## 4. Data Schemas

### 4.1 Playlist JSON (`data/playlists/<name>.json`)
The same file may appear multiple times with different `id`, `title`, `cue_in`, `cue_out`.
```json
{
  "version": 1,
  "name": "Default Playlist",
  "tracks": [
    {
      "id": "uuid-string",
      "file_path": "D:/Music/Track01.mp3",
      "title": "Opening - Chorus Only",
      "is_video": false,
      "duration": 245.5,
      "cue_in": 48.2,
      "cue_out": 115.0,
      "fade_out_ms": 1500,
      "volume": 100
    }
  ]
}
```
- Paths stored with forward slashes. `duration: null` = unknown yet.
- `cue_in`/`cue_out` `null` = start / end of file. Invariant: `0 ≤ cue_in < cue_out ≤ duration` (reject invalid sets).
- `is_video` by extension: `.mp4 .mkv .avi .mov .webm`.
- Loading ignores unknown keys and fills missing keys with defaults.

### 4.2 Waveform Cache (`data/cache/<md5(path|mtime)>.json`)
```json
{ "peaks": [0.12, 0.45, 0.89], "duration": 245.5 }
```
- ~1200 floats normalized `0.0–1.0` (divide by max peak; all-zero stays zero).

### 4.3 Workspace JSON (`data/workspaces/<name>.json`)
Self-contained multi-tab snapshot (also auto-saved on exit to `data/workspaces/_session.json`).
```json
{
  "type": "workspace",
  "version": 1,
  "name": "Wedding Show",
  "active_tab": 0,
  "playlists": [
    { "file_path": "data/playlists/Opening.json", "playlist": { "version": 1, "name": "Opening", "tracks": [] } }
  ]
}
```

### 4.4 Config (`data/config.json`)
```json
{ "last_explorer_path": "D:/Music", "volume": 80, "geometry": "<base64>", "splitter_state": "<base64>", "last_playlist": "data/playlists/Default Playlist.json", "last_workspace": "", "active_tab_index": 0, "always_on_top": false, "play_mode": "stop", "duck_level": 25, "duck_fade_ms": 400, "audio_device": "auto", "hotkeys": {} }
```

## 5. UI & Functional Requirements

### 5.1 Explorer (`explorer.py`)
- `QTreeView` + `QFileSystemModel`, show Name column only.
- Name filters: `*.mp3 *.wav *.flac *.m4a *.ogg *.aac *.mp4 *.mkv *.avi *.mov *.webm`; `setNameFilterDisables(False)`.
- Toolbar: Root folder button (`QFileDialog.getExistingDirectory`) + quick filter `QLineEdit` (200 ms debounce via `QTimer`, matches `*text*` combined with extensions).
- Drag source (file URLs) and double-click file → append to Playlist (folders ignored).

### 5.2 Playlist Tabs & Table (`playlist.py`)
- Multi-playlist `QTabWidget` (Foobar2000-style): `+` button / `Ctrl+T` new tab, `×` / `Ctrl+W` close tab (always keeps ≥1 tab), drag tabs to reorder, double-click or right-click tab to Rename / Duplicate / Save / Close.
- Playback persists across tab switches; `▶`/`⏸` marker and `I`/`O` hotkeys always track the playing tab.
- Model/View: `PlaylistModel(QAbstractTableModel)` owning `Playlist`.
- Columns: `#` (index, `▶` when playing, `⏸` when paused; active row highlighted green/amber + bold) | `Title` | `Cue Range` | `Duration`.
  - `Cue Range`: `Full`, or `MM:SS - MM:SS` (missing side shown as `Start` / `End`).
  - `Duration`: effective cue duration if cue set; `--:--` if unknown.
- Drop from Explorer (`text/uri-list`, filtered by supported extensions) at drop row; internal reorder via custom MIME `application/x-cuedeck-rows`.
- **Cross-tab drag & drop:** dragging tracks to another tab defaults to **Copy** (fresh UUID, preserves title & cue; hold `Shift` to **Move**). Drop directly onto a tab header to append, or hover ~350 ms over a tab header to switch and drop at an exact row.
- `F2` edits Title only (never renames disk file).
- Context menu: *Duplicate Track*, *Clear Cue*, *Remove from Playlist*.
- Missing file on disk → row text red, cannot play.
- After adding a track with unknown duration, request async duration probe (§7.4).

### 5.3 Deck (`waveform_bar.py` + controls in `main_window.py`)
- **Audio:** QPainter waveform from peaks (placeholder flat bar while loading).
- **Video, or ffmpeg missing:** flat seekbar. Never run waveform extraction on video.
- Both: cue region highlighted, outside dimmed; **Cue In marker green**, **Cue Out red**, white playhead.
- **Playlist search (`Ctrl+F`):** inline bar jumping through matches by title or filename without filtering/mutating rows.
- **Countdown & warnings:** remaining time (`-MM:SS.s`, relative to `cue_out` when set) turns amber (`≤15 s`) and red (`≤10 s`) while playing.
- **Audio output device:** `Audio` menu (and right-click on speaker icon) lists live `libmpv` `audio-device-list`, saved to `config.json`.
- **Portable build:** `build_portable.ps1` packages `dist/LKCueDeck/LKCueDeck.exe` via PyInstaller `--onedir` with `bin/`, `assets/about.json`, `assets/lk_cuedeck.ico`, `data/`, and `portable.flag`.
- **Windows Setup installer:** `build_setup.ps1` + `installer.iss` (Inno Setup 6) packages `dist/installer/LKCueDeck_Setup_<version>.exe` (installed mode stores writable user data in `%LOCALAPPDATA%\LKCueDeck`).
- **About / Copyright:** loaded from `assets/about.json` (`Help → Giới thiệu... (About)`), embedded into EXE version info and installer metadata.
- **Phase 7 (Pro Stage Features):** per-track `fade_in_ms` & script `note`, per-tab Undo/Redo (`Ctrl+Z`/`Ctrl+Y`), toggleable 8-pad SFX overlay soundboard (`Ctrl+P`, `Alt+1..8`, separate `libmpv` instance), and multi-size `.ico` branding.
- Mouse: press within ±6 px of a marker → drag marker (emit `cue_changed` on release); otherwise → `seek_requested(sec)`.
- Waveform shows the **loaded/playing** track; when stopped, shows the **selected** track.
- Controls: Play/Pause, Stop, Fade & Stop, Set In, Set Out, Clear Cue, Track Settings (per-track `volume` & `fade_out_ms`), Play Mode dropdown (`Stop after track` / `Default` / `Repeat (playlist)` / `Repeat (track)` incl. Cue In–Out loop / `Random`), Volume slider (master 0–100), Talkover `Duck` toggle (right-click for duck level 15/25/35/50%), Always-on-Top toggle, time label `MM:SS.s / MM:SS`.

### 5.4 Compact Mode
- `Ctrl+E` toggles Explorer via `QSplitter`.
- Minimum window size `420 × 500`. When playlist width < 520 px, hide `Duration` column only (keep `#`, `Title`, and `Cue Range` visible so the playing indicator remains clear).

## 6. Window-Level Hotkeys
All via `QShortcut` with `Qt.ShortcutContext.ApplicationShortcut`.
**Suspension:** Qt does NOT do this automatically. Connect `QApplication.focusChanged`: when focus is a `QLineEdit` (explorer filter, F2 editor), disable all shortcuts except `Esc`/`Shift+Esc` handled by the editor itself; re-enable on focus leave.

| Shortcut | Action |
|---|---|
| `Space` | Play/Pause; if stopped → play selected track from `cue_in` |
| `Return` / `Enter` | Play selected row immediately from `cue_in` (or `0.0`) |
| `Esc` | Smooth Fade-Out & Stop |
| `Shift+Esc` | Immediate Hard Stop |
| `I` / `O` | Set Cue In / Out at current position of the **playing** track |
| `Ctrl+Backspace` | Clear cue of selected track |
| `Left` / `Right` | Seek −5 s / +5 s (`Shift`: −0.5 s / +0.5 s) |
| `Up` / `Down` | Select previous / next playlist row |
| `Ctrl+D` | Duplicate selected track |
| `Ctrl+E` | Toggle Explorer |
| `D` | Toggle Talkover / Ducking |
| `M` | Cycle Play Mode (`Stop` / `Default` / `Repeat (playlist)` / `Repeat (track)` / `Random`) |
| `Ctrl+F` | Find track in active playlist tab |
| `Ctrl+1..9` | Switch to playlist tab 1–9 |
| `Ctrl+Tab` / `Ctrl+Shift+Tab` | Next / previous playlist tab |
| `Ctrl+T` | New playlist tab |
| `Ctrl+W` | Close current playlist tab |
| `Ctrl+S` | Save current playlist tab |
| `Ctrl+O` | Open playlist JSON into a tab |
| `Ctrl+Shift+S` | Save workspace |
| `Ctrl+Shift+O` | Open workspace JSON |

## 7. Core Engine Details

### 7.1 Threading Rules
- mpv property observers and `QRunnable` jobs run off the UI thread: they may only **emit Qt signals** (queued to UI). All `mpv.*` commands and widget updates happen on the UI thread.
- No `time.sleep()` anywhere on the UI thread; use `QTimer` / `QThreadPool`.

### 7.2 Playback & Cue Enforcement (`audio_engine.py`)
- `AudioEngine(QObject)` signals: `position_changed(float)`, `duration_changed(float)`, `state_changed(str)` (`playing|paused|stopped`), `error(str)`.
- `play_track(track)`: set `mpv["start"] = str(cue_in or 0)` before `loadfile` (zero bleed from 0:00), `pause=False`, `volume = track.volume * master / 100`.
- Observe `time-pos`, `duration`, `eof-reached`. On first `duration` for a track with unknown duration → update model.
- In UI-thread slot: if `cue_out` set and `pos >= cue_out` and not fading → `fade_out_and_stop()`.
- `seek_relative`, `seek_absolute` clamp to `[0, duration]`.

### 7.3 Non-Blocking Fade-Out
- `QTimer` 30 ms, linear decrement over `fade_out_ms`; at 0 → `stop()`, timer stop, restore target volume. Re-trigger during fade is ignored; `Shift+Esc` cancels fade and hard-stops.

### 7.4 FFmpeg Jobs (`waveform.py`)
- `WaveformService(QObject)` signals: `peaks_ready(str path, list peaks)`, `duration_ready(str path, float)`.
- **Peaks (audio only):** cache hit → emit immediately; else `QRunnable`:
  `ffmpeg -v error -i "<file>" -vn -ac 1 -ar 4000 -f s16le pipe:1` → `array('h')` → ~1200 chunks → `max(abs)` → normalize → write cache → emit.
- **Duration probe (audio & video, no decoding):** `ffmpeg -hide_banner -i "<file>"`, parse `Duration: HH:MM:SS.xx` from stderr.
- Limit concurrent jobs: `QThreadPool` max 2 threads.

## 8. Error Handling
- Missing `mpv-2.dll`: `QMessageBox.critical` with instructions; app still opens for playlist editing; playback controls disabled.
- Missing `ffmpeg`: one-time warning; flat seekbar, duration filled by mpv when played.
- Corrupt playlist/config JSON: warn and fall back to defaults (never crash).

## 9. Build Phases (Execute Sequentially, one per request)
Each phase ends with: `python -m compileall src` + offscreen smoke run passing + manual checklist below.

- **Phase 1 — UI Shell & Data:** `requirements.txt`, `.gitignore`, `main.py` (paths, QSS, `--smoke-exit`), `models.py`, `explorer.py`, `playlist.py`, `main_window.py` (splitter, compact mode, `Ctrl+E/S/O/D`, Up/Down, `Ctrl+Backspace`).
  *Check:* drag/double-click add, reorder, F2, duplicate/remove, save & reload, compact mode.
- **Phase 2 — Audio Engine & Hotkeys:** `audio_engine.py`, basic deck (buttons, volume, time label, always-on-top), all hotkeys + focus suspension, cue_out auto fade.
  *Check:* mp3 + mp4 audio-only, Space/Enter/Esc/Shift+Esc, I/O, seeks, typing in filter doesn't trigger hotkeys.
- **Phase 3 — Waveform & Cue UI:** `waveform.py` (peaks, cache, duration probe), `waveform_bar.py`, wire markers/seek.
  *Check:* waveform appears async, cached on reload, marker drag updates playlist, video shows flat bar.
- **Phase 4 — Polish:** `config.py` persistence, error dialogs (§8), missing-file rows, review for UI blocking.
  *Check:* rename `bin/` → graceful dialogs; restart restores folder/volume/geometry.
