from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

WIN_FORBIDDEN_RE = re.compile(r'[<>:"/\\|?*]+')

AUDIO_EXTS: set[str] = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac"}
VIDEO_EXTS: set[str] = {".mp4", ".mkv", ".avi", ".mov", ".webm"}
SUPPORTED_EXTS: set[str] = AUDIO_EXTS | VIDEO_EXTS
NAME_FILTERS: list[str] = [f"*{ext}" for ext in sorted(SUPPORTED_EXTS)]


def normalize_path(path: str | Path) -> str:
    return Path(path).as_posix()


def sanitize_filename(name: str) -> str:
    cleaned = WIN_FORBIDDEN_RE.sub("_", name.strip()).strip(" .")
    return cleaned or "Playlist"


def is_video_path(path: str | Path) -> bool:
    return Path(path).suffix.lower() in VIDEO_EXTS


def is_supported_media(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTS


def fmt_time(seconds: float | None, show_tenths: bool = False) -> str:
    if seconds is None or seconds < 0:
        return "--:--"
    if show_tenths:
        total_tenths = int(round(seconds * 10))
        tenths = total_tenths % 10
        total_secs = total_tenths // 10
        hours, rem = divmod(total_secs, 3600)
        mins, secs = divmod(rem, 60)
        if hours > 0:
            return f"{hours}:{mins:02d}:{secs:02d}.{tenths}"
        return f"{mins:02d}:{secs:02d}.{tenths}"
    total_secs = int(round(seconds))
    hours, rem = divmod(total_secs, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _opt_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@dataclass
class CueTrack:
    file_path: str
    title: str
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    is_video: bool = False
    duration: float | None = None
    cue_in: float | None = None
    cue_out: float | None = None
    fade_out_ms: int = 1500
    fade_in_ms: int = 0
    volume: int = 100
    note: str = ""

    @classmethod
    def from_path(cls, path: str | Path) -> CueTrack:
        p = Path(path)
        return cls(
            file_path=normalize_path(p),
            title=p.stem,
            is_video=is_video_path(p),
        )

    def duplicate(self) -> CueTrack:
        return CueTrack(
            file_path=self.file_path,
            title=f"{self.title} (copy)",
            id=str(uuid.uuid4()),
            is_video=self.is_video,
            duration=self.duration,
            cue_in=self.cue_in,
            cue_out=self.cue_out,
            fade_out_ms=self.fade_out_ms,
            fade_in_ms=self.fade_in_ms,
            volume=self.volume,
            note=self.note,
        )

    def clear_cue(self) -> None:
        self.cue_in = None
        self.cue_out = None

    def set_cue(self, cue_in: float | None, cue_out: float | None) -> bool:
        if cue_in is not None and cue_in < 0:
            return False
        if cue_out is not None and cue_out < 0:
            return False
        if cue_in is not None and cue_out is not None and cue_in >= cue_out:
            return False
        if self.duration is not None:
            if cue_in is not None and cue_in >= self.duration:
                return False
            if cue_out is not None and cue_out > self.duration:
                return False
            if cue_out is not None and cue_out <= 0:
                return False
        self.cue_in = cue_in
        self.cue_out = cue_out
        return True

    def effective_duration(self) -> float | None:
        if self.cue_in is not None and self.cue_out is not None:
            return max(0.0, self.cue_out - self.cue_in)
        if self.duration is None:
            return None
        start = self.cue_in if self.cue_in is not None else 0.0
        end = self.cue_out if self.cue_out is not None else self.duration
        return max(0.0, end - start)

    def cue_range_text(self) -> str:
        if self.cue_in is None and self.cue_out is None:
            return "Full"
        start = fmt_time(self.cue_in) if self.cue_in is not None else "Start"
        end = fmt_time(self.cue_out) if self.cue_out is not None else "End"
        return f"{start}-{end}"

    def file_exists(self) -> bool:
        return Path(self.file_path).is_file()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file_path": normalize_path(self.file_path),
            "title": self.title,
            "is_video": self.is_video,
            "duration": self.duration,
            "cue_in": self.cue_in,
            "cue_out": self.cue_out,
            "fade_out_ms": self.fade_out_ms,
            "fade_in_ms": self.fade_in_ms,
            "volume": self.volume,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CueTrack:
        raw_path = str(data.get("file_path", ""))
        norm_path = normalize_path(raw_path) if raw_path else ""
        default_title = Path(norm_path).stem if norm_path else "Untitled"
        fade_raw = data.get("fade_out_ms", 1500)
        fade_in_raw = data.get("fade_in_ms", 0)
        vol_raw = data.get("volume", 100)
        try:
            fade_out_ms = max(0, int(fade_raw))
        except (TypeError, ValueError):
            fade_out_ms = 1500
        try:
            fade_in_ms = max(0, int(fade_in_raw))
        except (TypeError, ValueError):
            fade_in_ms = 0
        try:
            volume = max(0, min(100, int(vol_raw)))
        except (TypeError, ValueError):
            volume = 100

        is_vid = data.get("is_video")
        if is_vid is None:
            is_vid = is_video_path(norm_path) if norm_path else False

        return cls(
            id=str(data.get("id") or uuid.uuid4()),
            file_path=norm_path,
            title=str(data.get("title") or default_title),
            is_video=bool(is_vid),
            duration=_opt_float(data.get("duration")),
            cue_in=_opt_float(data.get("cue_in")),
            cue_out=_opt_float(data.get("cue_out")),
            fade_out_ms=fade_out_ms,
            fade_in_ms=fade_in_ms,
            volume=volume,
            note=str(data.get("note") or "").strip(),
        )


@dataclass
class Playlist:
    name: str = "Default Playlist"
    tracks: list[CueTrack] = field(default_factory=list)
    version: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "name": self.name,
            "tracks": [t.to_dict() for t in self.tracks],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Playlist:
        if not isinstance(data, dict):
            raise ValueError("Playlist JSON root must be an object.")
        raw_tracks = data.get("tracks", [])
        if not isinstance(raw_tracks, list):
            raise ValueError("Playlist 'tracks' must be a list.")
        tracks = [CueTrack.from_dict(item) for item in raw_tracks if isinstance(item, dict)]
        version_raw = data.get("version", 1)
        try:
            version = int(version_raw)
        except (TypeError, ValueError):
            version = 1
        return cls(
            version=version,
            name=str(data.get("name") or "Default Playlist"),
            tracks=tracks,
        )

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: str | Path) -> Playlist:
        p = Path(path)
        raw = json.loads(p.read_text(encoding="utf-8"))
        return cls.from_dict(raw)


@dataclass
class WorkspaceTab:
    playlist: Playlist
    file_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "file_path": normalize_path(self.file_path) if self.file_path else None,
            "playlist": self.playlist.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkspaceTab:
        raw_fp = data.get("file_path")
        file_path = normalize_path(str(raw_fp)) if raw_fp else None
        raw_pl = data.get("playlist")
        playlist = Playlist.from_dict(raw_pl) if isinstance(raw_pl, dict) else Playlist()
        return cls(playlist=playlist, file_path=file_path)


@dataclass
class Workspace:
    name: str = "Default Workspace"
    tabs: list[WorkspaceTab] = field(default_factory=list)
    active_tab: int = 0
    version: int = 1

    def to_dict(self) -> dict[str, Any]:
        active = max(0, min(self.active_tab, max(0, len(self.tabs) - 1)))
        return {
            "type": "workspace",
            "version": self.version,
            "name": self.name,
            "active_tab": active,
            "playlists": [t.to_dict() for t in self.tabs],
        }

    @classmethod
    def from_dict(cls, data: Any) -> Workspace:
        if not isinstance(data, dict):
            raise ValueError("Workspace JSON root must be an object.")
        raw_tabs = data.get("playlists", [])
        if not isinstance(raw_tabs, list):
            raise ValueError("Workspace 'playlists' must be a list.")
        tabs = [WorkspaceTab.from_dict(item) for item in raw_tabs if isinstance(item, dict)]
        try:
            active_tab = int(data.get("active_tab", 0))
        except (TypeError, ValueError):
            active_tab = 0
        if tabs:
            active_tab = max(0, min(active_tab, len(tabs) - 1))
        else:
            active_tab = 0
        try:
            version = int(data.get("version", 1))
        except (TypeError, ValueError):
            version = 1
        return cls(
            version=version,
            name=str(data.get("name") or "Default Workspace"),
            tabs=tabs,
            active_tab=active_tab,
        )

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: str | Path) -> Workspace:
        p = Path(path)
        raw = json.loads(p.read_text(encoding="utf-8"))
        return cls.from_dict(raw)
