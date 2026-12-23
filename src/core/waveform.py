from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from array import array
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from core.models import CueTrack, is_video_path, normalize_path

TARGET_PEAKS = 1200
SAMPLE_RATE = 4000
DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def _creationflags() -> int:
    if sys.platform == "win32":
        return subprocess.CREATE_NO_WINDOW
    return 0


def find_ffmpeg(bin_dir: Path) -> str | None:
    candidate = bin_dir / "ffmpeg.exe"
    if candidate.is_file():
        return str(candidate.resolve())
    return shutil.which("ffmpeg")


def cache_path_for(cache_dir: Path, file_path: str) -> Path | None:
    norm = normalize_path(file_path)
    try:
        st = Path(norm).stat()
    except OSError:
        return None
    digest = hashlib.md5(f"{norm}|{st.st_mtime_ns}".encode("utf-8")).hexdigest()
    return cache_dir / f"{digest}.json"


def _read_cache(cache_path: Path | None) -> tuple[list[float] | None, float | None]:
    if cache_path is None or not cache_path.is_file():
        return None, None
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return None, None
        raw_peaks = raw.get("peaks")
        peaks: list[float] | None = None
        if isinstance(raw_peaks, list) and raw_peaks:
            peaks = [max(0.0, min(1.0, float(v))) for v in raw_peaks]
        raw_dur = raw.get("duration")
        duration: float | None = None
        if raw_dur is not None:
            d = float(raw_dur)
            if d > 0:
                duration = d
        return peaks, duration
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None, None


class _PeakJob(QRunnable):
    def __init__(
        self,
        ffmpeg: str,
        file_path: str,
        cache_path: Path | None,
        on_done: Callable[[str, list[float] | None, float | None], None],
    ) -> None:
        super().__init__()
        self._ffmpeg = ffmpeg
        self._file_path = file_path
        self._cache_path = cache_path
        self._on_done = on_done

    def run(self) -> None:
        peaks: list[float] | None = None
        duration: float | None = None
        try:
            proc = subprocess.run(
                [
                    self._ffmpeg,
                    "-v",
                    "error",
                    "-i",
                    self._file_path,
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    str(SAMPLE_RATE),
                    "-f",
                    "s16le",
                    "pipe:1",
                ],
                capture_output=True,
                creationflags=_creationflags(),
                timeout=60,
            )
            pcm = proc.stdout
            if proc.returncode == 0 and pcm:
                usable = len(pcm) - (len(pcm) % 2)
                if usable > 0:
                    samples = array("h")
                    samples.frombytes(pcm[:usable])
                    total = len(samples)
                    duration = round(total / SAMPLE_RATE, 2)
                    buckets = min(TARGET_PEAKS, total)
                    raw_amps: list[int] = []
                    for i in range(buckets):
                        start = (i * total) // buckets
                        end = ((i + 1) * total) // buckets
                        if end <= start:
                            end = start + 1
                        chunk = samples[start:end]
                        lo = min(chunk)
                        hi = max(chunk)
                        raw_amps.append(max(-lo, hi))
                    max_amp = max(raw_amps) if raw_amps else 0
                    if max_amp > 0:
                        peaks = [round(a / max_amp, 4) for a in raw_amps]
                    else:
                        peaks = [0.0] * len(raw_amps)

                    if self._cache_path is not None:
                        try:
                            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
                            self._cache_path.write_text(
                                json.dumps({"peaks": peaks, "duration": duration}),
                                encoding="utf-8",
                            )
                        except OSError:
                            pass
        except (OSError, subprocess.SubprocessError, ValueError):
            peaks = None
            duration = None

        self._on_done(self._file_path, peaks, duration)


class _DurationJob(QRunnable):
    def __init__(
        self,
        ffmpeg: str,
        file_path: str,
        on_done: Callable[[str, float | None], None],
    ) -> None:
        super().__init__()
        self._ffmpeg = ffmpeg
        self._file_path = file_path
        self._on_done = on_done

    def run(self) -> None:
        duration: float | None = None
        try:
            proc = subprocess.run(
                [self._ffmpeg, "-hide_banner", "-i", self._file_path],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=_creationflags(),
                timeout=15,
            )
            match = DURATION_RE.search(proc.stderr or "")
            if match:
                hours = int(match.group(1))
                mins = int(match.group(2))
                secs = float(match.group(3))
                val = round(hours * 3600 + mins * 60 + secs, 2)
                if val > 0:
                    duration = val
        except (OSError, subprocess.SubprocessError, ValueError):
            duration = None

        self._on_done(self._file_path, duration)


class WaveformService(QObject):
    peaks_ready = Signal(str, list)
    duration_ready = Signal(str, float)
    ffmpeg_missing = Signal()

    # Queued bridges from QRunnable worker threads back to the Qt UI thread.
    _job_peaks_done = Signal(str, object, object)
    _job_duration_done = Signal(str, object)

    def __init__(
        self,
        bin_dir: Path,
        cache_dir: Path,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._cache_dir = cache_dir
        self._ffmpeg = find_ffmpeg(bin_dir)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)

        self._peaks_mem: dict[str, list[float]] = {}
        self._duration_mem: dict[str, float] = {}
        self._exact_duration_mem: dict[str, float] = {}
        self._in_flight_peaks: set[str] = set()
        self._in_flight_durations: set[str] = set()
        self._warned_missing = False
        self._shutting_down: bool = False

        self._job_peaks_done.connect(self._on_job_peaks_done)
        self._job_duration_done.connect(self._on_job_duration_done)

    @property
    def is_available(self) -> bool:
        return self._ffmpeg is not None

    def get_cached_peaks(self, file_path: str) -> list[float] | None:
        return self._peaks_mem.get(normalize_path(file_path))

    def get_exact_duration(self, file_path: str) -> float | None:
        norm = normalize_path(file_path)
        if norm in self._exact_duration_mem:
            return self._exact_duration_mem[norm]
        if is_video_path(norm):
            return None
        cpath = cache_path_for(self._cache_dir, norm)
        peaks, cached_dur = _read_cache(cpath)
        if peaks is not None:
            self._peaks_mem[norm] = peaks
        if cached_dur is not None:
            self._duration_mem[norm] = cached_dur
            self._exact_duration_mem[norm] = cached_dur
            return cached_dur
        return None

    def request_peaks(self, track: CueTrack) -> None:
        # Hard constraint: never run FFmpeg waveform extraction on video files.
        if track.is_video or is_video_path(track.file_path):
            return
        if not track.file_exists():
            return

        norm = normalize_path(track.file_path)
        if norm in self._peaks_mem:
            self.peaks_ready.emit(norm, self._peaks_mem[norm])
            exact_dur = self._exact_duration_mem.get(norm)
            if exact_dur is not None and (
                track.duration is None or abs(track.duration - exact_dur) > 0.5
            ):
                self.duration_ready.emit(norm, exact_dur)
            return

        cpath = cache_path_for(self._cache_dir, norm)
        peaks, cached_dur = _read_cache(cpath)
        if peaks is not None:
            self._peaks_mem[norm] = peaks
            self.peaks_ready.emit(norm, peaks)
            if cached_dur is not None:
                self._duration_mem[norm] = cached_dur
                self._exact_duration_mem[norm] = cached_dur
                if track.duration is None or abs(track.duration - cached_dur) > 0.5:
                    self.duration_ready.emit(norm, cached_dur)
            return

        if self._ffmpeg is None:
            if not self._warned_missing:
                self._warned_missing = True
                self.ffmpeg_missing.emit()
            return

        if norm in self._in_flight_peaks:
            return
        self._in_flight_peaks.add(norm)
        job = _PeakJob(
            ffmpeg=self._ffmpeg,
            file_path=norm,
            cache_path=cpath,
            on_done=self._emit_peaks_done,
        )
        self._pool.start(job)

    def request_duration(self, track: CueTrack) -> None:
        if track.duration is not None or not track.file_exists():
            return
        norm = normalize_path(track.file_path)
        if norm in self._duration_mem:
            self.duration_ready.emit(norm, self._duration_mem[norm])
            return

        if not (track.is_video or is_video_path(norm)):
            cpath = cache_path_for(self._cache_dir, norm)
            _peaks, cached_dur = _read_cache(cpath)
            if cached_dur is not None:
                self._duration_mem[norm] = cached_dur
                self._exact_duration_mem[norm] = cached_dur
                self.duration_ready.emit(norm, cached_dur)
                return

        if self._ffmpeg is None or norm in self._in_flight_durations:
            return
        self._in_flight_durations.add(norm)
        job = _DurationJob(
            ffmpeg=self._ffmpeg,
            file_path=norm,
            on_done=self._emit_duration_done,
        )
        self._pool.start(job)

    @Slot(str, object, object)
    def _on_job_peaks_done(
        self,
        file_path: str,
        peaks: list[float] | None,
        duration: float | None,
    ) -> None:
        self._in_flight_peaks.discard(file_path)
        if peaks is not None:
            self._peaks_mem[file_path] = peaks
            self.peaks_ready.emit(file_path, peaks)
        if duration is not None and duration > 0:
            self._duration_mem[file_path] = duration
            self._exact_duration_mem[file_path] = duration
            self.duration_ready.emit(file_path, duration)

    @Slot(str, object)
    def _on_job_duration_done(self, file_path: str, duration: float | None) -> None:
        self._in_flight_durations.discard(file_path)
        if duration is not None and duration > 0:
            self._duration_mem[file_path] = duration
            self._exact_duration_mem[file_path] = duration
            self.duration_ready.emit(file_path, duration)

    def _emit_peaks_done(
        self,
        file_path: str,
        peaks: list[float] | None,
        duration: float | None,
    ) -> None:
        if self._shutting_down:
            return
        try:
            self._job_peaks_done.emit(file_path, peaks, duration)
        except RuntimeError:
            pass

    def _emit_duration_done(self, file_path: str, duration: float | None) -> None:
        if self._shutting_down:
            return
        try:
            self._job_duration_done.emit(file_path, duration)
        except RuntimeError:
            pass

    def shutdown(self) -> None:
        self._shutting_down = True
        self._pool.clear()
        self._pool.waitForDone(500)
