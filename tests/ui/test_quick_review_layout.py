"""The review work area stays useful without authorising any disk writes."""

from dataclasses import replace

import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, QPersistentModelIndex, QPointF, Qt
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QSignalSpy, QTest

from tests.ui.rendering import wait_for_frame
from tests.ui.test_quick_table_interaction import viewport, visual_items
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


def test_filename_disclosure_follows_file_identity_not_field_or_inclusion(scene):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    review = open_review(window, interface)
    details = item(review, "filenameDetails")
    assert details.isVisible()
    click_item(review, "filenameSectionButton")
    assert not details.isVisible()

    scope_changes = QSignalSpy(interface.scopeFileIdsChanged)
    interface.selectField("artists")
    interface.setIncluded("first", True)
    assert not details.isVisible()
    assert scope_changes.count() == 0

    # Both files have a suggestion and the same selection count. Switching
    # subjects must still restore the default expanded state.
    interface.moveFile(1)
    assert scope_changes.count() == 1
    assert interface.scopeFileIds == ["second"]
    assert details.isVisible()


def test_hidden_diagnostics_and_collapsed_values_do_no_formatting(scene, qtbot, monkeypatch):  # noqa: F811
    from metadata_polisher.ui.models.diff_model import MetadataDiffModel
    from metadata_polisher.ui.quick.diagnostics import QuickDiagnostics

    window, interface = scene
    formatted = []
    summary = QuickDiagnostics.summary
    details = MetadataDiffModel.field_details

    def diagnostic_text(owner):
        formatted.append("diagnostic")
        return summary(owner)

    def field_text(model, fields):
        formatted.append("field")
        return details(model, fields)

    monkeypatch.setattr(QuickDiagnostics, "summary", diagnostic_text)
    monkeypatch.setattr(MetadataDiffModel, "field_details", field_text)
    interface.selectFile("first", False)
    interface.selectField("title")
    review = open_review(window, interface)
    interface.moveFile(1)
    assert not formatted

    click_item(review, "fieldDetailsButton")
    assert "Second title" in item(review, "fieldDetails").property("text")
    assert "field" in formatted and "diagnostic" not in formatted
    interface.closeReview()
    assert window.findChild(QQuickWindow, "diagnosticsWindow") is None
    assert QMetaObject.invokeMethod(item(window, "diagnosticsButton"), "triggered")
    diagnostics = window.findChild(QQuickWindow, "diagnosticsWindow")
    assert diagnostics is not None
    qtbot.waitUntil(lambda: "diagnostic" in formatted)
    diagnostics.close()
    formatted.clear()
    interface.moveFile(-1)
    assert not formatted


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


def test_select_all_defers_batch_projection_until_review_is_read(scene, qtbot, monkeypatch):  # noqa: F811
    from metadata_polisher.ui.models import diff_model

    main, interface = scene
    calls = []
    aggregate = diff_model.aggregate_review_fields

    def count(state, file_ids, fields):
        calls.append(file_ids)
        return aggregate(state, file_ids, fields)

    monkeypatch.setattr(diff_model, "aggregate_review_fields", count)
    interface.selectFile("first", False)
    interface.selectAllFiles()
    wait_for_frame(main)

    assert interface.scopeFileIds == ["first", "second"]
    assert calls == []
    review = open_review(main, interface)
    qtbot.waitUntil(lambda: calls == [("first", "second")])
    assert interface.review.index(0, 4).data() == "Mixed values"
    wait_for_frame(review)
    interface.closeReview()
    qtbot.waitUntil(lambda: not review.isVisible())
    interface.selectFile("first", False)
    title = QPersistentModelIndex(interface.review.index(0, 4))
    assert title.data() == "First title"
    interface.selectAllFiles()
    wait_for_frame(main)

    assert len(calls) == 1
    assert title.isValid() and title.data() == "Mixed values"
    assert len(calls) == 2


def test_reopening_review_keeps_column_order_and_resized_final_value(scene, qtbot):  # noqa: F811
    main, interface = scene
    interface.selectFile("first", False)
    review = open_review(main, interface)
    review.resize(1080, 740)
    table = item(review, "reviewTable")
    view = viewport(table)
    wait_for_frame(review)

    def title_cells():
        controls = list(visual_items(table))
        review._table_items = controls
        cells = [it for it in controls if it.isVisible() and it.width() > 0 and it.property("stableId") == "title"]
        return sorted(cells, key=lambda it: it.mapToItem(table, QPointF()).x())

    def column_order():
        return [it.property("column") for it in title_cells()]

    qtbot.waitUntil(lambda: column_order() == [0, 2, 4, 1])
    assert QMetaObject.invokeMethod(view, "setColumnWidth", Q_ARG(int, 3), Q_ARG(float, 333.0))
    assert QMetaObject.invokeMethod(view, "forceLayout", Qt.ConnectionType.DirectConnection)
    qtbot.waitUntil(lambda: title_cells()[2].width() == 333)
    interface.closeReview()
    qtbot.waitUntil(lambda: not review.isVisible())
    interface.selectFile("second", False)
    open_review(main, interface)
    wait_for_frame(review)
    qtbot.waitUntil(lambda: column_order() == [0, 2, 4, 1], timeout=1500)
    assert title_cells()[2].width() == 333
    assert title_cells()[2].property("display") == "Second title"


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
    assert item(review, "reviewMessageLabel").property("text").strip()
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


def test_scan_lists_each_warning_once_and_defers_hidden_review_text(scene, qtbot, tmp_path):  # noqa: F811
    window, interface = scene
    (tmp_path / "unsupported.opus").touch()
    assert interface.scan(str(tmp_path), False)
    interface.executor.run_next()
    qtbot.waitUntil(lambda: not interface.busy)

    review = window.findChild(QQuickWindow, "metadataReviewWindow")
    assert not review.isVisible()
    assert "1 warning" in interface.status
    assert "unsupported.opus" not in interface.status
    assert "unsupported.opus" not in interface.progressLog
    assert item(window, "statusText").property("text").startswith("Unsupported files:")
    assert item(window, "statusText").property("text").count("unsupported.opus") == 1
    assert item(review, "reviewMessageLabel").property("text") == ""

    open_review(window, interface)
    label = item(review, "reviewMessageLabel")
    assert label.property("text").count("unsupported.opus") == 1
    click_item(review, "scanDetailsButton")
    assert label.property("text") == ""


def test_large_scan_details_have_a_redacted_preview_and_reopen_for_new_messages(scene, qtbot):  # noqa: F811
    from metadata_polisher.domain.errors import Issue, MediaErrorCode

    window, interface = scene

    def publish(prefix):
        issues = tuple(
            Issue(MediaErrorCode.TAG_READ_FAILED, f"{prefix} track {n:02}", f"Parser {n:02} password=hidden")
            for n in range(40)
        )
        interface.set_state(replace(interface.session_state, scan_issues=issues))

    publish("First")
    text = item(window, "statusText")
    preview = text.property("text")
    assert "First track 00" in preview and "First track 39" not in preview
    assert "hidden" not in preview and "[REDACTED]" in preview
    click_item(window, "statusTextShowAll")
    full = text.property("text")
    assert "hidden" not in full and "Parser 39" in full
    assert full.count("First track") == 40
    assert interface.scanDetails in full

    # Changing selection must not format or reset the open document.
    changes = QSignalSpy(text.textChanged)
    diagnostics = QSignalSpy(interface.scanDetailsChanged)
    interface.selectFile("first", False)
    interface.selectField("title")
    assert changes.count() == diagnostics.count() == 0
    assert text.property("text") == full

    review = open_review(window, interface)
    label = item(review, "reviewMessageLabel")
    assert "First track 39" not in label.property("text")
    click_item(review, "scanDetailsButton")
    assert not item(review, "reviewDiagnostics").isVisible()
    publish("Next")
    assert item(review, "reviewDiagnostics").isVisible()
    assert "Next track 00" in label.property("text")
    assert "Next track 39" not in text.property("text")
    assert "First track" not in text.property("text")
    assert "Next track 39" in interface.scanDetails


def test_collapsed_warning_panel_reopens_on_a_new_scan_and_copies_sanitised_details(scene, qapp):  # noqa: F811
    from metadata_polisher.domain.errors import Issue, MediaErrorCode

    if qapp.platformName() != "offscreen":
        pytest.skip("Only use Qt's isolated offscreen clipboard.")

    window, interface = scene
    window.resize(840, 580)
    issue = Issue(MediaErrorCode.TAG_READ_FAILED, "Original warning")
    interface.set_state(replace(interface.session_state, scan_issues=(issue,)))
    click_item(window, "workflowDetailsButton")
    label = item(window, "statusText")
    assert not label.isVisible() and label.property("text") == ""

    detail = 'password="never\nexpose" ' + "context " * 500 + "final line"
    revised = replace(issue, message="New warning", technical_detail=detail)
    interface.set_state(replace(interface.session_state, scan_issues=(revised,)))
    assert label.isVisible() and "New warning" in label.property("text")
    assert "final line" not in label.property("text")
    assert "expose" not in label.property("text")
    click_item(window, "statusTextCopyAll")
    inside(window, item(window, "statusTextCopyAll"))
    copied = qapp.clipboard().text()
    assert "New warning" in copied and "final line" in copied
    assert "never" not in copied and "expose" not in copied
    assert "final line" not in label.property("text")


def test_review_keeps_scan_warnings_stable_during_write_progress(scene, qtbot):  # noqa: F811
    from metadata_polisher.domain.errors import Issue, MediaErrorCode
    from metadata_polisher.execution.events import OperationStageChanged
    from metadata_polisher.session.state import OperationKind

    window, interface = scene
    warnings = tuple(Issue(MediaErrorCode.TAG_READ_FAILED, f"Track {n}") for n in range(20))
    interface.set_state(replace(interface.session_state, scan_issues=warnings))
    review = open_review(window, interface)
    label = item(review, "reviewMessageLabel")
    assert QMetaObject.invokeMethod(item(review, "reviewMessageLabelShowAll"), "click")
    assert "Track 19" in label.property("text")
    assert interface.submit_operation("APPLY-test", OperationKind.APPLY, ("album",), lambda *_: None, lambda s, _: s)

    changes = QSignalSpy(label.textChanged)
    for n in range(10):
        interface.bridge.operation_event.emit(OperationStageChanged("APPLY-test", f"Writing file {n}"))

    assert interface.status == "Writing file 9"
    assert "Track 19" in label.property("text")
    assert not changes.count()
    interface.executor.run_next()
    qtbot.waitUntil(lambda: not interface.busy)


def test_failed_replacement_shows_its_own_details_without_the_retained_library_warnings(scene, tmp_path):  # noqa: F811
    from metadata_polisher.domain.errors import Issue, MediaErrorCode

    window, interface = scene
    old = Issue(MediaErrorCode.TAG_READ_FAILED, "Old library warning")
    interface.set_state(replace(interface.session_state, scan_issues=(old,)))
    review = open_review(window, interface)
    assert interface.scan(str(tmp_path), False)
    # Incomplete directory scans arrive as one exception with all file issues.
    problem = "Could not read directory\n" + "Album [2026] / Faulty file\n" * 1200 + "Final diagnostic"
    operation = interface.session_state.active_operation
    interface._on_failed(operation.operation_id, OSError(problem))

    assert interface.session_state.scan_issues == (old,)
    assert not interface.busy and interface.progressFailed
    assert problem in interface.status
    assert "Final diagnostic" not in interface.reviewMessage
    for host, name in ((window, "statusText"), (review, "reviewMessageLabel")):
        preview = item(host, name).property("text")
        assert "Could not read directory" in preview
        assert "Old library warning" not in preview and "Final diagnostic" not in preview
        assert QMetaObject.invokeMethod(item(host, name + "ShowAll"), "click")
        assert "Final diagnostic" in item(host, name).property("text")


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


def test_successful_scan_clears_single_file_controls_in_open_review(scene, qtbot, tmp_path):  # noqa: F811
    window, interface = scene
    interface.selectFile("first", False)
    review = open_review(window, interface)
    assert review.property("singleFile")
    scope_changes = QSignalSpy(interface.scopeFileIdsChanged)

    assert interface.scan(str(tmp_path), False)
    interface.executor.run_next()
    qtbot.waitUntil(lambda: not interface.busy)

    assert interface.scopeFileIds == []
    assert not review.property("singleFile")
    assert not item(review, "applyRenameButton").isVisible()
    assert scope_changes.count() == 1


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
