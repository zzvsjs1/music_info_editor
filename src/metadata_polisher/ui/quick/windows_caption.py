"""Keep the extended Qt Quick title bar draggable with native Windows behaviour."""

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QEvent, QObject, QPoint, QSizeF, Qt
from PySide6.QtQuick import QQuickWindow

_WM_NCHITTEST = 0x0084
_HTCAPTION = 2
_SM_CYCAPTION = 4
_SM_CXSIZEFRAME = 32
_SM_CXPADDEDBORDER = 92

_user32 = ctypes.WinDLL("user32")
_user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
_user32.GetDpiForWindow.argtypes = [wintypes.HWND]
_user32.GetSystemMetricsForDpi.argtypes = [ctypes.c_int, wintypes.UINT]


class _WindowFrame(QObject):
    def __init__(self, window: QQuickWindow) -> None:
        super().__init__(window)
        self.window = window
        self.handle: int | None = None
        self.border = 0
        self._last_position: QPoint | None = None
        window.installEventFilter(self)
        if window.isExposed():
            self._attach()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # Close can release the native surface without destroying the QML window.
        if event.type() == QEvent.Type.PlatformSurface:
            self.handle = None
        elif event.type() == QEvent.Type.Hide and self.handle is not None:
            if self.window.windowState() == Qt.WindowState.WindowNoState:
                self._last_position = self.window.position()
        elif event.type() == QEvent.Type.Expose and self.handle is None and self.window.isExposed():
            self._attach()
        elif event.type() == QEvent.Type.DevicePixelRatioChange and self.handle is not None:
            self._measure()
        return False

    def _attach(self) -> None:
        # Asking for winId before exposure would create hidden dialogues at start-up.
        window = self.window
        self.handle = int(window.winId())
        self._measure()
        if (window.flags() & Qt.WindowType.ExpandedClientAreaHint
                and window.windowState() == Qt.WindowState.WindowNoState):
            # Qt 6.12 finalises the expanded frame margins on the first frame
            # move. Preserve the client rectangle now, before the user's first
            # resize can unexpectedly add the difference at fractional DPI.
            client = window.geometry()
            window.setFramePosition(window.framePosition())
            # Recreating a dialogue also shifts its origin by the old margins.
            # Keep its position within this session if that screen is still there.
            if self._last_position is not None and window.screen().availableGeometry().contains(self._last_position):
                client.moveTopLeft(self._last_position)
            window.setGeometry(client)
        self._last_position = None

    def _measure(self) -> None:
        # Match QWindowsWindow::handleNonClientHitTest. It reserves three
        # buttons in physical pixels, independently of Qt's scale override.
        dpi = _user32.GetDpiForWindow(self.handle)
        self.border = (_user32.GetSystemMetricsForDpi(_SM_CXSIZEFRAME, dpi)
                       + _user32.GetSystemMetricsForDpi(_SM_CXPADDEDBORDER, dpi))
        height = self.border + _user32.GetSystemMetricsForDpi(_SM_CYCAPTION, dpi)
        width = 3 * int(1.5 * height)
        self.window.setProperty("captionButtons", QSizeF(width, height) / self.window.devicePixelRatio())

    def is_caption(self, packed: int) -> bool:
        # Both coordinates are signed for monitors to the left or above the
        # primary display. Convert to client pixels before applying Qt's scale.
        point = wintypes.POINT(ctypes.c_short(packed).value, ctypes.c_short(packed >> 16).value)
        if not _user32.ScreenToClient(self.handle, ctypes.byref(point)):
            return False

        window = self.window
        scale = window.devicePixelRatio()
        x, y = point.x / scale, point.y / scale
        if not 0 <= y < window.property("captionHeight") or not 0 <= x < window.width():
            return False

        if window.windowState() != Qt.WindowState.WindowMaximized and (
            point.x < self.border or point.y < self.border or point.x >= window.width() * scale - self.border
        ):
            return False

        return bool(window.isCaptionAt(x, y))  # type: ignore[attr-defined]  # Defined by AppWindow.qml.


class _CaptionFilter(QAbstractNativeEventFilter):
    def __init__(self, root: QQuickWindow) -> None:
        super().__init__()
        self.frames = [_WindowFrame(window) for window in (root, *root.findChildren(QQuickWindow))
                       if window.property("integratedTitleBar") is not None]

    def nativeEventFilter(self, event_type: object, message: int, /) -> tuple[bool, int]:
        # Qt's built-in caption is shorter than the toolbar. Let Windows own
        # the gesture from button-down, including fast drags and double-clicks.
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == _WM_NCHITTEST and msg.hWnd:
            for frame in self.frames:
                if frame.handle == msg.hWnd and frame.is_caption(msg.lParam):
                    return True, _HTCAPTION
        return False, 0


def install_caption_filter(root: QQuickWindow) -> None:
    app = QCoreApplication.instance()
    assert app is not None
    captions = _CaptionFilter(root)
    app.installNativeEventFilter(captions)
    root.destroyed.connect(lambda: app.removeNativeEventFilter(captions))
