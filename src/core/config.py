from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.models import normalize_path

VALID_PLAY_MODES = ("stop", "default", "repeat_playlist", "repeat_track", "random")
DEFAULT_SFX_COUNT = 8
LEGACY_PLAY_MODE_MAP = {
    "auto_next": "default",
    "loop": "repeat_track",
}


def normalize_sfx_pads(raw: Any) -> list[dict[str, Any]]:
    pads: list[dict[str, Any]] = []
    items = raw if isinstance(raw, list) else []
    for i in range(DEFAULT_SFX_COUNT):
        item = items[i] if i < len(items) and isinstance(items[i], dict) else {}
        fp = str(item.get("file_path") or "").strip()
        label = str(item.get("label") or "").strip()
        try:
            vol = max(0, min(100, int(item.get("volume", 100))))
        except (TypeError, ValueError):
            vol = 100
        pads.append(
            {
                "label": label,
                "file_path": normalize_path(fp) if fp else "",
                "volume": vol,
            }
        )
    return pads

DEFAULT_HOTKEYS: tuple[tuple[str, str, str], ...] = (
    # Playback & Modes
    ("play_pause", "Phát / Tạm dừng", "Space"),
    ("play_selected", "Phát ngay bài đang chọn", "Enter"),
    ("fade_stop", "Fade-Out & Dừng", "Esc"),
    ("hard_stop", "Dừng ngay lập tức", "Shift+Esc"),
    ("play_prev", "Phát bài trước (Previous)", "Ctrl+Left"),
    ("play_next", "Phát bài kế tiếp (Next)", "Ctrl+Right"),
    ("seek_back_5", "Tua lùi 5 giây", "Left"),
    ("seek_fwd_5", "Tua tới 5 giây", "Right"),
    ("seek_back_fine", "Tua lùi 0.5 giây", "Shift+Left"),
    ("seek_fwd_fine", "Tua tới 0.5 giây", "Shift+Right"),
    ("toggle_duck", "Bật / Tắt Talkover (Duck)", "D"),
    ("cycle_mode", "Đổi chế độ phát (Mode)", "M"),
    # Cue & Playlist
    ("set_cue_in", "Đặt Cue In tại vị trí hiện tại", "I"),
    ("set_cue_out", "Đặt Cue Out tại vị trí hiện tại", "O"),
    ("clear_cue", "Xóa Cue In/Out bài đang chọn", "Ctrl+Backspace"),
    ("prev_track", "Chọn bài phía trên", "Up"),
    ("next_track", "Chọn bài phía dưới", "Down"),
    ("duplicate_track", "Nhân bản bài trong Playlist", "Ctrl+D"),
    ("find_playlist", "Tìm bài trong Playlist", "Ctrl+F"),
    ("jump_playing", "Nhảy tới bài đang phát", "Ctrl+G"),
    # Tabs, File & View
    ("new_tab", "Thêm tab Playlist mới", "Ctrl+T"),
    ("close_tab", "Đóng tab Playlist hiện tại", "Ctrl+W"),
    ("next_tab", "Chuyển tab kế tiếp", "Ctrl+Tab"),
    ("prev_tab", "Chuyển tab phía trước", "Ctrl+Shift+Tab"),
    ("toggle_explorer", "Ẩn / Hiện Explorer", "Ctrl+E"),
    ("open_playlist", "Mở file Playlist JSON", "Ctrl+O"),
    ("save_playlist", "Lưu Playlist hiện tại", "Ctrl+S"),
    ("open_workspace", "Mở Workspace JSON", "Ctrl+Shift+O"),
    ("save_workspace", "Lưu Workspace", "Ctrl+Shift+S"),
    # Undo/Redo & SFX Pads
    ("undo", "Hoàn tác Playlist (Undo)", "Ctrl+Z"),
    ("redo", "Làm lại Playlist (Redo)", "Ctrl+Y"),
    ("toggle_sfx_bar", "Ẩn / Hiện bảng SFX Pads", "Ctrl+P"),
    ("sfx_1", "Phát SFX Pad 1", "Alt+1"),
    ("sfx_2", "Phát SFX Pad 2", "Alt+2"),
    ("sfx_3", "Phát SFX Pad 3", "Alt+3"),
    ("sfx_4", "Phát SFX Pad 4", "Alt+4"),
    ("sfx_5", "Phát SFX Pad 5", "Alt+5"),
    ("sfx_6", "Phát SFX Pad 6", "Alt+6"),
    ("sfx_7", "Phát SFX Pad 7", "Alt+7"),
    ("sfx_8", "Phát SFX Pad 8", "Alt+8"),
)
DEFAULT_HOTKEY_MAP: dict[str, str] = {aid: key for aid, _lbl, key in DEFAULT_HOTKEYS}


def normalize_hotkey_str(seq: str) -> str:
    raw = str(seq or "").strip()
    if not raw:
        return ""
    parts = [p.strip() for p in raw.split("+") if p.strip()]
    normalized = ["Enter" if p.lower() == "return" else p for p in parts]
    return "+".join(normalized)


def hotkey_to_qt_sequences(seq: str) -> tuple[str, str]:
    norm = normalize_hotkey_str(seq)
    if not norm:
        return "", ""
    parts = norm.split("+")
    has_enter = any(p.lower() == "enter" for p in parts)
    if not has_enter:
        return norm, ""
    primary = "+".join("Return" if p.lower() == "enter" else p for p in parts)
    return primary, norm


def resolve_hotkeys(overrides: dict[str, str] | None = None) -> dict[str, str]:
    resolved = dict(DEFAULT_HOTKEY_MAP)
    if overrides:
        for aid, seq in overrides.items():
            if aid in DEFAULT_HOTKEY_MAP:
                resolved[aid] = normalize_hotkey_str(seq)
    return resolved


def extract_hotkey_overrides(resolved: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for aid, default_seq in DEFAULT_HOTKEY_MAP.items():
        cur = normalize_hotkey_str(resolved.get(aid, default_seq))
        if cur != default_seq:
            out[aid] = cur
    return out


def normalize_play_mode(raw: str | None) -> str:
    mode = str(raw or "stop")
    mode = LEGACY_PLAY_MODE_MAP.get(mode, mode)
    return mode if mode in VALID_PLAY_MODES else "stop"


@dataclass
class AppConfig:
    last_explorer_path: str = ""
    volume: int = 100
    geometry: str = ""
    splitter_state: str = ""
    last_playlist: str = ""
    last_workspace: str = ""
    active_tab_index: int = 0
    always_on_top: bool = False
    play_mode: str = "stop"
    duck_level: int = 25
    duck_fade_ms: int = 400
    audio_device: str = "auto"
    hotkeys: dict[str, str] = field(default_factory=dict)
    sfx_pads: list[dict[str, Any]] = field(default_factory=lambda: normalize_sfx_pads(None))
    show_sfx_bar: bool = False

    def to_dict(self) -> dict[str, Any]:
        mode = normalize_play_mode(self.play_mode)
        clean_hotkeys = {
            k: normalize_hotkey_str(v)
            for k, v in (self.hotkeys or {}).items()
            if k in DEFAULT_HOTKEY_MAP
        }
        return {
            "last_explorer_path": normalize_path(self.last_explorer_path)
            if self.last_explorer_path
            else "",
            "volume": max(0, min(100, int(self.volume))),
            "geometry": self.geometry,
            "splitter_state": self.splitter_state,
            "last_playlist": normalize_path(self.last_playlist)
            if self.last_playlist
            else "",
            "last_workspace": normalize_path(self.last_workspace)
            if self.last_workspace
            else "",
            "active_tab_index": max(0, int(self.active_tab_index)),
            "always_on_top": bool(self.always_on_top),
            "play_mode": mode,
            "duck_level": max(5, min(80, int(self.duck_level))),
            "duck_fade_ms": max(0, min(3000, int(self.duck_fade_ms))),
            "audio_device": str(self.audio_device or "auto"),
            "hotkeys": clean_hotkeys,
            "sfx_pads": normalize_sfx_pads(self.sfx_pads),
            "show_sfx_bar": bool(self.show_sfx_bar),
        }

    @classmethod
    def from_dict(cls, data: Any) -> AppConfig:
        if not isinstance(data, dict):
            raise ValueError("Config JSON root must be an object.")

        raw_vol = data.get("volume", 100)
        try:
            volume = max(0, min(100, int(raw_vol)))
        except (TypeError, ValueError):
            volume = 100

        raw_explorer = str(data.get("last_explorer_path") or "")
        raw_playlist = str(data.get("last_playlist") or "")
        raw_workspace = str(data.get("last_workspace") or "")
        try:
            active_tab_index = max(0, int(data.get("active_tab_index", 0)))
        except (TypeError, ValueError):
            active_tab_index = 0
        play_mode = normalize_play_mode(data.get("play_mode"))
        try:
            duck_level = max(5, min(80, int(data.get("duck_level", 25))))
        except (TypeError, ValueError):
            duck_level = 25
        try:
            duck_fade_ms = max(0, min(3000, int(data.get("duck_fade_ms", 400))))
        except (TypeError, ValueError):
            duck_fade_ms = 400
        geometry = data.get("geometry", "")
        splitter_state = data.get("splitter_state", "")

        raw_hotkeys = data.get("hotkeys", {})
        hotkeys: dict[str, str] = {}
        if isinstance(raw_hotkeys, dict):
            for k, v in raw_hotkeys.items():
                if k in DEFAULT_HOTKEY_MAP and isinstance(v, str):
                    hotkeys[k] = normalize_hotkey_str(v)

        return cls(
            last_explorer_path=normalize_path(raw_explorer) if raw_explorer else "",
            volume=volume,
            geometry=str(geometry) if geometry is not None else "",
            splitter_state=str(splitter_state) if splitter_state is not None else "",
            last_playlist=normalize_path(raw_playlist) if raw_playlist else "",
            last_workspace=normalize_path(raw_workspace) if raw_workspace else "",
            active_tab_index=active_tab_index,
            always_on_top=bool(data.get("always_on_top", False)),
            play_mode=play_mode,
            duck_level=duck_level,
            duck_fade_ms=duck_fade_ms,
            audio_device=str(data.get("audio_device") or "auto"),
            hotkeys=hotkeys,
            sfx_pads=normalize_sfx_pads(data.get("sfx_pads")),
            show_sfx_bar=bool(data.get("show_sfx_bar", False)),
        )

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: str | Path) -> tuple[AppConfig, str | None]:
        p = Path(path)
        if not p.is_file():
            return cls(), None
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            return cls.from_dict(raw), None
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            return cls(), str(exc)


@dataclass
class AppInfo:
    app_name: str = "LK CueDeck"
    version: str = "1.0.0"
    author: str = "LK Studio"
    copyright: str = "© 2026 LK Studio. All rights reserved."
    description: str = "Phần mềm phát âm thanh & Cue chuyên dụng cho sự kiện trực tiếp."
    license: str = "Commercial / Event Use"
    website: str = ""
    contact: str = ""
    phone: str = ""
    extra_fields: list[tuple[str, str]] = field(default_factory=list)


_ABOUT_KEYS = {
    "app_name", "version", "author", "copyright", "description",
    "license", "website", "contact", "phone",
}
_EMBED_KEY = b"LKCueDeck#2026"


def _load_embedded_about() -> Any:
    try:
        import base64
        import zlib

        from core._about_embed import BLOB  # type: ignore[import-not-found]
    except ImportError:
        return None
    try:
        mixed = base64.b85decode(BLOB)
        raw = bytes(b ^ _EMBED_KEY[i % len(_EMBED_KEY)] for i, b in enumerate(mixed))
        return json.loads(zlib.decompress(raw).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def load_app_info(assets_dir: Path) -> AppInfo:
    if getattr(sys, "frozen", False):
        raw = _load_embedded_about()
        if raw is None:
            return AppInfo()
    else:
        path = assets_dir / "about.json"
        if not path.is_file():
            return AppInfo()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return AppInfo()
    if not isinstance(raw, dict):
        return AppInfo()
    defaults = AppInfo()
    return AppInfo(
        app_name=str(raw.get("app_name") or defaults.app_name).strip(),
        version=str(raw.get("version") or defaults.version).strip(),
        author=str(raw.get("author") or defaults.author).strip(),
        copyright=str(raw.get("copyright") or defaults.copyright).strip(),
        description=str(raw.get("description") or defaults.description).strip(),
        license=str(raw.get("license") or defaults.license).strip(),
        website=str(raw.get("website") or "").strip(),
        contact=str(raw.get("contact") or "").strip(),
        phone=str(raw.get("phone") or "").strip(),
        extra_fields=[
            (str(k).strip(), str(v).strip())
            for k, v in raw.items()
            if k not in _ABOUT_KEYS and isinstance(v, (str, int, float)) and str(v).strip()
        ],
    )
