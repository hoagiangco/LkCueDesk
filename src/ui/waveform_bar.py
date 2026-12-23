from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from core.models import CueTrack, fmt_time

PAD_X = 8
PAD_Y = 6
HIT_RADIUS = 7
HANDLE_HIT_BOTTOM = PAD_Y + 12
CUE_EDGE_SEEK_SLOP = 4
MIN_CUE_GAP = 0.1
SEEK_OUT_MARGIN = 0.05

BG_COLOR = QColor("#16191f")
BORDER_COLOR = QColor("#2f3545")
AXIS_COLOR = QColor("#252a36")
DIM_WAVE_COLOR = QColor("#3a4152")
ACTIVE_WAVE_COLOR = QColor("#4ea1ff")
PLAYED_WAVE_COLOR = QColor("#7cc0ff")
CUE_REGION_BG = QColor(78, 161, 255, 22)

BAR_DIM_COLOR = QColor("#303644")
BAR_ACTIVE_COLOR = QColor("#3d7fd6")
BAR_PLAYED_COLOR = QColor("#66b2ff")

CUE_IN_COLOR = QColor("#3fb950")
CUE_OUT_COLOR = QColor("#f85149")
HANDLE_HIGHLIGHT_BORDER = QColor("#ffffff")
PLAYHEAD_COLOR = QColor("#ffffff")
PLAYHEAD_DIM_COLOR = QColor(255, 255, 255, 95)
SCRUB_PREVIEW_COLOR = QColor("#ffd166")
MUTED_TEXT_COLOR = QColor("#7f8798")
HOVER_GUIDE_COLOR = QColor(230, 232, 238, 70)
HOVER_PILL_BG = QColor(22, 25, 31, 232)
HOVER_PILL_BORDER = QColor("#464e62")
HOVER_TEXT_COLOR = QColor("#e6e8ee")


class WaveformBar(QWidget):
    seek_requested = Signal(float)
    cue_changed = Signal(object, object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(64)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._peaks: list[float] | None = None
        self._duration: float = 0.0
        self._position: float = 0.0
        self._cue_in: float | None = None
        self._cue_out: float | None = None
        self._is_video: bool = False
        self._loading: bool = False
        self._has_track: bool = False
        self._seekable: bool = False

        self._dragging: str | None = None  # "in" | "out" | "seek" | None
        self._drag_in: float | None = None
        self._drag_out: float | None = None
        self._drag_seek_pos: float | None = None
        self._hover_x: float | None = None
        self._hover_marker: str | None = None

    def set_seekable(self, seekable: bool) -> None:
        new_val = bool(seekable)
        if self._seekable == new_val:
            return
        self._seekable = new_val
        if not self._seekable and self._dragging == "seek":
            self._dragging = None
            self._drag_seek_pos = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()

    def set_track(
        self,
        track: CueTrack | None,
        peaks: list[float] | None = None,
        loading: bool = False,
    ) -> None:
        self._dragging = None
        self._drag_seek_pos = None
        self._hover_marker = None
        if track is None:
            self.clear()
            return
        self._has_track = True
        self._is_video = track.is_video
        self._duration = track.duration if track.duration is not None and track.duration > 0 else 0.0
        self._position = 0.0
        self._cue_in = track.cue_in
        self._cue_out = track.cue_out
        self._peaks = None if track.is_video else peaks
        self._loading = False if track.is_video else loading
        self.update()

    def set_peaks(self, peaks: list[float] | None, loading: bool = False) -> None:
        if self._is_video:
            return
        self._peaks = peaks
        self._loading = loading
        self.update()

    def set_duration(self, duration: float) -> None:
        new_dur = duration if duration > 0 else 0.0
        if self._duration != new_dur:
            self._duration = new_dur
            self.update()

    def set_position(self, position: float) -> None:
        new_pos = max(0.0, position)
        if self._duration > 0:
            new_pos = min(new_pos, self._duration)
        if abs(self._position - new_pos) > 0.01:
            self._position = new_pos
            self.update()

    def set_cue(self, cue_in: float | None, cue_out: float | None) -> None:
        if self._dragging in ("in", "out"):
            return
        self._cue_in = cue_in
        self._cue_out = cue_out
        if self._dragging == "seek" and self._drag_seek_pos is not None:
            self._drag_seek_pos = self._clamp_seek_time(self._drag_seek_pos)
        self.update()

    def clear(self) -> None:
        self._has_track = False
        self._seekable = False
        self._peaks = None
        self._duration = 0.0
        self._position = 0.0
        self._cue_in = None
        self._cue_out = None
        self._is_video = False
        self._loading = False
        self._dragging = None
        self._drag_seek_pos = None
        self._hover_x = None
        self._hover_marker = None
        self.update()

    def _inner_rect(self) -> QRectF:
        return QRectF(
            PAD_X,
            PAD_Y,
            max(1.0, self.width() - 2 * PAD_X),
            max(1.0, self.height() - 2 * PAD_Y),
        )

    def _time_to_x(self, seconds: float) -> float:
        rect = self._inner_rect()
        if self._duration <= 0:
            return rect.left()
        ratio = max(0.0, min(1.0, seconds / self._duration))
        return rect.left() + ratio * rect.width()

    def _x_to_time(self, x: float) -> float:
        rect = self._inner_rect()
        if self._duration <= 0:
            return 0.0
        ratio = max(0.0, min(1.0, (x - rect.left()) / rect.width()))
        return ratio * self._duration

    def _current_cues(self) -> tuple[float | None, float | None]:
        if self._dragging in ("in", "out"):
            return self._drag_in, self._drag_out
        return self._cue_in, self._cue_out

    def _is_in_active_cue(self, seconds: float) -> bool:
        c_in, c_out = self._current_cues()
        eff_in = c_in if c_in is not None else 0.0
        eff_out = c_out if c_out is not None else self._duration
        return eff_in <= seconds <= eff_out

    def _clamp_seek_time(self, seconds: float) -> float:
        c_in, c_out = self._current_cues()
        min_pos = c_in if c_in is not None else 0.0
        if c_out is not None:
            max_pos = max(min_pos, c_out - SEEK_OUT_MARGIN)
        else:
            max_pos = self._duration
        if self._duration > 0:
            max_pos = min(max_pos, self._duration)
        if max_pos > 0:
            return max(min_pos, min(seconds, max_pos))
        return max(min_pos, seconds)

    def _is_body_seek_hit(self, x: float) -> bool:
        if not self._has_track or self._duration <= 0:
            return False
        c_in, c_out = self._current_cues()
        eff_in = c_in if c_in is not None else 0.0
        eff_out = c_out if c_out is not None else self._duration
        x_in = self._time_to_x(eff_in)
        x_out = self._time_to_x(eff_out)
        return (x_in - CUE_EDGE_SEEK_SLOP) <= x <= (x_out + CUE_EDGE_SEEK_SLOP)

    def _hit_marker(self, x: float, y: float) -> str | None:
        if not self._has_track or self._duration <= 0 or y > HANDLE_HIT_BOTTOM:
            return None
        c_in, c_out = self._current_cues()
        dist_in = abs(x - self._time_to_x(c_in)) if c_in is not None else float("inf")
        dist_out = abs(x - self._time_to_x(c_out)) if c_out is not None else float("inf")
        if dist_in <= HIT_RADIUS and dist_out <= HIT_RADIUS:
            return "in" if dist_in <= dist_out else "out"
        if dist_in <= HIT_RADIUS:
            return "in"
        if dist_out <= HIT_RADIUS:
            return "out"
        return None

    def _draw_marker(
        self,
        painter: QPainter,
        x: float,
        color: QColor,
        rect: QRectF,
        highlighted: bool = False,
    ) -> None:
        line_color = color.lighter(120) if highlighted else color
        pen = QPen(line_color, 2)
        painter.setPen(pen)
        painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))

        handle_color = color.lighter(125) if highlighted else color
        painter.setPen(
            QPen(HANDLE_HIGHLIGHT_BORDER, 1) if highlighted else Qt.PenStyle.NoPen
        )
        painter.setBrush(handle_color)
        pin = QPolygonF(
            [
                QPointF(x - 5.5, rect.top()),
                QPointF(x + 5.5, rect.top()),
                QPointF(x + 5.5, rect.top() + 4.5),
                QPointF(x, rect.top() + 10.5),
                QPointF(x - 5.5, rect.top() + 4.5),
            ]
        )
        painter.drawPolygon(pin)

    def _draw_time_pill(
        self,
        painter: QPainter,
        anchor_x: float,
        seconds: float,
        rect: QRectF,
        border_color: QColor,
        text_color: QColor,
        below_handle: bool = False,
    ) -> None:
        label = fmt_time(seconds, show_tenths=True)
        font = QFont("Consolas", 8)
        painter.setFont(font)
        fm = painter.fontMetrics()
        pill_w = fm.horizontalAdvance(label) + 10.0
        pill_h = 16.0
        pill_x = anchor_x - pill_w / 2.0
        pill_x = max(rect.left() + 1.0, min(pill_x, rect.right() - pill_w - 1.0))
        pill_y = rect.top() + (13.0 if below_handle else 2.0)
        pill_rect = QRectF(pill_x, pill_y, pill_w, pill_h)

        painter.setPen(QPen(border_color, 1))
        painter.setBrush(HOVER_PILL_BG)
        painter.drawRoundedRect(pill_rect, 3, 3)
        painter.setPen(text_color)
        painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, label)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(BORDER_COLOR, 1))
        painter.setBrush(BG_COLOR)
        painter.drawRoundedRect(outer, 5, 5)

        inner = self._inner_rect()
        mid_y = inner.center().y()

        if not self._has_track or self._duration <= 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(BAR_DIM_COLOR)
            painter.drawRoundedRect(QRectF(inner.left(), mid_y - 3, inner.width(), 6), 3, 3)

            if not self._has_track:
                label = "No track loaded"
            elif self._is_video:
                label = "Video — Audio Only"
            elif self._loading:
                label = "Loading waveform..."
            else:
                label = "Duration unavailable"
            painter.setPen(MUTED_TEXT_COLOR)
            font = painter.font()
            font.setPointSize(8)
            painter.setFont(font)
            painter.drawText(inner, Qt.AlignmentFlag.AlignCenter, label)
            painter.end()
            return

        c_in, c_out = self._current_cues()
        eff_in = c_in if c_in is not None else 0.0
        eff_out = c_out if c_out is not None else self._duration
        x_in = self._time_to_x(eff_in)
        x_out = self._time_to_x(eff_out)
        x_pos = self._time_to_x(self._position)

        # Highlight active cue region subtly.
        if c_in is not None or c_out is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(CUE_REGION_BG)
            painter.drawRect(QRectF(x_in, inner.top(), max(0.0, x_out - x_in), inner.height()))

        if not self._is_video and self._peaks:
            peaks = self._peaks
            n_peaks = len(peaks)
            width = max(1, int(inner.width()))
            half_h = inner.height() * 0.44
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.setPen(QPen(AXIS_COLOR, 1))
            painter.drawLine(QPointF(inner.left(), mid_y), QPointF(inner.right(), mid_y))
            for px in range(0, width, 2):
                x = inner.left() + px
                t = (px / width) * self._duration
                idx = min(n_peaks - 1, int((px / width) * n_peaks))
                amp = peaks[idx]
                bar_h = max(1.0, amp * half_h)
                in_cue = eff_in <= t <= eff_out
                if in_cue:
                    color = PLAYED_WAVE_COLOR if t <= self._position else ACTIVE_WAVE_COLOR
                else:
                    color = DIM_WAVE_COLOR
                painter.setPen(QPen(color, 1))
                painter.drawLine(QPointF(x, mid_y - bar_h), QPointF(x, mid_y + bar_h))
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        else:
            bar_h = 8.0
            bar_y = mid_y - bar_h / 2
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(BAR_DIM_COLOR)
            painter.drawRoundedRect(QRectF(inner.left(), bar_y, inner.width(), bar_h), 4, 4)

            painter.setBrush(BAR_ACTIVE_COLOR)
            painter.drawRoundedRect(
                QRectF(x_in, bar_y, max(0.0, x_out - x_in), bar_h),
                4,
                4,
            )

            played_start = max(inner.left(), x_in)
            played_end = min(x_pos, x_out)
            if played_end > played_start:
                painter.setBrush(BAR_PLAYED_COLOR)
                painter.drawRoundedRect(
                    QRectF(played_start, bar_y, played_end - played_start, bar_h),
                    4,
                    4,
                )

            hint = ""
            if self._is_video:
                hint = "Video — Audio Only"
            elif self._loading:
                hint = "Loading waveform..."
            if hint:
                painter.setPen(MUTED_TEXT_COLOR)
                font = painter.font()
                font.setPointSize(8)
                painter.setFont(font)
                painter.drawText(
                    inner.adjusted(0, 0, -2, -2),
                    Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight,
                    hint,
                )

        # Draw Cue In / Cue Out markers.
        in_hl = self._dragging == "in" or (self._dragging is None and self._hover_marker == "in")
        out_hl = self._dragging == "out" or (self._dragging is None and self._hover_marker == "out")
        if c_in is not None:
            self._draw_marker(painter, self._time_to_x(c_in), CUE_IN_COLOR, inner, highlighted=in_hl)
        if c_out is not None:
            self._draw_marker(painter, self._time_to_x(c_out), CUE_OUT_COLOR, inner, highlighted=out_hl)

        # Draw playhead.
        if self._position >= 0:
            ph_color = PLAYHEAD_DIM_COLOR if self._dragging == "seek" else PLAYHEAD_COLOR
            painter.setPen(QPen(ph_color, 1.5))
            painter.drawLine(QPointF(x_pos, inner.top()), QPointF(x_pos, inner.bottom()))

        # Draw scrub preview or compact timestamp tooltip while dragging/hovering.
        if self._dragging in ("in", "out"):
            drag_t = self._drag_in if self._dragging == "in" else self._drag_out
            if drag_t is not None:
                accent = CUE_IN_COLOR if self._dragging == "in" else CUE_OUT_COLOR
                self._draw_time_pill(
                    painter,
                    self._time_to_x(drag_t),
                    drag_t,
                    inner,
                    accent,
                    accent,
                    below_handle=True,
                )
        elif self._dragging == "seek" and self._drag_seek_pos is not None:
            x_scrub = self._time_to_x(self._drag_seek_pos)
            painter.setPen(QPen(SCRUB_PREVIEW_COLOR, 2))
            painter.drawLine(QPointF(x_scrub, inner.top()), QPointF(x_scrub, inner.bottom()))
            self._draw_time_pill(
                painter,
                x_scrub,
                self._drag_seek_pos,
                inner,
                SCRUB_PREVIEW_COLOR,
                SCRUB_PREVIEW_COLOR,
            )
        elif self._hover_x is not None:
            hx = max(inner.left(), min(self._hover_x, inner.right()))
            hover_t = self._x_to_time(hx)
            if self._hover_marker is None:
                painter.setPen(QPen(HOVER_GUIDE_COLOR, 1))
                painter.drawLine(QPointF(hx, inner.top()), QPointF(hx, inner.bottom()))
            in_cue = self._is_in_active_cue(hover_t)
            self._draw_time_pill(
                painter,
                hx,
                hover_t,
                inner,
                HOVER_PILL_BORDER,
                HOVER_TEXT_COLOR if in_cue else MUTED_TEXT_COLOR,
                below_handle=(self._hover_marker is not None),
            )

        painter.end()

    def _update_hover_state(self, x: float, y: float) -> None:
        if not self._has_track or self._duration <= 0:
            self._hover_x = None
            self._hover_marker = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return
        inner = self._inner_rect()
        self._hover_x = max(inner.left(), min(x, inner.right()))
        self._hover_marker = self._hit_marker(x, y)
        if self._hover_marker is not None:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif self._seekable and self._is_body_seek_hit(self._hover_x):
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton and self._dragging is not None:
            self._dragging = None
            self._drag_seek_pos = None
            self._update_hover_state(event.position().x(), event.position().y())
            self.update()
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton or not self._has_track or self._duration <= 0:
            return
        x = event.position().x()
        y = event.position().y()
        hit = self._hit_marker(x, y)
        if hit is not None:
            self._dragging = hit
            self._drag_in = self._cue_in
            self._drag_out = self._cue_out
            self.setCursor(Qt.CursorShape.SizeHorCursor)
            self.update()
            event.accept()
            return
        if not self._seekable or not self._is_body_seek_hit(x):
            event.ignore()
            return
        self._dragging = "seek"
        self._drag_seek_pos = self._clamp_seek_time(self._x_to_time(x))
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.update()
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        x = event.position().x()
        y = event.position().y()
        if self._dragging in ("in", "out") and self._duration > 0:
            t = round(self._x_to_time(x), 2)
            if self._dragging == "in":
                max_in = (
                    self._drag_out - MIN_CUE_GAP
                    if self._drag_out is not None
                    else self._duration - MIN_CUE_GAP
                )
                self._drag_in = max(0.0, min(t, max(0.0, max_in)))
            else:
                min_out = (self._drag_in + MIN_CUE_GAP) if self._drag_in is not None else MIN_CUE_GAP
                self._drag_out = max(min(min_out, self._duration), min(t, self._duration))
            self.update()
            event.accept()
            return

        if self._dragging == "seek" and self._duration > 0:
            self._drag_seek_pos = self._clamp_seek_time(self._x_to_time(x))
            self.update()
            event.accept()
            return

        self._update_hover_state(x, y)
        if self._has_track and self._duration > 0:
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._dragging is None and (self._hover_x is not None or self._hover_marker is not None):
            self._hover_x = None
            self._hover_marker = None
            self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._dragging is None:
            return
        mode = self._dragging
        self._dragging = None
        if mode in ("in", "out"):
            self._cue_in = self._drag_in
            self._cue_out = self._drag_out
            self._update_hover_state(event.position().x(), event.position().y())
            self.update()
            self.cue_changed.emit(self._cue_in, self._cue_out)
        elif mode == "seek":
            target = self._drag_seek_pos
            self._drag_seek_pos = None
            self._update_hover_state(event.position().x(), event.position().y())
            self.update()
            if target is not None and self._seekable:
                self.seek_requested.emit(target)
        event.accept()
