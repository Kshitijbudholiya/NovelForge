"""
ui.icons
~~~~~~~~
Crisp, theme-colourable SVG icons drawn in code (Lucide-style, 24px grid).

The previous UI used Unicode glyphs (✦ ▸ ▶ ✕ ＋) whose appearance depends on
whichever font the OS happens to fall back to — hence the broken/uneven icons.
SVGs render identically everywhere and stay sharp on HiDPI screens.

Requires a QApplication to exist before first use.
"""

from __future__ import annotations

from functools import lru_cache

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QLabel

C = "currentColor"

_ICONS: dict[str, str] = {
    "sparkles": (
        '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/>'
        '<path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>'
    ),
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "close": '<path d="M18 6L6 18M6 6l12 12"/>',
    "chevron-right": '<path d="M9 6l6 6-6 6"/>',
    "chevron-down": '<path d="M6 9l6 6 6-6"/>',
    "chevron-up": '<path d="M6 15l6-6 6 6"/>',
    "book": (
        '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/>'
        '<path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>'
    ),
    "file-text": (
        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
        '<path d="M14 2v6h6M8 13h8M8 17h8M8 9h2"/>'
    ),
    "send": '<path d="M22 2L11 13"/><path d="M22 2l-7 20-4-9-9-4z"/>',
    "save": (
        '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>'
        '<path d="M17 21v-8H7v8M7 3v5h8"/>'
    ),
    "undo": '<path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-15-6.7L3 13"/>',
    "redo": '<path d="M21 7v6h-6"/><path d="M3 17a9 9 0 0 1 15-6.7L21 13"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>',
    "message": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "panel-right": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M15 3v18"/>',
    "pen": '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "type": '<path d="M4 7V4h16v3M9 20h6M12 4v16"/>',
    "list": '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    "check": '<path d="M20 6L9 17l-5-5"/>',
    "alert": (
        '<path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>'
        '<path d="M12 9v4M12 17h.01"/>'
    ),
    "trash": '<path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v6M14 11v6"/>',
    "feather": (
        '<path d="M20.2 6.2a5.5 5.5 0 0 0-7.8 0L4 14.6V20h5.4l8.4-8.4a5.5 5.5 0 0 0 2.4-5.4z"/>'
        '<path d="M16 8L2 22M17.5 15H9"/>'
    ),
    "file-plus": (
        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
        '<path d="M14 2v6h6M12 18v-6M9 15h6"/>'
    ),
    "replace": (
        '<path d="M14 4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-4a2 2 0 0 1-2-2z"/>'
        '<path d="M2 14h6M5 11v6M10 20l4-4-4-4"/>'
    ),
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "dot": f'<circle cx="12" cy="12" r="5" fill="{C}" stroke="none"/>',
}


def _svg(name: str, color: str, stroke: float) -> bytes:
    inner = _ICONS[name].replace(C, color)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" '
        f'stroke-linejoin="round">{inner}</svg>'
    ).encode()


def _dpr() -> float:
    screen = QGuiApplication.primaryScreen()
    return max(1.0, screen.devicePixelRatio() if screen else 1.0)


@lru_cache(maxsize=512)
def pixmap(name: str, color: str, size: int = 18, stroke: float = 2.0) -> QPixmap:
    dpr = _dpr()
    px = int(size * dpr)
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(_svg(name, color, stroke)))
    painter = QPainter(pm)
    renderer.render(painter, QRectF(0, 0, px, px))
    painter.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(
    name: str,
    color: str,
    size: int = 18,
    hover: str | None = None,
    disabled: str = "#5A5648",
    stroke: float = 2.0,
) -> QIcon:
    """QIcon with normal / hover(active) / disabled variants."""
    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size, stroke), QIcon.Mode.Normal)
    ic.addPixmap(pixmap(name, hover or color, size, stroke), QIcon.Mode.Active)
    ic.addPixmap(pixmap(name, disabled, size, stroke), QIcon.Mode.Disabled)
    return ic


def icon_label(name: str, color: str, size: int = 18, stroke: float = 2.0) -> QLabel:
    lbl = QLabel()
    lbl.setPixmap(pixmap(name, color, size, stroke))
    lbl.setFixedSize(size, size)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return lbl
