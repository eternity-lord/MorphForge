"""Windows Qt desktop entry point; no admin elevation or system mutation on import."""
import os
import sys
from pathlib import Path


def main():
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from app.core.settings import Settings
    from app.i18n import set_language
    from app.ui.theme import apply_theme
    # Fractional display scaling (125%/150%) must not round the whole UI.
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName('EDIUS Booster')
    app.setOrganizationName('Mohammad Irani')

    from app.ui.splash import SplashController
    base = Path(__file__).resolve().parent
    splash = SplashController(base / 'assets' / 'brand' / 'logo.html')
    app.processEvents()

    # Each step reports only after it has really finished; the bar never moves on a timer.
    splash.update(10, 'Reading settings')
    settings = Settings()

    splash.update(25, 'Applying language and theme')
    set_language(settings.get('language', 'en'))
    apply_theme(app, settings.get('theme', 'system'))

    splash.update(40, 'Checking FFmpeg and ffprobe')
    from app.core.process import tool, ToolError
    missing = []
    for name in ('ffmpeg', 'ffprobe'):
        try:
            tool(name)
        except ToolError:
            missing.append(name)
    warning = ('Missing: ' + ', '.join(missing) + ' — place beside the app or on PATH') if missing else ''

    splash.update(60, 'Loading cached hardware profile', warning)
    from app.core.capabilities import load_cached_capabilities
    cached = load_cached_capabilities()
    hardware = 'Hardware profile loaded' if cached else 'Hardware profile will be detected after start'

    from app.ui.main_window import MainWindow
    splash.update(80, 'Building window')
    window = MainWindow(settings)
    splash.update(95, hardware, warning)
    window.show()
    splash.finish(window)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
