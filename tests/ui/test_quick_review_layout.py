"""The review work area stays useful without authorising any disk writes."""

from dataclasses import replace

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest

from tests.ui.test_quick_window import backend, click_item, open_review, scene  # noqa: F401


def item(window, name):
    result = window.findChild(QQuickItem, name)
    assert result is not None, name
    return result


def inside(window, control):
    origin = control.mapToScene(QPointF())
    assert origin.x() >= 0 and origin.y() >= 0
    assert origin.x() + control.width() <= window.width() + 1
    assert origin.y() + control.height() <= window.height() + 1


@pytest.fixture
def matching_filename_scene(scene):  # noqa: F811
    # A file already named by the saved template starts with no rename suggestion.
    window, interface = scene
    state = interface.session_state
    group, = state.groups
    first, second = group.group.files
    first = replace(first, path=first.path.with_name("01. First title.flac"))
    interface.set_state(replace(state, groups=(replace(group, group=replace(group.group, files=(first, second))),)))
    return window, interface


def test_closed_review_defers_filename_checks_until_open(scene, monkeypatch):  # noqa: F811
    from metadata_polisher.ui.quick import backend as quick_backend

    window, interface = scene
    original = quick_backend.scoped_filename_previews
    checked = []

    def preview(state, file_ids, included, settings):
        checked.append(file_ids)
        return original(state, file_ids, included, settings)

    monkeypatch.setattr(quick_backend, "scoped_filename_previews", preview)
    interface.selectFile("first", False)
    interface.selectFile("second", False)
    assert not checked
    review = open_review(window, interface)
    assert checked == [frozenset({"second"})]
    assert item(review, "filenameDetails").isVisible() == interface.hasFilenameSuggestion


def test_collapsed_sections_give_metadata_the_main_work_area(matching_filename_scene, qtbot):
    window, interface = matching_filename_scene
    interface.selectFile("first", False)
    review = open_review(window, interface)
    review.resize(1080, 760)
    qtbot.wait(80)

    assert item(review, "reviewTable").height() >= review.height() / 2
    assert not item(review, "filenameDetails").isVisible()
    assert not item(review, "reviewDiagnostics").isVisible()
    assert item(review, "reviewFileProgress").property("text") == "1 of 2"
    assert not item(review, "acceptSafeAdditionsButton").isVisible()
    assert not item(review, "useProposedButton").isVisible()
    assert not interface.executor.pending


def test_table_receives_extra_height_and_footer_remains_fixed(scene, qtbot):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    review = open_review(window, interface)
    review.resize(960, 650)
    qtbot.wait(80)
    previous_height = item(review, "reviewTable").height()
    review.resize(960, 850)
    qtbot.wait(80)

    assert item(review, "reviewTable").height() >= previous_height + 190
    inside(review, item(review, "reviewApplyButton"))
    # Qt buttons escape a literal ampersand so it is not consumed as a mnemonic.
    assert item(review, "reviewApplyButton").property("text").replace("&&", "&") == "Review & Apply…"
    assert not item(review, "reviewApplyButton").isEnabled()


def test_large_text_actions_do_not_slide_under_the_vertical_scrollbar(scene, qtbot):  # noqa: F811
    from metadata_polisher.domain.metadata import MetadataField
    from tests.unit.session.test_review_editing import make_selected_session, proposal

    window, interface = scene
    state = make_selected_session((proposal(MetadataField.TITLE, "Another title"),))
    interface.set_state(state)
    interface.selectFile(state.groups[0].group.files[0].file_id, False)
    review = open_review(window, interface)
    review.setProperty("font", QFont("Segoe UI", 14))
    review.resize(600, 360)
    qtbot.wait(80)
    body = item(review, "reviewScrollArea")
    safe = item(review, "acceptSafeAdditionsButton")
    edge = safe.mapToItem(body, QPointF(safe.width(), 0)).x()

    assert safe.isVisible()
    assert item(review, "useProposedButton").isVisible()
    assert edge <= body.width() - body.property("effectiveScrollBarWidth") + 1


def test_expanding_details_does_not_change_review_or_write_membership(matching_filename_scene, qtbot):
    window, interface = matching_filename_scene
    interface.selectFile("first", False)
    interface.selectField("title")
    interface.set_status(interface.scanSummary)
    review = open_review(window, interface)
    snapshot = interface.session_state
    click_item(review, "filenameSectionButton")
    assert item(review, "filenameDetails").isVisible()
    assert not item(review, "applyRenameButton").isEnabled()
    click_item(review, "scanDetailsButton")
    assert item(review, "reviewDiagnostics").isVisible()
    click_item(review, "fieldDetailsButton")

    assert item(review, "fieldDetailsButton").property("text") == "Hide full values"
    assert interface.session_state is snapshot
    assert interface.includedFileIds == []
    assert not interface.executor.pending


def test_compact_review_reveals_scan_details_when_requested_from_fixed_footer(scene, qtbot):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    review = open_review(window, interface)
    review.resize(600, 360)
    click_item(review, "scanDetailsButton")
    diagnostics = item(review, "reviewDiagnostics")
    body = item(review, "reviewScrollArea")
    assert diagnostics.isVisible()
    # Visibility changes synchronously. Wait until the newly included panel
    # has a real layout rectangle and both edges are inside the viewport.
    qtbot.waitUntil(lambda: diagnostics.width() > 0 and diagnostics.mapToItem(body, QPointF()).y() >= -1
                    and diagnostics.mapToItem(body, QPointF(0, diagnostics.height())).y() <= body.height() + 1)
    assert not interface.executor.pending


def test_footer_opens_final_review_without_submitting_a_write(scene, qtbot):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    interface.selectField("title")
    review = open_review(window, interface)
    assert interface.beginEdit()
    assert interface.commitEdit("Reviewed title")
    click_item(review, "includeReviewScopeButton")

    assert interface.includedFileIds == ["first"]
    assert item(review, "reviewApplyButton").isEnabled()
    assert not interface.executor.pending
    click_item(review, "reviewApplyButton")

    assert interface.applyUi.summaryVisible
    assert not interface.executor.pending
    interface.applyUi.cancelApply()
    assert interface.canUndo
    assert interface.includedFileIds == ["first"]


def test_single_file_checks_follow_navigation_undo_and_inclusion_independently(scene, qtbot):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    review = open_review(window, interface)
    review.resize(1080, 760)
    qtbot.waitUntil(lambda: item(review, "applyRenameButton").isVisible())
    rename = item(review, "applyRenameButton")
    include = item(review, "includeReviewScopeButton")

    assert not rename.property("checked") and not include.property("checked")
    click_item(review, "applyRenameButton")
    assert interface.renameRequested and rename.property("checked")
    assert not interface.includedFileIds
    click_item(review, "includeReviewScopeButton")
    assert interface.includedFileIds == ["first"] and include.property("checked")
    click_item(review, "nextReviewFileButton")
    assert interface.selectedFileIds == ["second"]
    assert not rename.property("checked") and not include.property("checked")
    click_item(review, "previousReviewFileButton")
    assert rename.property("checked") and include.property("checked")

    click_item(review, "applyRenameButton")
    assert not interface.renameRequested and not rename.property("checked")
    click_item(review, "undoReviewButton")
    assert interface.renameRequested and rename.property("checked")
    click_item(review, "includeReviewScopeButton")
    assert not interface.includedFileIds and not include.property("checked")
    assert not interface.executor.pending

    click_item(review, "returnToLibraryButton")
    qtbot.waitUntil(lambda: not review.isVisible())
    assert interface.renameRequested


@pytest.mark.parametrize("in_review", [True, False])
@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_apply_shortcut_belongs_to_the_focused_window(scene, qtbot, in_review, key):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    interface.selectField("title")
    assert interface.beginEdit() and interface.commitEdit("Reviewed title")
    review = open_review(window, interface)
    click_item(review, "includeReviewScopeButton")
    target = review if in_review else window
    target.requestActivate()
    qtbot.waitUntil(lambda: QGuiApplication.focusWindow() is target)
    QTest.keyClick(target, key, Qt.KeyboardModifier.ControlModifier)
    summary = window.findChild(QQuickWindow, "applySummaryWindow")
    qtbot.waitUntil(summary.isVisible, timeout=1500)
    qtbot.waitUntil(lambda: summary.activeFocusItem() is item(summary, "cancelApplyButton"), timeout=1500)
    QTest.keyClick(summary, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not summary.isVisible())
    assert review.isVisible() and interface.includedFileIds == ["first"]
    assert not interface.executor.pending


def test_empty_review_reclaims_proposed_space_until_a_suggestion_arrives(scene, qtbot):  # noqa: F811
    from metadata_polisher.domain.metadata import MetadataField
    from tests.ui.test_quick_table_interaction import visual_items
    from tests.unit.session.test_review_editing import make_selected_session, proposal

    window, interface = scene
    interface.selectFile("first", False)
    review = open_review(window, interface)
    table = item(review, "reviewTable")

    def proposed_visible():
        controls = list(visual_items(table))
        review._review_items = controls
        return any(control.property("stableId") == "title" and control.property("column") == 3
                   and control.isVisible() and control.width() > 0 for control in controls)

    qtbot.wait(80)
    assert not proposed_visible()
    state = make_selected_session((proposal(MetadataField.TITLE, "Another title"),))
    interface.set_state(state)
    interface.selectFile(state.groups[0].group.files[0].file_id, False)
    qtbot.waitUntil(proposed_visible)


def test_apply_actions_agree_and_confirmation_exposes_first_change_on_open(scene, qtbot):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    interface.selectField("title")
    interface.reviewAction("keep_existing")
    interface.setIncluded("first", True)
    review = open_review(window, interface)
    assert not item(review, "reviewApplyButton").isEnabled()
    assert not item(window, "applySelectedButton").isEnabled()
    assert interface.beginEdit()
    assert interface.commitEdit("New title")
    assert item(review, "reviewApplyButton").isEnabled()
    assert item(window, "applySelectedButton").isEnabled()
    click_item(review, "reviewApplyButton")
    summary = window.findChild(QQuickWindow, "applySummaryWindow")
    qtbot.waitUntil(summary.isVisible)
    assert "First title → New title" in item(summary, "applySummaryFilesTable").property("details")
    assert not interface.executor.pending


def test_new_rename_suggestions_and_scan_warnings_open_their_details(matching_filename_scene, qtbot):
    from metadata_polisher.domain.errors import Issue, MediaErrorCode

    window, interface = matching_filename_scene
    interface.selectFile("first", False)
    interface.selectField("title")
    review = open_review(window, interface)
    assert not item(review, "filenameDetails").isVisible()
    assert interface.beginEdit()
    assert interface.commitEdit("Reviewed title")
    qtbot.wait(50)
    assert item(review, "filenameDetails").isVisible()

    warning = Issue(MediaErrorCode.TAG_READ_FAILED, "One file needs attention", "Full diagnostic")
    interface.set_state(replace(interface.session_state, scan_issues=(warning,)))
    qtbot.wait(50)
    assert item(review, "reviewDiagnostics").isVisible()
    assert "Full diagnostic" in item(review, "reviewMessageLabel").property("text")
    inside(review, item(review, "reviewApplyButton"))


def test_failed_filename_preview_keeps_its_validation_visible(scene, qtbot):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    interface.selectField("title")
    review = open_review(window, interface)
    assert interface.beginEdit()
    assert interface.commitEdit("Reviewed title")
    qtbot.wait(40)
    interface.reviewAction("clear")
    qtbot.wait(40)

    # A missing required template value removes the preview. It must expose
    # the reason instead of looking like an ordinary file with no suggestion.
    assert not interface.hasFilenameSuggestion
    assert "needs attention" in interface.filenameSummary
    assert item(review, "filenameDetails").isVisible()
    assert "Warning:" in interface.renameValidation


def test_failed_scan_exposes_diagnostics_and_preserves_review(scene, qtbot, tmp_path):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    review = open_review(window, interface)
    groups = interface.session_state.groups
    assert interface.scan(str(tmp_path), False)
    operation = interface.session_state.active_operation
    interface._on_failed(operation.operation_id, RuntimeError("Synthetic scan failure"))
    qtbot.wait(50)

    assert interface.session_state.groups == groups
    assert item(review, "reviewDiagnostics").isVisible()
    assert "Synthetic scan failure" in item(review, "reviewMessageLabel").property("text")
    inside(review, item(review, "reviewApplyButton"))


@pytest.mark.parametrize("size", [(600, 360), (800, 480), (960, 650)])
def test_actions_remain_available_in_small_windows(scene, qtbot, size):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    review = open_review(window, interface)
    review.resize(*size)
    qtbot.wait(80)

    for name in ("reviewScopeCombo", "previousReviewFileButton", "nextReviewFileButton",
                 "includeReviewScopeButton", "reviewApplyButton"):
        inside(review, item(review, name))

    assert item(review, "reviewScrollArea").height() >= item(review, "reviewTable").property("minimumTableHeight")
    assert not item(review, "keepExistingButton").isEnabled()
    assert not item(review, "useProposedButton").isEnabled()
    assert not item(review, "manualValueButton").isEnabled()
