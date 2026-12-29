"""Load the actual QML scene to catch broken imports, bindings and packaging paths."""

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest

from metadata_polisher.application.scanning import ScanLibraryStage
from metadata_polisher.execution.events import OperationProgress
from tests.ui.rendering import wait_for_frame
from tests.ui.test_quick_backend import backend as backend_fixture

backend = pytest.fixture(backend_fixture.__wrapped__)


@pytest.fixture
def scene(backend, qtbot):  # noqa: F811
    from metadata_polisher.ui.quick.application import create_quick_engine

    warnings = []
    engine = create_quick_engine(backend, warnings=warnings)
    window = engine.rootObjects()[0]
    try:
        window.show()
        window.requestActivate()
        assert QTest.qWaitForWindowActive(window, 2000)
        yield window, backend
    finally:
        for child in window.findChildren(QQuickWindow):
            child.hide()

        window.hide()
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not warnings, warnings


def click_item(window, name, offset=None):
    # QML lays out popup children in its next frame after text/focus changes.
    # Let that frame finish before converting an item's position for a click.
    QTest.qWait(50)
    item = window.findChild(QQuickItem, name)
    assert item is not None, name
    point = offset if offset is not None else QPointF(item.width() / 2, item.height() / 2)
    # Only detached popups need a different window. Asking PySide to walk
    # back to the root can create a circular ownership chain in the wrappers.
    target = window if window.contentItem().isAncestorOf(item) else item.window()
    assert target is not None, name
    QTest.mouseClick(target, Qt.MouseButton.LeftButton, pos=item.mapToScene(point).toPoint())


def click_table_cell(window, name, stable_id, column, *, inclusion=False):
    """Hit the rendered delegate, independent of native checkbox/font metrics."""
    QTest.qWait(50)
    table = window.findChild(QQuickItem, name)
    assert table is not None

    def descendants(item):
        for child in item.childItems():
            yield child
            yield from descendants(child)

    # Keep the wrappers alive until scene teardown. Some delegates have only a
    # visual parent; releasing newly created Python wrappers during traversal
    # can destroy those QML-owned items in PySide.
    items = list(descendants(table))
    window._table_items = getattr(window, "_table_items", []) + items
    cell = next(item for item in items
                if item.property("stableId") == stable_id and item.property("column") == column)
    target = cell

    if inclusion:
        # Qt's Windows checkbox is shorter than Fusion's control. A coordinate
        # near the cell's bottom can select its row without hitting the checkbox.
        target = next(item for item in items
                      if item.parentItem() == cell
                      if "CheckBox" in item.metaObject().className() and item.isVisible())

    point = target.mapToScene(QPointF(target.width() / 2, target.height() / 2)).toPoint()
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=point)


def open_review(window, interface):
    interface.openReview()
    review = window.findChild(QQuickWindow, "metadataReviewWindow")
    assert review is not None
    review.requestActivate()
    assert QTest.qWaitForWindowActive(review, 2000)
    return review


def test_secondary_windows_are_created_on_demand_and_settings_is_reused(scene, qtbot):
    main, interface = scene
    optional = {
        "settingsWindow", "helpWindow", "diagnosticsWindow", "matchExplanationWindow",
        "quickCandidateWindow", "quickMatchExplanationWindow", "quickMusicBrainzContactWindow",
        "quickSearchWindow", "quickMappingWindow",
    }

    def created():
        return {child.objectName() for child in main.findChildren(QQuickWindow)} & optional

    assert not created()
    assert interface.settingsUi.open()
    assert created() == {"settingsWindow"}
    settings = main.findChild(QQuickWindow, "settingsWindow")
    qtbot.waitUntil(settings.isVisible)
    assert settings.property("transientParent") is main
    interface.settingsUi.reject()
    qtbot.waitUntil(lambda: not settings.isVisible())

    assert interface.settingsUi.open()
    qtbot.waitUntil(settings.isVisible)
    assert main.findChildren(QQuickWindow, "settingsWindow") == [settings]
    interface.settingsUi.reject()


def test_windows_header_keeps_the_system_buttons_clear_of_library_commands(scene, qtbot):
    window, _interface = scene
    flags = Qt.WindowType
    style_hints = QGuiApplication.styleHints()
    contrast = style_hints.accessibility().contrastPreference()
    if QGuiApplication.platformName() != "windows" or contrast == Qt.ContrastPreference.HighContrast:
        assert not window.flags() & flags.ExpandedClientAreaHint
        return

    for name in ("quickWindow", "metadataReviewWindow", "applySummaryWindow", "operationProgressWindow"):
        target = window if name == "quickWindow" else window.findChild(QQuickWindow, name)
        assert target.title()
        assert target.flags() & flags.ExpandedClientAreaHint
        assert not target.flags() & flags.FramelessWindowHint
        assert not target.flags() & flags.WindowTitleHint
        for button in (flags.WindowMinimizeButtonHint, flags.WindowMaximizeButtonHint, flags.WindowCloseButtonHint):
            assert target.flags() & button

    window.resize(window.minimumWidth(), window.minimumHeight())
    wait_for_frame(window)
    assert window.size() == window.minimumSize()
    assert window.property("topPadding") == 0
    actions = window.findChild(QQuickItem, "groupToolsButton")
    path = window.findChild(QQuickItem, "folderPath")
    assert path.width() >= 80
    assert actions.mapToScene(QPointF(actions.width(), 0)).x() <= window.width() - 138
    click_item(window, "folderPath")
    assert path.hasActiveFocus()
    window.showMaximized()
    qtbot.waitUntil(lambda: window.windowState() == Qt.WindowState.WindowMaximized)
    window.showNormal()
    qtbot.waitUntil(lambda: window.windowState() == Qt.WindowState.WindowNoState)
    wait_for_frame(window)
    assert actions.mapToScene(QPointF(actions.width(), 0)).x() <= window.width() - 138


def test_windows_header_exposes_drag_regions_without_intercepting_controls(scene, qapp, qtbot):
    window, interface = scene
    if qapp.platformName() != "windows" or not window.property("integratedTitleBar"):
        pytest.skip("Requires the integrated Windows caption.")

    import ctypes
    from ctypes import wintypes

    # Query the same native hit test Windows uses before starting a drag.
    # Injecting a QTest mouse event would bypass it and only test the QML scene.
    user32 = ctypes.WinDLL("user32")
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    wm_nchittest, client, caption = 0x0084, 1, 2

    def hit_test(target, position):
        scale = target.devicePixelRatio()
        point = wintypes.POINT(round(position.x() * scale), round(position.y() * scale))
        handle = int(target.winId())
        assert user32.ClientToScreen(handle, ctypes.byref(point))
        packed = (point.x & 0xFFFF) | ((point.y & 0xFFFF) << 16)
        return user32.SendMessageW(handle, wm_nchittest, 0, packed)

    wait_for_frame(window)
    logo = next(item for item in window.findChildren(QQuickItem, "appLogo")
                if window.contentItem().isAncestorOf(item))
    for fraction in (0.3, 0.8):
        assert hit_test(window, logo.mapToScene(QPointF(logo.width() / 2, logo.height() * fraction))) == caption

    assert hit_test(window, QPointF(60, 4)) == 12  # HTTOP keeps the native resize grip.
    # Spare space below the native caption buttons is part of the taller bar.
    assert hit_test(window, QPointF(window.width() - 58, 46)) == caption
    assert hit_test(window, QPointF(window.width() - 58, 18)) != caption
    assert hit_test(window, QPointF(52, 79)) == client
    # The left edge of Minimise must remain usable even if Qt is scaled
    # independently of Windows. The three buttons are each 1.5 captions wide.
    dpi = user32.GetDpiForWindow(int(window.winId()))
    native_height = sum(user32.GetSystemMetricsForDpi(metric, dpi) for metric in (4, 32, 92))
    buttons = 3 * int(1.5 * native_height)
    left = window.width() - buttons / window.devicePixelRatio()
    assert hit_test(window, QPointF(left + 4, 18)) != caption
    actions = window.findChild(QQuickItem, "groupToolsButton")
    assert actions.mapToScene(QPointF(actions.width(), 0)).x() <= left
    for name in ("folderPath", "browseButton", "scanButton", "groupToolsButton"):
        item = window.findChild(QQuickItem, name)
        assert hit_test(window, item.mapToScene(QPointF(item.width() / 2, item.height() / 2))) == client

    field = window.findChild(QQuickItem, "folderPath")
    field.setProperty("text", "A long folder name for mouse selection")
    start = field.mapToScene(QPointF(40, field.height() / 2)).toPoint()
    end = start + QPoint(56, 0)
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(window, end)
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=end)
    assert field.hasActiveFocus() and field.property("selectedText")

    window.showMaximized()
    qtbot.waitUntil(lambda: window.windowState() == Qt.WindowState.WindowMaximized)
    wait_for_frame(window)
    assert hit_test(window, logo.mapToScene(QPointF(logo.width() / 2, logo.height() / 2))) == caption

    interface.showProgress()
    dialog = window.findChild(QQuickWindow, "operationProgressWindow")
    qtbot.waitUntil(dialog.isExposed)
    wait_for_frame(dialog)
    assert hit_test(dialog, QPointF(60, dialog.property("topPadding") / 2)) == caption


def test_qml_window_loads_and_keyboard_edits_the_selected_file(scene, qtbot):
    window, interface = scene
    interface.selectFile("first", False)
    review = open_review(window, interface)
    click_item(review, "reviewTable", QPointF(50, 48))
    QTest.keyClick(review, Qt.Key.Key_F2)
    qtbot.waitUntil(lambda: interface.editing)
    editor = window.findChild(QQuickWindow, "manualEditWindow")
    editor.requestActivate()
    assert QTest.qWaitForWindowActive(editor, 2000)
    qtbot.waitUntil(lambda: editor.activeFocusItem() is not None)
    QTest.keyClick(editor, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not interface.editing)
    window.resize(960, 650)
    qtbot.wait(100)
    assert window.width() == 960


def test_real_delegate_clicks_keep_highlighting_separate_from_inclusion(scene, qtbot):
    window, interface = scene
    click_table_cell(window, "fileTable", "first", 2)
    assert interface.selectedFileIds == ["first"]
    assert interface.includedFileIds == []
    click_table_cell(window, "fileTable", "first", 0, inclusion=True)
    assert interface.includedFileIds == ["first"]
    click_table_cell(window, "fileTable", "second", 2)
    assert interface.selectedFileIds == ["second"]
    assert interface.includedFileIds == ["first"]

    review = open_review(window, interface)
    click_item(review, "reviewTable", QPointF(50, 48))
    QTest.keyClick(review, Qt.Key.Key_F2)
    qtbot.waitUntil(lambda: interface.editing)
    editor = window.findChild(QQuickWindow, "manualEditWindow")
    editor.requestActivate()
    assert QTest.qWaitForWindowActive(editor, 2000)
    qtbot.waitUntil(lambda: editor.activeFocusItem().objectName() == "manualEditValue")
    QTest.keyClick(editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(editor, Qt.Key.Key_Z)
    assert editor.findChild(QQuickItem, "manualEditValue").property("text") == "z"
    click_item(editor, "saveEditButton")
    assert not interface.editError, interface.editError
    qtbot.waitUntil(lambda: not interface.editing)
    assert interface.review.index(0, 4).data() == "z"
    assert interface.selectedFileIds == ["second"]
    assert interface.includedFileIds == ["first"]


def test_file_keyboard_navigation_and_undo_route_to_stable_targets(scene, qtbot):
    window, interface = scene
    interface.selectField("title")
    click_table_cell(window, "fileTable", "first", 2)
    QTest.keyClick(window, Qt.Key.Key_Down)
    assert interface.selectedFileIds == ["second"]
    QTest.keyClick(window, Qt.Key.Key_Space)
    assert interface.includedFileIds == ["second"]
    QTest.keyClick(window, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert interface.selectedFileIds == ["first", "second"]
    interface.reviewAction("clear")
    assert interface.review.index(0, 4).data() == "Empty"
    review = open_review(window, interface)
    QTest.keyClick(review, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: interface.review.index(0, 4).data() == "Mixed values")
    assert interface.includedFileIds == ["second"]


def test_long_values_stay_bounded_and_cancel_keeps_close_pending(scene, qtbot):
    window, interface = scene
    window.resize(960, 650)
    interface.selectFile("first", False)
    interface.selectField("title")
    review = open_review(window, interface)
    assert interface.beginEdit()
    assert interface.commitEdit("<b>Literal metadata</b> " + "Long text " * 1000)
    qtbot.wait(100)
    click_item(review, "fieldDetailsButton")
    details = review.findChild(QQuickItem, "fieldDetails")
    assert "<b>Literal metadata</b>" in details.property("text")
    assert window.width() == 960 and window.height() == 650
    assert review.findChild(QQuickItem, "fieldDetailsScroll").height() <= 100

    window.requestActivate()
    assert QTest.qWaitForWindowActive(window, 2000)
    window.close()
    dialog = window.findChild(QQuickWindow, "discardDialog")
    assert dialog is not None and dialog.isVisible()
    dialog.requestActivate()
    assert QTest.qWaitForWindowActive(dialog, 2000)
    qtbot.waitUntil(lambda: dialog.activeFocusItem() is not None
                   and dialog.activeFocusItem().objectName() == "cancelDiscardButton")
    click_item(dialog, "cancelDiscardButton")
    qtbot.waitUntil(lambda: not dialog.isVisible())
    assert window.isVisible()
    assert interface.hasPendingWork


def test_scan_uses_one_progress_bar_and_shows_details_only_on_request(scene, qtbot, tmp_path):
    window, interface = scene
    path = window.findChild(QQuickItem, "folderPath")
    original = interface.rootPath
    path.setProperty("text", str(tmp_path))
    click_item(window, "scanButton")
    assert interface.busy
    assert path.property("text") == str(tmp_path)
    assert window.findChild(QQuickItem, "loadedLibraryLabel").isVisible()
    operation_id = interface.session_state.active_operation.operation_id
    dialog = window.findChild(QQuickWindow, "operationProgressWindow")
    assert not dialog.isVisible()
    bar = window.findChild(QQuickItem, "inlineProgress")
    assert bar.isVisible() and bar.property("indeterminate")
    interface.bridge.operation_event.emit(OperationProgress(operation_id, ScanLibraryStage.SCANNING_FILES, 361, 664))
    qtbot.waitUntil(lambda: not bar.property("indeterminate"))
    assert bar.property("position") == pytest.approx(361 / 664)
    assert window.findChild(QQuickItem, "inlineProgressCount").property("text") == "361 / 664 files"
    assert not window.findChild(QQuickItem, "applySelectedButton").isVisible()

    click_item(window, "operationStageButton")
    qtbot.waitUntil(dialog.isExposed)
    wait_for_frame(dialog)
    stage = dialog.findChild(QQuickItem, "progressStage")
    if dialog.property("integratedTitleBar"):
        assert stage.mapToScene(QPointF()).y() >= dialog.safeAreaMargins().top()

    details = dialog.findChild(QQuickItem, "detailsProgress")
    assert details.isVisible() and not bar.isVisible()
    assert details.property("position") == pytest.approx(361 / 664)
    assert dialog.findChild(QQuickItem, "progressLog").property("text") == interface.progressLog
    dialog.close()
    qtbot.waitUntil(bar.isVisible)
    assert interface.busy and not interface.cancelling
    click_item(window, "cancelButton")
    assert interface.executor.pending[0][0].is_cancel_requested()
    interface.executor.run_next()
    qtbot.waitUntil(lambda: not interface.busy)
    assert path.property("text") == original
    assert not window.findChild(QQuickItem, "loadedLibraryLabel").isVisible()
    assert dialog.isVisible() and not bar.isVisible()
    assert interface.progressStage == "Cancelled"


def test_close_during_scan_requests_cancellation_and_retains_terminal_details(scene, qtbot, tmp_path):
    window, interface = scene
    assert interface.scan(str(tmp_path), False)
    window.close()
    assert window.isVisible()
    assert interface.busy
    assert interface.executor.pending[0][0].is_cancel_requested()
    interface.executor.run_next()
    qtbot.waitUntil(lambda: not interface.busy)
    assert window.isVisible()
    progress = window.findChild(QQuickWindow, "operationProgressWindow")
    assert progress is not None and progress.isVisible()


def test_minimised_scan_details_return_progress_to_the_library_and_restore_on_failure(scene, qtbot, tmp_path):
    window, interface = scene
    assert interface.scan(str(tmp_path), False)
    dialog = window.findChild(QQuickWindow, "operationProgressWindow")
    bar = window.findChild(QQuickItem, "inlineProgress")
    click_item(window, "operationStageButton")
    qtbot.waitUntil(dialog.isExposed)
    dialog.showMinimized()
    qtbot.waitUntil(lambda: dialog.windowState() == Qt.WindowState.WindowMinimized)
    assert bar.isVisible()

    click_item(window, "operationStageButton")
    qtbot.waitUntil(lambda: dialog.windowState() == Qt.WindowState.WindowNoState)
    assert not bar.isVisible()
    dialog.showMinimized()
    qtbot.waitUntil(lambda: dialog.windowState() == Qt.WindowState.WindowMinimized)
    handle, _, _ = interface.executor.pending.pop(0)
    handle.future.set_exception(OSError("Synthetic scan failure"))
    qtbot.waitUntil(lambda: not interface.busy)
    assert dialog.isVisible() and dialog.windowState() == Qt.WindowState.WindowNoState
    assert "Synthetic scan failure" in dialog.findChild(QQuickItem, "progressLog").property("text")


def test_empty_review_hint_is_inside_the_visible_table(scene, qtbot):
    window, interface = scene
    review = open_review(window, interface)
    interface.clearSelection()
    qtbot.wait(80)
    table = review.findChild(QQuickItem, "reviewTable")
    hint = next(item for item in table.findChildren(QQuickItem)
                if item.property("text") == "Select one or more files to inspect their metadata.")
    top_left = hint.mapToItem(table, QPointF(0, 0))
    assert top_left.x() >= 0
    assert top_left.y() >= 30
    assert top_left.x() + hint.width() <= table.width()
    assert top_left.y() + hint.height() <= table.height()
