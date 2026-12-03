"""Semantic light/dark palette and typography."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFontDatabase, QPalette
from PyQt6.QtWidgets import QApplication


def _is_dark(app: QApplication) -> bool:
    try:
        scheme = app.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return True
        if scheme == Qt.ColorScheme.Light:
            return False
    except AttributeError:
        pass
    return app.palette().color(QPalette.ColorRole.Window).lightness() < 128


def apply_theme(app: QApplication) -> None:
    dark = _is_dark(app)
    palette = QPalette()
    if dark:
        values = {
            QPalette.ColorRole.Window: "#1C1C1E",
            QPalette.ColorRole.WindowText: "#F5F5F7",
            QPalette.ColorRole.Base: "#141416",
            QPalette.ColorRole.AlternateBase: "#2C2C2E",
            QPalette.ColorRole.Text: "#F5F5F7",
            QPalette.ColorRole.Button: "#2C2C2E",
            QPalette.ColorRole.ButtonText: "#F5F5F7",
            QPalette.ColorRole.Highlight: "#0A84FF",
            QPalette.ColorRole.HighlightedText: "#FFFFFF",
            QPalette.ColorRole.ToolTipBase: "#2C2C2E",
            QPalette.ColorRole.ToolTipText: "#F5F5F7",
            QPalette.ColorRole.PlaceholderText: "#B0B0B5",
            QPalette.ColorRole.Mid: "#3A3A3C",
        }
    else:
        values = {
            QPalette.ColorRole.Window: "#F5F5F7",
            QPalette.ColorRole.WindowText: "#1D1D1F",
            QPalette.ColorRole.Base: "#FFFFFF",
            QPalette.ColorRole.AlternateBase: "#F5F5F7",
            QPalette.ColorRole.Text: "#1D1D1F",
            QPalette.ColorRole.Button: "#FFFFFF",
            QPalette.ColorRole.ButtonText: "#1D1D1F",
            QPalette.ColorRole.Highlight: "#0066CC",
            QPalette.ColorRole.HighlightedText: "#FFFFFF",
            QPalette.ColorRole.ToolTipBase: "#FFFFFF",
            QPalette.ColorRole.ToolTipText: "#1D1D1F",
            QPalette.ColorRole.PlaceholderText: "#6E6E73",
            QPalette.ColorRole.Mid: "#D2D2D7",
        }
    for role, color in values.items():
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    font.setPointSizeF(10.5)
    app.setFont(font)
