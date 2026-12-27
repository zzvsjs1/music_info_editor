"""Keep desktop action targets and form selectors readable across windows."""

from dataclasses import replace

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QGuiApplication
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest

from tests.ui.rendering import wait_for_frame, window_image_scale
from tests.ui.test_quick_table_interaction import visual_items
from tests.ui.test_quick_window import backend, click_table_cell, open_review, scene  # noqa: F401


def control(window, name):
    result = window.findChild(QQuickItem, name)
    assert result is not None, name
    return result


@pytest.fixture
def standard_contrast():
    hints = QGuiApplication.styleHints()
    if hints.accessibility().contrastPreference() == Qt.ContrastPreference.HighContrast:
        pytest.skip("Contrast themes require an explicit outline.")


@pytest.mark.parametrize("table_name", ["fileTable", "reviewTable"])
def test_table_focus_marks_only_the_header_for_keyboard_input(scene, table_name, standard_contrast):  # noqa: F811
    main, interface = scene
    interface.selectFile("first", False)
    window = open_review(main, interface) if table_name == "reviewTable" else main
    table = control(window, table_name)

    def header_colours():
        wait_for_frame(window)
        image = window.grabWindow()
        sx, sy = window_image_scale(window, image)
        point = table.mapToScene(QPointF(0, 0))
        x, y = round(point.x() * sx), round(point.y() * sy)
        # Keep keyboard focus visible without framing the empty workspace.
        assert image.pixelColor(x, y + round(9 * sy)) == image.pixelColor(x + round(4 * sx), y + round(9 * sy))
        x += round(4 * sx)
        y += round((table.property("headerHeight") - 1) * sy)
        return image.pixelColor(x, y), image.pixelColor(x, y - round(4 * sy))

    wait_for_frame(window)
    table.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    assert table.property("visualFocus")
    edge, inside = header_colours()
    assert edge != inside
    if table_name == "reviewTable":
        click_table_cell(window, table_name, "artists", 0)
        assert interface.selectedFields == ["artists"]
    else:
        click_table_cell(window, table_name, "second", 2)
        assert interface.selectedFileIds == ["second"]

    assert table.hasActiveFocus()
    edge, inside = header_colours()
    assert edge == inside
    assert not interface.includedFileIds
    QTest.keyClick(window, Qt.Key.Key_Up)
    edge, inside = header_colours()
    assert edge != inside


def test_secondary_actions_have_a_borderless_fill_and_retain_a_keyboard_ring(scene, standard_contrast):  # noqa: F811
    window, _ = scene

    button = control(window, "openReviewButton")
    control(window, "folderPath").forceActiveFocus()

    def sample():
        wait_for_frame(window)
        image = window.grabWindow()
        sx, sy = window_image_scale(window, image)
        top = button.mapToScene(QPointF(button.width() / 2, 0))
        x, y = round(top.x() * sx), round(top.y() * sy)
        return tuple(image.pixelColor(x, y + round(delta * sy)) for delta in (-4, 0, 5))

    surface, edge, fill = sample()
    assert surface != fill
    assert edge == fill
    button.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    _, edge, fill = sample()
    assert edge != fill


def test_hover_tints_the_whole_file_row_without_changing_selection(scene, qtbot, standard_contrast):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    table = control(window, "fileTable")
    wait_for_frame(window)
    items = list(visual_items(table))
    window._table_items = items
    cells = {it.property("column"): it for it in items if it.isVisible() and it.property("stableId") == "second"}
    title = cells[5]
    name = cells[2]
    QTest.mouseMove(window, table.mapToScene(QPointF(15, 10)).toPoint())
    base = title.property("color")
    QTest.mouseMove(window, title.mapToScene(QPointF(20, 15)).toPoint())
    qtbot.waitUntil(lambda: title.property("color") != base, timeout=1000)
    assert title.property("color") == name.property("color")
    assert interface.selectedFileIds == ["first"]
    assert not interface.includedFileIds


def test_selected_field_keeps_each_edited_tag_distinct_from_its_row(scene, standard_contrast):  # noqa: F811
    main, interface = scene
    interface.selectFile("first", False)
    interface.selectField("artists")
    assert interface.beginEdit() and interface.commitEdit("Mira\nSol")
    window = open_review(main, interface)
    wait_for_frame(window)
    items = list(visual_items(control(window, "reviewTable")))
    window._table_items = items
    cell = next(it for it in items if it.property("stableId") == "artists" and it.property("column") == 4)
    assert cell.property("highlighted")
    chips = [it for it in visual_items(cell) if it.property("text") in ("Mira", "Sol")]
    assert len(chips) == 2
    for chip in chips:
        background = chip.property("background")
        assert background.property("color") != cell.property("color")


def test_status_chevron_is_legible_and_centred_in_its_hit_target(scene):  # noqa: F811
    window, _ = scene
    wait_for_frame(window)
    image = window.grabWindow()
    table = control(window, "fileTable")
    items = list(visual_items(table))
    window._table_items = items
    action = next(it for it in items if it.objectName() == "reviewFileAction" and it.isVisible())
    assert action.width() >= 32
    assert_centred_arrow(window, image, action, minimum_width=6, minimum_height=10)


@pytest.mark.parametrize("point_size", [9, 14])
def test_main_and_review_selectors_share_action_height_and_text_clearance(scene, qtbot, point_size):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    review = open_review(window, interface)
    font = QFont("Segoe UI", point_size)
    window.setProperty("font", font)
    review.setProperty("font", font)
    qtbot.wait(80)
    language = control(window, "languageCombo")
    scope = control(review, "reviewScopeCombo")
    button = control(review, "nextReviewFileButton")

    assert scope.height() >= 36
    assert scope.height() == pytest.approx(language.height(), abs=1)
    assert scope.height() == pytest.approx(button.height(), abs=1)

    for selector in (language, scope):
        text = selector.property("displayText")
        content = selector.property("contentItem")
        metrics = QFontMetricsF(selector.property("font"))
        assert content.width() >= metrics.horizontalAdvance(text), text
        assert selector.height() >= metrics.height() + 12


def test_review_navigation_paints_legible_centred_arrows(scene):  # noqa: F811
    window, interface = scene
    review = open_review(window, interface)
    for file_id, name in (("first", "nextReviewFileButton"), ("second", "previousReviewFileButton")):
        # The native render thread may still be showing the previous disabled state.
        interface.selectFile(file_id, False)
        wait_for_frame(review)

        button = control(review, name)
        assert button.isVisible() and button.isEnabled()
        assert_centred_arrow(review, review.grabWindow(), button, minimum_width=6, minimum_height=11)


def assert_centred_arrow(window, image, button, *, minimum_width, minimum_height):
    name = button.objectName()
    sx, sy = window_image_scale(window, image)
    centre = button.mapToScene(QPointF(button.width() / 2, button.height() / 2))
    cx, cy = round(centre.x() * sx), round(centre.y() * sy)

    # Measure the actual mark, excluding the button's border and focus ring.
    dx, dy = round(14 * sx), round(13 * sy)
    base = image.pixelColor(cx - dx, cy).lightness()
    ink = [(x, y) for x in range(-dx, dx) for y in range(-dy, dy)
           if abs(image.pixelColor(cx + x, cy + y).lightness() - base) > 60]
    assert ink, name
    for axis, scale, minimum in ((0, sx, minimum_width), (1, sy, minimum_height)):
        positions = [pixel[axis] for pixel in ink]
        assert (max(positions) - min(positions) + 1) / scale >= minimum, name
        assert abs(max(positions) + min(positions) + 1) / (2 * scale) <= 2, name


def test_review_action_targets_and_gaps_are_not_compressed(scene, qtbot):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    interface.selectField("title")
    review = open_review(window, interface)
    qtbot.wait(80)
    names = ("keepExistingButton", "useProposedButton", "manualValueButton", "moreFieldActionsButton",
             "undoReviewButton", "fieldDetailsButton")
    assert not control(review, "useProposedButton").isVisible()
    actions = [action for name in names if (action := control(review, name)).isVisible()]
    assert len(actions) == len(names) - 1

    for action in actions:
        assert action.height() >= 36, action.objectName()
        assert action.property("leftPadding") >= 12
        assert action.property("rightPadding") >= 12

    for previous, following in zip(actions, actions[1:], strict=False):
        right = previous.mapToScene(QPointF(previous.width(), 0))
        left = following.mapToScene(QPointF())

        if abs(right.y() - left.y()) <= 1:
            assert left.x() - right.x() >= 8


def test_scope_selector_keeps_native_keyboard_behaviour_without_writing(scene, qtbot):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    review = open_review(window, interface)
    scope = control(review, "reviewScopeCombo")
    original = interface.session_state
    scope.forceActiveFocus()
    QTest.keyClick(review, Qt.Key.Key_Space)
    qtbot.wait(50)
    QTest.keyClick(review, Qt.Key.Key_Down)
    QTest.keyClick(review, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: interface.reviewScope == "group")
    assert interface.session_state is original
    assert not interface.executor.pending
    assert not interface.includedFileIds


def test_small_position_editor_keeps_spin_arrows_clear_of_its_scrollbar(scene, qtbot):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    interface.selectField("track")
    assert interface.beginEdit()
    editor = window.findChild(QQuickWindow, "manualEditWindow")
    assert editor is not None
    editor.setProperty("font", QFont("Segoe UI", 14))
    editor.resize(280, 160)
    qtbot.wait(80)
    number = control(editor, "manualEditNumber")
    scroll = number.parentItem()

    while scroll is not None and scroll.property("effectiveScrollBarWidth") is None:
        scroll = scroll.parentItem()

    assert scroll is not None
    gutter = scroll.property("effectiveScrollBarWidth")
    assert gutter > 0
    right = number.mapToScene(QPointF(number.width(), 0)).x()
    scrollbar_left = scroll.mapToScene(QPointF(scroll.width() - gutter, 0)).x()
    assert right <= scrollbar_left
    assert not interface.executor.pending


@pytest.mark.parametrize("point_size", [9, 14])
def test_search_error_preserves_readable_inputs_and_visible_footer_at_minimum_size(scene, qtbot, point_size):  # noqa: F811
    window, interface = scene
    lookup = interface.lookupUi
    assert lookup.beginSearch()
    search = window.findChild(QQuickWindow, "quickSearchWindow")
    assert search is not None
    search.setProperty("font", QFont("Segoe UI", point_size))
    search.resize(440, 230)
    search.requestActivate()
    assert QTest.qWaitForWindowActive(search, 2000)

    # A stale session is a real error path with a valid form draft. It must
    # leave a readable explanation and a reachable way to close the window.
    current = replace(interface.session_state, revision=interface.session_state.revision + 1)
    interface.set_state(current)
    assert not lookup.commitSearch("Edited album", "Artist", 2024)
    assert lookup.searchError
    qtbot.wait(80)

    accept = control(search, "quickSearchAccept")
    assert accept.property("highlighted")
    accept_bottom = accept.mapToScene(QPointF(accept.width(), accept.height()))
    assert accept_bottom.y() <= search.height() - 12
    assert accept_bottom.x() <= search.width() - 12

    for name in ("quickSearchAlbum", "quickSearchArtists", "quickSearchYear"):
        editor = control(search, name)
        metrics = QFontMetricsF(editor.property("font"))
        assert editor.height() >= max(36, metrics.height() + 14) - 1, name

    # Preserve wrappers until scene teardown: QML owns these visual items.
    search._error_items = search.findChildren(QQuickItem)
    error_panel = next(item for item in search._error_items
                       if "ErrorPanel" in item.metaObject().className())
    error_top = error_panel.mapToScene(QPointF())
    error_bottom = error_panel.mapToScene(QPointF(0, error_panel.height()))
    accept_top = accept.mapToScene(QPointF())
    assert error_panel.isVisible()
    assert error_panel.height() >= 60
    assert error_top.y() >= 12
    assert error_bottom.y() + 6 <= accept_top.y()
    assert interface.session_state is current
    assert not interface.executor.pending

    QTest.keyClick(search, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not lookup.searchVisible)
