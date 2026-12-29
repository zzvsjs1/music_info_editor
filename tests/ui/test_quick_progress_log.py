"""Progress bursts must not repeatedly lay out a whole Qt Quick text document."""

import pytest
from PySide6.QtCore import QMetaObject, Qt
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QSignalSpy

from metadata_polisher.execution.events import OperationStageChanged
from metadata_polisher.session.state import OperationKind
from tests.ui.rendering import wait_for_frame
from tests.ui.test_quick_window import backend, scene  # noqa: F401


def _progress_window(main, qtbot):
    window = main.findChild(QQuickWindow, "operationProgressWindow")
    qtbot.waitUntil(window.isExposed)
    wait_for_frame(window)
    return window, window.findChild(QQuickItem, "progressLog")


@pytest.fixture
def progress(scene, qtbot):  # noqa: F811
    main, host = scene
    assert host.submit_operation("SCAN-log", OperationKind.SCAN, (), lambda *_: None, lambda state, _: state)
    host.showProgress()
    window, log = _progress_window(main, qtbot)
    return host, window, log


def test_apply_burst_publishes_the_retained_details_once_per_turn(scene, qtbot):  # noqa: F811
    main, host = scene
    assert host.submit_operation("APPLY-log", OperationKind.APPLY, ("album",), lambda *_: None, lambda state, _: state)
    _, log = _progress_window(main, qtbot)
    changes = QSignalSpy(log.textChanged)

    # Deliver a burst without yielding to the event loop, as when Qt drains
    # queued worker events. The last 200 lines must still survive in order.
    for index in range(210):
        host.bridge.operation_event.emit(OperationStageChanged("APPLY-log", f"Checking file {index}"))

    expected = "\n".join(f"Checking file {index}" for index in range(10, 210))
    assert host.progressLog == expected
    qtbot.waitUntil(lambda: log.property("text") == expected)
    assert changes.count() == 1

    host.bridge.operation_event.emit(OperationStageChanged("APPLY-log", "Verifying final file"))
    qtbot.waitUntil(lambda: log.property("text").endswith("Verifying final file"))
    assert changes.count() == 2


def test_copy_details_flushes_a_pending_update_before_copying(progress, qtbot, qapp):
    if qapp.platformName() != "offscreen":
        pytest.skip("Only use Qt's isolated offscreen clipboard.")

    host, window, log = progress
    copy = window.findChild(QQuickItem, "progressCopyButton")
    host.bridge.operation_event.emit(OperationStageChanged("SCAN-log", "Reading"))
    qtbot.waitUntil(lambda: log.property("text") == "Reading")

    # Invoke the button before Qt gets another turn to update its document.
    host.bridge.operation_event.emit(OperationStageChanged("SCAN-log", "Checking"))
    assert QMetaObject.invokeMethod(copy, "click", Qt.ConnectionType.DirectConnection)
    assert qapp.clipboard().text() == "Reading\nChecking"


def test_reopening_progress_shows_the_latest_hidden_events_immediately(progress, scene):  # noqa: F811
    host, _, log = progress
    host.bridge.operation_event.emit(OperationStageChanged("SCAN-log", "Reading"))
    host.hideProgress()
    host.bridge.operation_event.emit(OperationStageChanged("SCAN-log", "Checking"))
    wait_for_frame(scene[0])
    assert not log.property("text")

    host.showProgress()
    assert log.property("text") == "Reading\nChecking"


@pytest.mark.parametrize("cancel", [False, True])
def test_terminal_details_survive_a_queued_update_and_clear_on_restart(progress, cancel):
    host, window, log = progress
    host.bridge.operation_event.emit(OperationStageChanged("SCAN-log", "Checking"))
    if cancel:
        host.cancelScan()
        host.bridge.cancelled.emit("SCAN-log")
        assert "cancelled" in log.property("text").lower()
    else:
        host.bridge.failed.emit("SCAN-log", OSError("Unreadable folder"))
        assert "Unreadable folder" in log.property("text")

    assert log.property("text") == host.progressLog
    assert host.submit_operation("APPLY-new", OperationKind.APPLY, ("album",), lambda *_: None, lambda state, _: state)
    assert not log.property("text")
    host.bridge.operation_event.emit(OperationStageChanged("APPLY-new", "Writing"))
    wait_for_frame(window)
    assert log.property("text") == "Writing"
