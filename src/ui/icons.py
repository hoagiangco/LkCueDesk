from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

APP_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
    '<stop offset="0%" stop-color="#3b82f6"/><stop offset="100%" stop-color="#3fb950"/>'
    '</linearGradient></defs>'
    '<rect x="2" y="2" width="60" height="60" rx="14" fill="#141923" stroke="#3b465c" stroke-width="3"/>'
    '<rect x="13" y="25" width="6.5" height="14" rx="3.2" fill="#3b82f6"/>'
    '<rect x="23" y="13" width="6.5" height="38" rx="3.2" fill="url(#g)"/>'
    '<rect x="33" y="20" width="6.5" height="24" rx="3.2" fill="url(#g)"/>'
    '<rect x="43" y="15" width="6.5" height="34" rx="3.2" fill="#3fb950"/>'
    '<circle cx="46.25" cy="15" r="2.2" fill="#ffffff" fill-opacity="0.35"/>'
    '</svg>'
)

_APP_ICON_CACHE: QIcon | None = None
_APP_ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)

ICONS: dict[str, str] = {
    "play": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<path d="M7 5.2v13.6a.8.8 0 0 0 1.2.7l11.2-6.8a.8.8 0 0 0 0-1.4L8.2 4.5A.8.8 0 0 0 7 5.2z" '
        'fill="{color}"/></svg>'
    ),
    "pause": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<rect x="6" y="4.5" width="4.5" height="15" rx="1.2" fill="{color}"/>'
        '<rect x="13.5" y="4.5" width="4.5" height="15" rx="1.2" fill="{color}"/>'
        '</svg>'
    ),
    "stop": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<rect x="5.5" y="5.5" width="13" height="13" rx="1.8" fill="{color}"/>'
        '</svg>'
    ),
    "prev_track": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<rect x="5.2" y="5.5" width="2.6" height="13" rx="0.9" fill="{color}"/>'
        '<path d="M18.2 5.6v12.8a.7.7 0 0 1-1.1.6L8.8 12.6a.7.7 0 0 1 0-1.2l8.3-6.4a.7.7 0 0 1 1.1.6z" '
        'fill="{color}"/></svg>'
    ),
    "next_track": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<path d="M5.8 5.6v12.8a.7.7 0 0 0 1.1.6l8.3-6.4a.7.7 0 0 0 0-1.2L6.9 5a.7.7 0 0 0-1.1.6z" '
        'fill="{color}"/>'
        '<rect x="16.2" y="5.5" width="2.6" height="13" rx="0.9" fill="{color}"/>'
        '</svg>'
    ),
    "fade_out": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<rect x="3" y="6" width="2.6" height="13" rx="0.8" fill="{color}"/>'
        '<rect x="7.4" y="8.6" width="2.6" height="10.4" rx="0.8" fill="{color}"/>'
        '<rect x="11.8" y="11.4" width="2.6" height="7.6" rx="0.8" fill="{color}"/>'
        '<rect x="16.2" y="14.2" width="2.6" height="4.8" rx="0.8" fill="{color}"/>'
        '<path d="M3 4.2L20.5 14" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>'
        '</svg>'
    ),
    "cue_in": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M6 4v16" stroke="{color}" stroke-width="2.4" stroke-linecap="round"/>'
        '<path d="M10 12h9M14.5 7.5L19 12l-4.5 4.5" stroke="{color}" stroke-width="2.2" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    ),
    "cue_out": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M18 4v16" stroke="{color}" stroke-width="2.4" stroke-linecap="round"/>'
        '<path d="M14 12H5M9.5 7.5L5 12l4.5 4.5" stroke="{color}" stroke-width="2.2" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    ),
    "clear_cue": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M6.5 5H4v14h2.5M17.5 5H20v14h-2.5" stroke="{color}" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M9.2 9.2l5.6 5.6M14.8 9.2l-5.6 5.6" stroke="{color}" stroke-width="2" '
        'stroke-linecap="round"/></svg>'
    ),
    "track_settings": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h11M19 17h1" stroke="{color}" '
        'stroke-width="2" stroke-linecap="round"/>'
        '<circle cx="15" cy="7" r="2.1" fill="{color}"/>'
        '<circle cx="9" cy="12" r="2.1" fill="{color}"/>'
        '<circle cx="17" cy="17" r="2.1" fill="{color}"/>'
        '</svg>'
    ),
    "mode_stop": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M4 12h11M11.5 8l4 4-4 4" stroke="{color}" stroke-width="2.1" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M19 6v12" stroke="{color}" stroke-width="2.4" stroke-linecap="round"/>'
        '</svg>'
    ),
    "mode_default": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M4 7h12M4 12h12M4 17h8" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<path d="M16 14.5l4 2.5-4 2.5v-5z" fill="{color}"/>'
        '</svg>'
    ),
    "mode_repeat_all": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M17 3l3.5 3.5L17 10" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M4 11V9a2.5 2.5 0 0 1 2.5-2.5h14" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<path d="M7 21l-3.5-3.5L7 14" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M20 13v2a2.5 2.5 0 0 1-2.5 2.5h-14" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '</svg>'
    ),
    "mode_repeat_one": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M17 3l3.5 3.5L17 10" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M4 11V9a2.5 2.5 0 0 1 2.5-2.5h14" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<path d="M7 21l-3.5-3.5L7 14" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M20 13v2a2.5 2.5 0 0 1-2.5 2.5h-14" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<text x="12" y="15.3" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
        'font-size="9.5" font-weight="700" fill="{color}">1</text>'
        '</svg>'
    ),
    "mode_random": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M16 4h4v4M4 19.5L20 4" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M20 16v4h-4M14.5 14.5L20 20M4 4.5l5.5 5.5" stroke="{color}" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    ),
    "volume": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M4.5 9.5H8l4.5-4v13l-4.5-4H4.5a.8.8 0 0 1-.8-.8v-3.4a.8.8 0 0 1 .8-.8z" '
        'fill="{color}"/>'
        '<path d="M16 8.8a4.5 4.5 0 0 1 0 6.4M18.8 6.2a8 8 0 0 1 0 11.6" '
        'stroke="{color}" stroke-width="1.9" stroke-linecap="round"/></svg>'
    ),
    "volume_mute": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M4.5 9.5H8l4.5-4v13l-4.5-4H4.5a.8.8 0 0 1-.8-.8v-3.4a.8.8 0 0 1 .8-.8z" '
        'fill="{color}"/>'
        '<path d="M16.2 9.4l4.8 5.2M21 9.4l-4.8 5.2" stroke="{color}" stroke-width="2" '
        'stroke-linecap="round"/></svg>'
    ),
    "duck": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<rect x="9" y="3.5" width="6" height="10.5" rx="3" stroke="{color}" stroke-width="2"/>'
        '<path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M8.5 21h7" '
        'stroke="{color}" stroke-width="2" stroke-linecap="round"/></svg>'
    ),
    "pin": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M9 4h6l-1 6 3 3H7l3-3-1-6z" stroke="{color}" stroke-width="1.9" '
        'stroke-linejoin="round" fill="{color}" fill-opacity="0.25"/>'
        '<path d="M12 13v7" stroke="{color}" stroke-width="2" stroke-linecap="round"/></svg>'
    ),
    "folder": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M3.5 7.5A1.5 1.5 0 0 1 5 6h4.2l2 2H19a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5v-10z" '
        'stroke="{color}" stroke-width="1.9" stroke-linejoin="round"/></svg>'
    ),
    "sfx": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
        '<path d="M13 2.5L4.8 13.2h6.4L10.8 21.5l8.4-10.7h-6.4L13 2.5z" '
        'stroke="{color}" stroke-width="1.9" stroke-linejoin="round" fill="{color}" fill-opacity="0.22"/></svg>'
    ),
}

_ICON_CACHE: dict[tuple[str, str, int], QIcon] = {}


def svg_pixmap(name: str, color: str = "#e6e8ee", size: int = 16) -> QPixmap:
    template = ICONS[name]
    data = QByteArray(template.format(color=color).encode("utf-8"))
    renderer = QSvgRenderer(data)
    dpr = 2
    px = size * dpr
    pixmap = QPixmap(px, px)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


def svg_icon(name: str, color: str = "#e6e8ee", size: int = 16) -> QIcon:
    key = (name, color, size)
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached
    icon = QIcon(svg_pixmap(name, color=color, size=size))
    _ICON_CACHE[key] = icon
    return icon


def _render_app_pixmap(size: int) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(APP_ICON_SVG.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return pixmap


def app_logo_pixmap(size: int = 64) -> QPixmap:
    dpr = 2
    pixmap = _render_app_pixmap(size * dpr)
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


def app_icon(ico_path: Path | None = None) -> QIcon:
    global _APP_ICON_CACHE
    if ico_path is not None and ico_path.is_file():
        loaded = QIcon(str(ico_path))
        if not loaded.isNull():
            _APP_ICON_CACHE = loaded
            return loaded
    if _APP_ICON_CACHE is not None and not _APP_ICON_CACHE.isNull():
        return _APP_ICON_CACHE
    icon = QIcon()
    for sz in _APP_ICON_SIZES:
        icon.addPixmap(_render_app_pixmap(sz))
    _APP_ICON_CACHE = icon
    return icon


def write_ico(path: Path) -> None:
    images: list[tuple[int, bytes]] = []
    for sz in _APP_ICON_SIZES:
        pix = _render_app_pixmap(sz)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pix.save(buf, "PNG")
        buf.close()
        images.append((sz, bytes(ba)))

    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = bytearray()
    payload = bytearray()
    for sz, png in images:
        w = 0 if sz >= 256 else sz
        h = 0 if sz >= 256 else sz
        entries += struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(png), offset)
        payload += png
        offset += len(png)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + bytes(entries) + bytes(payload))
