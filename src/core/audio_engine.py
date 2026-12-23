from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from core.models import CueTrack

FADE_INTERVAL_MS = 30
PLAY_MODES = ("stop", "default", "repeat_playlist", "repeat_track", "random")
AUTO_ADVANCE_MODES = ("default", "repeat_playlist", "random")
_LEGACY_MODE_MAP = {
    "auto_next": "default",
    "loop": "repeat_track",
}


class AudioEngine(QObject):
    position_changed = Signal(float)
    duration_changed = Signal(float)
    state_changed = Signal(str)
    track_finished = Signal()
    error = Signal(str)

    # Internal queued bridges emitted from libmpv observer threads.
    _obs_position = Signal(float)
    _obs_duration = Signal(float)
    _obs_eof = Signal(bool)

    def __init__(self, bin_dir: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._mpv: Any = None
        self._sfx_mpv: Any = None
        self._dll_dir_handle: Any = None
        self._available = False
        self._init_error: str | None = None
        self._shutting_down: bool = False

        self._state: str = "stopped"
        self._current_track: CueTrack | None = None
        self._position: float = 0.0
        self._duration: float = 0.0
        self._duration_locked: bool = False
        self._master_volume: int = 100
        self._audio_device: str = "auto"
        self._play_mode: str = "stop"
        self._pending_auto_next: bool = False
        self._loop_seek_guard: bool = False

        self._ducked: bool = False
        self._duck_level: int = 25
        self._duck_fade_ms: int = 400
        self._duck_gain: float = 1.0
        self._duck_start_gain: float = 1.0
        self._duck_target_gain: float = 1.0
        self._duck_elapsed_ms: int = 0
        self._duck_timer = QTimer(self)
        self._duck_timer.setInterval(FADE_INTERVAL_MS)
        self._duck_timer.timeout.connect(self._on_duck_tick)

        self._fading = False
        self._fade_mode = "none"  # "none" | "in" | "out"
        self._fade_start_vol = 0.0
        self._fade_elapsed_ms = 0
        self._fade_duration_ms = 0
        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(FADE_INTERVAL_MS)
        self._fade_timer.timeout.connect(self._on_fade_tick)

        self._obs_position.connect(self._on_obs_position)
        self._obs_duration.connect(self._on_obs_duration)
        self._obs_eof.connect(self._on_obs_eof)

        self._init_mpv(bin_dir)

    def _init_mpv(self, bin_dir: Path) -> None:
        if bin_dir.is_dir():
            bin_str = str(bin_dir.resolve())
            current_path = os.environ.get("PATH", "")
            path_parts = current_path.split(os.pathsep) if current_path else []
            if bin_str not in path_parts:
                os.environ["PATH"] = f"{bin_str}{os.pathsep}{current_path}" if current_path else bin_str
            if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
                try:
                    self._dll_dir_handle = os.add_dll_directory(bin_str)
                except OSError:
                    self._dll_dir_handle = None

        try:
            import mpv  # type: ignore[import-untyped]

            player = mpv.MPV(
                vid="no",
                keep_open="yes",
                idle="yes",
                audio_display="no",
            )
            player.observe_property("time-pos", self._handle_time_pos)
            player.observe_property("duration", self._handle_duration)
            player.observe_property("eof-reached", self._handle_eof)
            self._mpv = player
            self._available = True
            try:
                self._sfx_mpv = mpv.MPV(
                    vid="no",
                    keep_open="no",
                    idle="yes",
                    audio_display="no",
                )
            except Exception:  # noqa: BLE001
                self._sfx_mpv = None
        except Exception as exc:  # noqa: BLE001
            self._mpv = None
            self._sfx_mpv = None
            self._available = False
            self._init_error = str(exc)

    # Observer callbacks execute on libmpv's background thread: emit signals only.
    def _handle_time_pos(self, _name: str, value: Any) -> None:
        if self._shutting_down or value is None:
            return
        try:
            self._obs_position.emit(float(value))
        except RuntimeError:
            pass

    def _handle_duration(self, _name: str, value: Any) -> None:
        if self._shutting_down or value is None:
            return
        try:
            self._obs_duration.emit(float(value))
        except RuntimeError:
            pass

    def _handle_eof(self, _name: str, value: Any) -> None:
        if self._shutting_down or value is None:
            return
        try:
            self._obs_eof.emit(bool(value))
        except RuntimeError:
            pass

    @property
    def is_available(self) -> bool:
        return self._available

    @property
    def init_error(self) -> str | None:
        return self._init_error

    @property
    def state(self) -> str:
        return self._state

    @property
    def current_track(self) -> CueTrack | None:
        return self._current_track

    @property
    def position(self) -> float:
        return self._position

    @property
    def duration(self) -> float:
        return self._duration

    @property
    def master_volume(self) -> int:
        return self._master_volume

    @property
    def audio_device(self) -> str:
        return self._audio_device

    def list_audio_devices(self) -> list[tuple[str, str]]:
        fallback = [("auto", "Autoselect device")]
        if not self._available or self._mpv is None:
            return fallback
        try:
            raw = self._mpv.audio_device_list or []
        except Exception:  # noqa: BLE001
            return fallback
        devices: list[tuple[str, str]] = []
        has_auto = False
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "")
            if not name:
                continue
            desc = str(item.get("description") or name)
            if name == "auto":
                has_auto = True
            devices.append((name, desc))
        if not has_auto:
            devices.insert(0, ("auto", "Autoselect device"))
        return devices

    def set_audio_device(self, device_name: str) -> bool:
        target = str(device_name or "auto").strip() or "auto"
        if self._available and self._mpv is not None:
            available_names = {name for name, _ in self.list_audio_devices()}
            if target != "auto" and target not in available_names:
                target = "auto"
            try:
                self._mpv["audio-device"] = target
            except Exception as exc:  # noqa: BLE001
                self.error.emit(f"Audio device switch failed: {exc}")
                return False
            if self._sfx_mpv is not None:
                try:
                    self._sfx_mpv["audio-device"] = target
                except Exception:  # noqa: BLE001
                    pass
        self._audio_device = target
        return True

    def play_sfx(self, file_path: str, volume: int = 100) -> bool:
        if not self._available or self._sfx_mpv is None:
            self.error.emit("SFX unavailable: mpv-2.dll not loaded.")
            return False
        if not file_path or not Path(file_path).is_file():
            self.error.emit(f"SFX file not found: {file_path}")
            return False
        vol = max(0.0, min(100.0, max(0, min(100, int(volume))) * (self._master_volume / 100.0)))
        try:
            self._sfx_mpv.volume = vol
            self._sfx_mpv.loadfile(file_path, "replace")
            self._sfx_mpv.pause = False
            return True
        except Exception as exc:  # noqa: BLE001
            self.error.emit(f"SFX playback failed: {exc}")
            return False

    def stop_sfx(self) -> None:
        if self._sfx_mpv is not None:
            try:
                self._sfx_mpv.stop()
            except Exception:  # noqa: BLE001
                pass

    @property
    def play_mode(self) -> str:
        return self._play_mode

    def set_play_mode(self, mode: str) -> None:
        normalized = _LEGACY_MODE_MAP.get(mode, mode)
        if normalized in PLAY_MODES:
            self._play_mode = normalized

    @property
    def is_ducked(self) -> bool:
        return self._ducked

    @property
    def duck_level(self) -> int:
        return self._duck_level

    @property
    def duck_fade_ms(self) -> int:
        return self._duck_fade_ms

    def set_duck_level(self, level: int) -> None:
        self._duck_level = max(5, min(80, int(level)))
        if self._ducked:
            if self._duck_timer.isActive():
                self._duck_target_gain = self._duck_level / 100.0
            else:
                self._duck_gain = self._duck_level / 100.0
                self.refresh_volume()

    def rebind_current_track(self, track: CueTrack) -> None:
        if self._current_track is not None and self._current_track.id == track.id:
            self._current_track = track
            self.refresh_volume()

    def set_duck_fade_ms(self, ms: int) -> None:
        self._duck_fade_ms = max(0, min(3000, int(ms)))

    def set_ducked(self, enabled: bool) -> None:
        self._ducked = bool(enabled)
        target = (self._duck_level / 100.0) if self._ducked else 1.0
        if self._duck_fade_ms <= 0:
            if self._duck_timer.isActive():
                self._duck_timer.stop()
            self._duck_gain = target
            self._duck_target_gain = target
            self.refresh_volume()
            return
        self._duck_start_gain = self._duck_gain
        self._duck_target_gain = target
        self._duck_elapsed_ms = 0
        if not self._duck_timer.isActive():
            self._duck_timer.start()

    @Slot()
    def _on_duck_tick(self) -> None:
        self._duck_elapsed_ms += FADE_INTERVAL_MS
        ratio = min(1.0, self._duck_elapsed_ms / max(1, self._duck_fade_ms))
        self._duck_gain = self._duck_start_gain + (self._duck_target_gain - self._duck_start_gain) * ratio
        self.refresh_volume()
        if ratio >= 1.0:
            self._duck_gain = self._duck_target_gain
            self._duck_timer.stop()

    def _target_volume(self) -> float:
        track_vol = self._current_track.volume if self._current_track is not None else 100
        return max(0.0, min(100.0, track_vol * (self._master_volume / 100.0) * self._duck_gain))

    def refresh_volume(self) -> None:
        if self._available and self._mpv is not None and not self._fading:
            try:
                self._mpv.volume = self._target_volume()
            except Exception:  # noqa: BLE001
                pass

    def _cancel_fade(self) -> None:
        if self._fade_timer.isActive():
            self._fade_timer.stop()
        self._fading = False
        self._fade_mode = "none"
        self._fade_elapsed_ms = 0

    def _set_state(self, state: str) -> None:
        if self._state != state:
            self._state = state
            self.state_changed.emit(state)

    def play_track(self, track: CueTrack, exact_duration: float | None = None) -> bool:
        if not self._available or self._mpv is None:
            self.error.emit("Playback unavailable: mpv-2.dll not loaded.")
            return False
        if not track.file_exists():
            self.error.emit(f"File not found: {track.file_path}")
            return False

        self._cancel_fade()
        self._pending_auto_next = False
        self._loop_seek_guard = False
        self._current_track = track
        start_pos = track.cue_in if track.cue_in is not None else 0.0
        self._position = start_pos
        if exact_duration is not None and exact_duration > 0:
            self._duration = exact_duration
            self._duration_locked = True
        else:
            self._duration = track.duration if track.duration is not None else 0.0
            self._duration_locked = False

        target_vol = self._target_volume()
        fade_in_ms = max(0, int(getattr(track, "fade_in_ms", 0)))
        start_vol = 0.0 if (fade_in_ms > 0 and target_vol > 0.0) else target_vol

        try:
            self._mpv["start"] = f"{start_pos:.3f}" if start_pos > 0 else "none"
            self._mpv.volume = start_vol
            self._mpv.loadfile(track.file_path, "replace")
            self._mpv.pause = False
        except Exception as exc:  # noqa: BLE001
            self.error.emit(f"Playback failed: {exc}")
            return False

        self._state = "playing"
        if fade_in_ms > 0 and target_vol > 0.0:
            self._fading = True
            self._fade_mode = "in"
            self._fade_start_vol = 0.0
            self._fade_elapsed_ms = 0
            self._fade_duration_ms = fade_in_ms
            self._fade_timer.start()
        self.state_changed.emit("playing")
        self.position_changed.emit(start_pos)
        if self._duration > 0:
            self.duration_changed.emit(self._duration)
        return True

    def toggle_pause(self) -> None:
        if not self._available or self._mpv is None:
            return
        if self._state == "stopped" or self._fade_mode == "out":
            return
        try:
            if self._state == "playing":
                if self._fade_mode == "in":
                    self._cancel_fade()
                    self.refresh_volume()
                self._mpv.pause = True
                self._set_state("paused")
            else:
                self._mpv.pause = False
                self._set_state("playing")
        except Exception as exc:  # noqa: BLE001
            self.error.emit(f"Pause toggle failed: {exc}")

    def set_exact_duration(self, duration: float) -> None:
        if duration <= 0 or self._state == "stopped":
            return
        self._duration_locked = True
        if abs(self._duration - duration) > 0.01:
            self._duration = duration
            self.duration_changed.emit(duration)

    def stop(self) -> None:
        self._cancel_fade()
        self._pending_auto_next = False
        self._loop_seek_guard = False
        self._duration_locked = False
        if self._available and self._mpv is not None:
            try:
                self._mpv.stop()
                self._mpv.volume = self._target_volume()
            except Exception as exc:  # noqa: BLE001
                self.error.emit(f"Stop failed: {exc}")
        self._position = 0.0
        self._set_state("stopped")
        self.position_changed.emit(0.0)

    def fade_out_and_stop(self, auto_next: bool = False) -> None:
        if not self._available or self._mpv is None:
            return
        if self._state == "stopped" or self._fade_mode == "out":
            return
        if self._fade_mode == "in":
            self._cancel_fade()
        self._pending_auto_next = bool(auto_next)
        fade_ms = self._current_track.fade_out_ms if self._current_track is not None else 1500
        try:
            current_vol = float(self._mpv.volume)
        except Exception:  # noqa: BLE001
            current_vol = self._target_volume()

        if self._state == "paused" or fade_ms <= 0 or current_vol <= 0.0:
            should_advance = self._pending_auto_next
            self.stop()
            if should_advance:
                self.track_finished.emit()
            return

        self._fading = True
        self._fade_mode = "out"
        self._fade_start_vol = current_vol
        self._fade_elapsed_ms = 0
        self._fade_duration_ms = fade_ms
        self._fade_timer.start()

    @Slot()
    def _on_fade_tick(self) -> None:
        if not self._fading or self._mpv is None:
            self._cancel_fade()
            return
        self._fade_elapsed_ms += FADE_INTERVAL_MS
        ratio = min(1.0, self._fade_elapsed_ms / max(1, self._fade_duration_ms))
        if self._fade_mode == "in":
            new_vol = self._target_volume() * ratio
            try:
                self._mpv.volume = new_vol
            except Exception:  # noqa: BLE001
                self._cancel_fade()
                return
            if ratio >= 1.0:
                self._cancel_fade()
                self.refresh_volume()
            return

        new_vol = max(0.0, self._fade_start_vol * (1.0 - ratio))
        try:
            self._mpv.volume = new_vol
        except Exception:  # noqa: BLE001
            should_advance = self._pending_auto_next
            self.stop()
            if should_advance:
                self.track_finished.emit()
            return
        if ratio >= 1.0 or new_vol <= 0.0:
            should_advance = self._pending_auto_next
            self.stop()
            if should_advance:
                self.track_finished.emit()

    def seek_absolute(self, seconds: float) -> None:
        if not self._available or self._mpv is None or self._state == "stopped":
            return
        target = seconds
        track = self._current_track
        min_pos = track.cue_in if (track is not None and track.cue_in is not None) else 0.0
        if track is not None and track.cue_out is not None:
            max_pos = max(min_pos, track.cue_out - 0.05)
        else:
            max_pos = self._duration
        if self._duration > 0:
            max_pos = min(max_pos, self._duration)
        if max_pos > 0:
            target = max(min_pos, min(target, max_pos))
        else:
            target = max(min_pos, target)
        try:
            self._mpv.seek(target, reference="absolute", precision="exact")
        except Exception as exc:  # noqa: BLE001
            self.error.emit(f"Seek failed: {exc}")
            return
        self._position = target
        self.position_changed.emit(target)

    def seek_relative(self, delta: float) -> None:
        if not self._available or self._mpv is None or self._state == "stopped":
            return
        self.seek_absolute(self._position + delta)

    def set_master_volume(self, volume: int) -> None:
        self._master_volume = max(0, min(100, int(volume)))
        self.refresh_volume()

    @Slot(float)
    def _on_obs_position(self, pos: float) -> None:
        if self._state == "stopped":
            return
        self._position = pos
        self.position_changed.emit(pos)
        track = self._current_track
        if track is None:
            return
        cue_out = track.cue_out
        if self._loop_seek_guard and (cue_out is None or pos < cue_out - 0.15):
            self._loop_seek_guard = False

        if (
            cue_out is not None
            and self._state == "playing"
            and self._fade_mode != "out"
            and pos >= cue_out
        ):
            if self._play_mode == "repeat_track":
                if not self._loop_seek_guard:
                    self._loop_seek_guard = True
                    start_pos = track.cue_in if track.cue_in is not None else 0.0
                    self.seek_absolute(start_pos)
            elif self._play_mode in AUTO_ADVANCE_MODES:
                self.fade_out_and_stop(auto_next=True)
            else:
                self.fade_out_and_stop(auto_next=False)

    @Slot(float)
    def _on_obs_duration(self, dur: float) -> None:
        if self._state == "stopped" or dur <= 0 or self._duration_locked:
            return
        self._duration = dur
        self.duration_changed.emit(dur)

    @Slot(bool)
    def _on_obs_eof(self, reached: bool) -> None:
        if reached and self._state != "stopped":
            if self._play_mode == "repeat_track" and self._current_track is not None:
                locked_dur = self._duration if self._duration_locked else None
                self.play_track(self._current_track, exact_duration=locked_dur)
            elif self._play_mode in AUTO_ADVANCE_MODES:
                self.stop()
                self.track_finished.emit()
            else:
                self.stop()

    def shutdown(self) -> None:
        self._shutting_down = True
        self._cancel_fade()
        if self._duck_timer.isActive():
            self._duck_timer.stop()
        sfx_player = self._sfx_mpv
        self._sfx_mpv = None
        if sfx_player is not None:
            try:
                sfx_player.terminate()
            except Exception:  # noqa: BLE001
                pass
        player = self._mpv
        self._mpv = None
        self._available = False
        if player is not None:
            try:
                player.terminate()
            except Exception:  # noqa: BLE001
                pass
        handle = self._dll_dir_handle
        self._dll_dir_handle = None
        if handle is not None:
            try:
                handle.close()
            except Exception:  # noqa: BLE001
                pass
