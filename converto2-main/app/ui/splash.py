"""Native startup splash in the MorphForge logo palette.

The bar only moves when a real startup step completes (see main.py); there are no
timers and no artificial delays. Painted with QPainter so it appears before any
heavier widget is built.
"""
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QFont
from PySide6.QtWidgets import QWidget, QApplication

from app.ui.design_tokens import LOGO_AMBER, LOGO_CYAN, LOGO_INK, LOGO_PINK, LOGO_RED, LOGO_VIOLET

WIDTH, HEIGHT = 520, 260


class StartupSplash(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint)
        self.setFixedSize(WIDTH, HEIGHT)
        self.progress = 0
        self.message = 'Starting'
        self.warning = ''
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def update_step(self, percent, message, warning=''):
        """Called only from real startup steps; repaints immediately."""
        self.progress = max(0, min(100, int(percent)))
        self.message = message
        if warning:
            self.warning = warning
        self.repaint()
        QApplication.processEvents()

    def finish(self, window):
        """Close once the main window is shown; the splash never outlives the start-up."""
        self.hide()
        self.deleteLater()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = QRectF(1, 1, WIDTH - 2, HEIGHT - 2)
        painter.setPen(QPen(QColor(LOGO_VIOLET), 1))
        painter.setBrush(QColor(LOGO_INK))
        painter.drawRoundedRect(card, 18, 18)

        heat = QLinearGradient(40, 0, WIDTH - 40, 0)
        for position, colour in ((0, LOGO_RED), (.3, LOGO_AMBER), (.65, LOGO_PINK), (1, LOGO_CYAN)):
            heat.setColorAt(position, QColor(colour))

        title = QFont('Unbounded', 28, QFont.Weight.ExtraBold)
        painter.setFont(title)
        painter.setPen(QColor('#FFFFFF'))
        painter.drawText(QRectF(0, 40, WIDTH, 50), Qt.AlignmentFlag.AlignCenter, 'MorphForge')

        painter.setFont(QFont('Unbounded', 10, QFont.Weight.Light))
        painter.setPen(QColor('#C9BFFF'))
        painter.drawText(QRectF(0, 90, WIDTH, 24), Qt.AlignmentFlag.AlignCenter,
                         'any format in, perfect format out')

        track = QRectF(60, 160, WIDTH - 120, 8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 30))
        painter.drawRoundedRect(track, 4, 4)
        fill = QRectF(track.left(), track.top(), track.width() * self.progress / 100, track.height())
        painter.setBrush(heat)
        painter.drawRoundedRect(fill, 4, 4)

        painter.setFont(QFont('Unbounded', 9, QFont.Weight.Light))
        painter.setPen(QColor('#C9BFFF'))
        painter.drawText(QRectF(60, 180, WIDTH - 120, 22), Qt.AlignmentFlag.AlignLeft, self.message)
        if self.warning:
            painter.setPen(QColor(LOGO_AMBER))
            painter.drawText(QRectF(60, 204, WIDTH - 120, 40), Qt.AlignmentFlag.AlignLeft
                             | Qt.TextFlag.TextWordWrap, self.warning)
        painter.end()


class SplashController:
    """Native splash first; the logo page replaces it only once WebEngine has loaded it.

    If QtWebEngine is missing or the page fails to load, the native splash stays and the
    application starts exactly as before. Progress messages are queued until the page is ready.
    """

    def __init__(self, logo_path):
        self.native = StartupSplash()
        self.native.show()
        self.web = None
        self.ready = False
        self.pending = []
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtWebEngineWidgets import QWebEngineView
            self.web = QWebEngineView()
            self.web.setWindowFlags(Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint)
            self.web.setFixedSize(560, 420)
            self.web.loadFinished.connect(self._loaded)
            self.web.load(QUrl.fromLocalFile(str(logo_path)))
        except Exception:
            self.web = None

    def _loaded(self, ok):
        if not ok or self.web is None:
            self.web = None
            return
        self.ready = True
        for script in self.pending:
            self.web.page().runJavaScript(script)
        self.pending.clear()
        self.web.show()
        self.native.hide()

    def update(self, percent, message, warning=''):
        import json
        self.native.update_step(percent, message, warning)
        if self.web is None:
            return
        script = (f'setProgress({int(percent)}, {json.dumps(message)}, {json.dumps(warning)});')
        if self.ready:
            self.web.page().runJavaScript(script)
        else:
            self.pending.append(script)

    def finish(self, window):
        self.native.finish(window)
        if self.web is not None:
            self.web.close()
            self.web.deleteLater()
            self.web = None
