"""Synchronise Qt Quick rendering and map scene coordinates to captured pixels."""

from PySide6.QtCore import QDeadlineTimer
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QSignalSpy


def wait_for_frame(window: QQuickWindow) -> None:
    # The threaded render loop can emit frameSwapped on the render thread.
    # A Python callback there can contend for the GIL while grabWindow waits
    # for that same thread. Keep the signal receiver entirely in Qt.
    swapped = QSignalSpy(window.frameSwapped)
    deadline = QDeadlineTimer(3000)
    window.update()
    # A frame may arrive between count() and wait(), which waits for a new
    # emission. Recheck the recorded count even on a now-static window.
    while not swapped.count() and not deadline.hasExpired():
        swapped.wait(min(50, deadline.remainingTime()))

    assert swapped.count(), f"No frame from {window.objectName()}"


def window_image_scale(window: QQuickWindow, image: QImage) -> tuple[float, float]:
    # On Windows with the software renderer, grabWindow can return a physical
    # 800 x 450 image for a logical 640 x 360 window while its image DPR is 1.
    # Measure each axis from the captured dimensions so native pixel assertions
    # inspect the intended control, including at fractional display scales.
    assert not image.isNull()
    assert window.width() > 0 and window.height() > 0

    return image.width() / window.width(), image.height() / window.height()
