"""The QML interface uses real session commands without writing music files."""

import hashlib
import wave
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QPersistentModelIndex, Qt
from PySide6.QtTest import QSignalSpy

from metadata_polisher.application.scanning import ScanLibraryStage
from metadata_polisher.domain.metadata import FieldReadState, MetadataField
from metadata_polisher.execution.cancellation import OperationCancelledError
from metadata_polisher.execution.events import (
    FileStageChanged,
    FileTransactionStage,
    OperationProgress,
    OperationStageChanged,
)
from metadata_polisher.session.state import GroupSelection, SessionState, mark_groups_requires_rescan
from tests.ui.helpers import ControlledExecutor, make_group


@pytest.fixture
def backend(qapp):
    from metadata_polisher.ui.quick.backend import QuickBackend

    first = make_group("album", "first", "First title")
    second = make_group("album", "second", "Second title").group.files[0]
    group = replace(first, group=replace(first.group, files=(*first.group.files, second)))
    state = SessionState(root=Path("library"), groups=(group,), selection=GroupSelection("album"))
    instance = QuickBackend(state=state, executor=ControlledExecutor())
    yield instance
    instance.shutdown()


def test_selection_inclusion_and_qml_roles_are_independent(backend):
    backend.selectFile("first", False)
    assert backend.selectedFileIds == ["first"]
    assert backend.includedFileIds == []

    backend.setIncluded("second", True)
    backend.selectFile("second", True)
    assert backend.selectedFileIds == ["first", "second"]
    assert backend.includedFileIds == ["second"]

    roles = {bytes(name): role for role, name in backend.files.roleNames().items()}
    assert backend.files.index(1, 2).data(roles[b"stableId"]) == "second"
    assert backend.files.index(1, 0).data(roles[b"included"]) is True
    assert backend.files.index(0, 0).data(roles[b"highlighted"]) is True
    assert backend.review.index(0, 0).data(roles[b"stableId"]) == "title"


def test_album_navigation_preserves_unchanged_album_rows_and_updates_the_highlight(backend):
    from metadata_polisher.ui.quick.models import QuickTableModel

    state = backend.session_state
    backend.set_state(replace(state, groups=(*state.groups, make_group("other", "third", "Third"))))
    album = QPersistentModelIndex(backend.albumModel.index(0, 0))
    assert album.data(QuickTableModel.HIGHLIGHTED)
    backend.selectGroup("other")
    assert album.isValid()
    assert not album.data(QuickTableModel.HIGHLIGHTED)
    assert backend.albumModel.index(1, 0).data(QuickTableModel.HIGHLIGHTED)
    assert backend.files.visible_ids() == ("third",)


def test_review_retains_field_indexes_and_only_publishes_changed_values(backend):
    backend.selectFile("first", False)
    title = QPersistentModelIndex(backend.review.index(0, 4))
    changes = QSignalSpy(backend.review.dataChanged)
    backend.setIncluded("second", True)
    assert title.isValid() and title.data() == "First title"
    assert changes.count() == 0

    backend.moveFile(1)
    assert title.isValid() and title.data() == "Second title"
    assert changes.count() > 0
    backend.clearSelection()
    assert not title.isValid()


def test_moving_highlight_in_group_scope_does_not_rebuild_batch_details(backend, monkeypatch):
    from metadata_polisher.ui.models import diff_model

    calls = []
    original = diff_model.aggregate_review_fields

    def aggregate(state, file_ids, fields):
        calls.append(file_ids)
        return original(state, file_ids, fields)

    monkeypatch.setattr(diff_model, "aggregate_review_fields", aggregate)
    backend.setReviewScope("group")
    assert backend.review.index(0, 4).data() == "Mixed values"
    backend.selectFile("first", False)
    backend.moveFile(1)
    backend.setIncluded("second", True)
    assert backend.selectedFileIds == ["second"]
    assert backend.scopeFileIds == ["first", "second"]
    assert calls == [("first", "second")]

    # A new snapshot with the same IDs must still replace the old values.
    backend.selectField("title")
    assert backend.beginEdit() and backend.commitEdit("Both")
    assert backend.review.index(0, 4).data() == "Both"


def test_undo_availability_reuses_only_the_current_session_snapshot(backend, monkeypatch):
    from metadata_polisher.ui.quick import backend as module

    original = module.review_undo_targets
    checks = []

    def checked_targets(state):
        checks.append(state)
        return original(state)

    monkeypatch.setattr(module, "review_undo_targets", checked_targets)
    backend.selectFile("first", False)
    backend.selectField("title")
    assert backend.beginEdit() and backend.commitEdit("Updated")
    assert backend.canUndo
    edited = backend.session_state
    backend.moveFile(1)
    backend.setIncluded("second", True)
    assert backend.canUndo
    assert checks == [edited]

    # The same history cannot restore a file after its group needs a rescan.
    backend.set_state(mark_groups_requires_rescan(edited, ("album",)))
    assert not backend.canUndo
    backend.set_state(edited)
    assert backend.canUndo
    backend.undo()
    assert not backend.canUndo


def test_manual_edit_uses_session_validation_and_undo_preserves_selection(backend):
    backend.selectFile("first", False)
    backend.selectField("title")
    backend.setIncluded("second", True)
    assert backend.beginEdit()
    assert backend.editValue == "First title"
    assert not backend.commitEdit("")
    assert backend.editing
    assert backend.editError
    assert backend.session_state.revision == 0

    assert backend.commitEdit("Changed title")
    assert backend.review.index(0, 2).data() == "First title"
    assert backend.review.index(0, 4).data() == "Changed title"
    assert backend.selectedFileIds == ["first"]
    assert backend.includedFileIds == ["second"]
    assert backend.canUndo

    backend.undo()
    assert backend.review.index(0, 4).data() == "First title"
    assert backend.includedFileIds == ["second"]


def test_edit_cannot_follow_a_changed_selection(backend):
    backend.selectFile("first", False)
    backend.selectField("title")
    assert backend.beginEdit()
    backend.selectFile("second", False)
    assert not backend.commitEdit("Must not reach either file")
    assert backend.session_state.revision == 0


def test_batch_title_edit_uses_each_original_value_and_undo(backend):
    backend.selectAllFiles()
    backend.selectField("title")
    assert backend.beginEdit()
    assert backend.editValue == ""
    assert backend.commitEdit("Common title")
    reviews = backend.session_state.groups[0].reviewed_files
    assert [item.reviews[0].manual_value for item in reviews] == ["Common title", "Common title"]
    backend.undo()
    assert backend.review.index(0, 4).data() == "Mixed values"


@pytest.mark.parametrize(("field", "text", "expected"), [
    ("artists", "One; punctuation\nTwo", "One; punctuation; Two"),
    ("track", "2/12", "2/12"),
])
def test_typed_values_reach_existing_review_services(backend, field, text, expected):
    backend.selectFile("first", False)
    backend.selectField(field)
    assert backend.beginEdit()
    assert backend.commitEdit(text)
    row = list(MetadataField).index(MetadataField(field))
    assert backend.review.index(row, 4).data() == expected


def test_unreadable_field_cannot_be_edited(qapp):
    from metadata_polisher.ui.quick.backend import QuickBackend

    group = make_group("album", "file", "Title")
    source = group.group.files[0]
    states = dict(source.read_result.field_states)
    states[MetadataField.TITLE] = FieldReadState.UNREADABLE
    source = replace(source, read_result=replace(source.read_result, field_states=states))
    group = replace(group, group=replace(group.group, files=(source,)))
    instance = QuickBackend(state=SessionState(root=Path("library"), groups=(group,)), executor=ControlledExecutor())
    try:
        instance.selectFile("file", False)
        instance.selectField("title")
        assert not instance.canEdit
        assert not instance.beginEdit()
    finally:
        instance.shutdown()


def test_scan_is_read_only_and_clears_old_choices_only_on_success(backend, qtbot, tmp_path):
    source = tmp_path / "01. Theme.wav"
    with wave.open(str(source), "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        audio.writeframes(b"\x00\x00" * 80)
    before = (hashlib.sha256(source.read_bytes()).hexdigest(), source.stat().st_mtime_ns)

    backend.selectFile("first", False)
    backend.setIncluded("first", True)
    backend.setReviewScope("library")
    backend.selectField("composers")
    backend.openReview()
    assert not backend.scan(str(tmp_path), False)
    assert not backend.busy
    assert backend.scan(str(tmp_path), True)
    assert backend.busy
    assert not backend.beginEdit()
    backend.setIncluded("second", True)
    assert backend.includedFileIds == ["first"]
    published_scopes = []

    def observe_replacement():
        if backend.session_state.root == tmp_path:
            published_scopes.append(backend.scopeFileIds)

    backend.changed.connect(observe_replacement)
    backend.executor.run_next()
    qtbot.waitUntil(lambda: not backend.busy)
    backend.changed.disconnect(observe_replacement)

    assert published_scopes and all(not ids for ids in published_scopes)
    assert backend.session_state.root == tmp_path
    assert backend.files.rowCount() == 1
    assert backend.files.index(0, 2).data() == source.name
    assert backend.status == "Scanned 1 file in 1 album"
    assert backend.includedFileIds == []
    assert backend.selectedFileIds == []
    assert backend.reviewScope == "selected"
    assert backend.scopeFileIds == []
    assert backend.selectedFields == []
    assert not backend.canEdit
    backend.selectAllFiles()
    assert not backend.canEdit
    assert (hashlib.sha256(source.read_bytes()).hexdigest(), source.stat().st_mtime_ns) == before


def test_scan_worker_validates_each_media_path_once_before_publishing_the_first_album(
    backend, qtbot, tmp_path, monkeypatch,
):
    source = tmp_path / "01. Theme.wav"
    with wave.open(str(source), "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        audio.writeframes(b"\x00\x00" * 80)

    unsupported = tmp_path / "02. Finale.opus"
    unsupported.touch()
    checked = []
    resolve = Path.resolve

    def resolve_media(path, *args, **kwargs):
        if path in {source, unsupported}:
            checked.append(path)
        return resolve(path, *args, **kwargs)

    assert backend.scan(str(tmp_path), False)
    monkeypatch.setattr(Path, "resolve", resolve_media)
    backend.executor.run_next()
    # The controlled worker has finished. Delivering its queued result must
    # not trigger another filesystem round trip on the UI thread.
    assert checked.count(source) == checked.count(unsupported) == 1
    checked.clear()
    qtbot.waitUntil(lambda: not backend.busy)

    assert backend.selectedGroupIds == [backend.session_state.groups[0].group.group_id]
    assert backend.files.rowCount() == 1
    assert not backend.includedFileIds
    assert not backend.progressVisible
    assert checked == []


def test_scan_reports_file_discovery_and_path_checks_without_claiming_the_library_is_ready(backend, qtbot, tmp_path):
    (tmp_path / "song.opus").touch()
    steps = []
    backend.progressChanged.connect(
        lambda: steps.append((backend.progressStage, backend.progressCount, backend.progressPercent, backend.progress))
    )
    assert backend.scan(str(tmp_path), False)
    backend.executor.run_next()
    qtbot.waitUntil(lambda: not backend.busy)

    assert ("Finding files", "", -1, -1.0) in steps
    assert ("Scanning files", "1 / 1 file", 100, 1.0) in steps
    for stage in ("Grouping files", "Checking paths", "Updating library"):
        assert (stage, "1 / 1 file", -1, -1.0) in steps

    # The file count belongs to the read phase. Later stages cannot reuse
    # its full bar, or a large library looks stalled until validation ends.
    names = [step[0] for step in steps]
    assert names.index("Grouping files") < names.index("Checking paths") < names.index("Updating library")


def test_scan_cancellation_stops_the_final_path_pass(backend, qtbot, tmp_path, monkeypatch):
    for name in ("first.opus", "second.opus"):
        (tmp_path / name).touch()

    before = backend.session_state
    assert backend.scan(str(tmp_path), False)
    handle = backend.executor.pending[0][0]
    resolve = Path.resolve
    checked = []

    def cancel_after_first_path(path, *args, **kwargs):
        if path.parent == tmp_path:
            checked.append(path)
            handle.cancel()

        return resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", cancel_after_first_path)
    backend.executor.run_next()
    qtbot.waitUntil(lambda: not backend.busy)
    assert backend.session_state == before
    assert backend.progressStage == "Cancelled"
    assert checked == [tmp_path / "first.opus"]


def test_queued_scan_does_not_discard_newer_review_or_override_cancellation(backend, qtbot, tmp_path):
    previous_root = backend.session_state.root
    assert backend.scan(str(tmp_path), False)
    backend.executor.run_next()
    current = replace(backend.session_state, revision=backend.session_state.revision + 1)
    backend.set_state(current)
    qtbot.waitUntil(lambda: not backend.busy)
    assert backend.session_state.root == previous_root
    assert "outdated" in backend.status
    assert backend.progressStage == "Scan results discarded"

    assert backend.scan(str(tmp_path), False)
    backend.executor.run_next()
    backend.cancelScan()
    qtbot.waitUntil(lambda: not backend.busy)
    assert backend.session_state.root == previous_root
    assert backend.progressStage == "Cancelled"


def test_empty_folder_scan_explains_what_to_choose(backend, qtbot, tmp_path):
    assert backend.scan(str(tmp_path), False)
    backend.executor.run_next()
    qtbot.waitUntil(lambda: not backend.busy)

    assert "Choose a folder" in backend.status
    assert "audio files" in backend.status


def test_cancelling_a_rescan_does_not_reopen_the_previous_library(backend, qtbot, tmp_path, monkeypatch):
    old = backend.session_state
    old_paths = {file.path for group in old.groups for file in group.group.files}
    resolve = Path.resolve
    reopened = []

    def record_old_paths(path, *args, **kwargs):
        if path in old_paths:
            reopened.append(path)
        return resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", record_old_paths)
    assert backend.scan(str(tmp_path), False)
    backend.cancelScan()
    backend.executor.run_next()
    qtbot.waitUntil(lambda: not backend.busy)
    assert backend.session_state == old
    assert not reopened


def test_cancelled_scan_keeps_the_previous_session(backend, qtbot, tmp_path):
    original_groups = backend.session_state.groups
    backend.selectFile("first", False)
    backend.setIncluded("second", True)
    backend.setReviewScope("library")
    backend.selectField("composers")
    scope_changes = QSignalSpy(backend.scopeFileIdsChanged)
    assert backend.scan(str(tmp_path), True)
    backend.cancelScan()
    backend.executor.run_next()
    qtbot.waitUntil(lambda: not backend.busy)
    assert backend.session_state.groups == original_groups
    assert backend.includedFileIds == ["second"]
    assert backend.selectedFileIds == ["first"]
    assert backend.reviewScope == "library"
    assert backend.scopeFileIds == ["first", "second"]
    assert scope_changes.count() == 0
    assert backend.selectedFields == ["composers"]
    assert "cancel" in backend.status.lower()


def test_scan_progress_coalesces_counts_and_keeps_completed_file_count_during_grouping(backend, qtbot, tmp_path):
    assert backend.scan(str(tmp_path), False)
    operation_id = backend.session_state.active_operation.operation_id
    emit = backend.bridge.operation_event.emit
    files = ScanLibraryStage.SCANNING_FILES
    grouping = ScanLibraryStage.GROUPING_FILES
    updates = []
    backend.progressChanged.connect(lambda: updates.append(backend.progress))
    statuses = QSignalSpy(backend.statusChanged)
    emit(OperationStageChanged(operation_id, files))
    assert backend.progress < 0

    for current in range(362):
        emit(OperationProgress(operation_id, files, current, 664))

    # The last count must still reach QML if the next file takes a long time.
    qtbot.waitUntil(lambda: updates[-1] == 361 / 664)
    assert 0.0 in updates
    assert len(updates) <= 4
    assert statuses.count() == 2
    assert backend.progressLog.splitlines() == ["Finding files", "Scanning files"]
    assert backend.progressCount == "361 / 664 files"

    emit(OperationProgress(operation_id, files, 664, 664))
    assert updates[-1] == 1.0
    emit(OperationStageChanged(operation_id, grouping))
    emit(OperationProgress(operation_id, grouping, 0, 1))
    assert backend.progressStage == "Grouping files"
    assert backend.progressCount == "664 / 664 files"
    assert backend.progress < 0 and backend.progressPercent < 0
    assert backend.progressLog.splitlines() == ["Finding files", "Scanning files", "Grouping files"]


def test_scan_percent_uses_exact_counts_and_only_reaches_one_hundred_at_completion(backend, tmp_path):
    assert backend.scan(str(tmp_path), False)
    operation_id = backend.session_state.active_operation.operation_id
    for current, total, percent in ((0, 0, -1), (29, 100, 29), (663, 664, 99), (664, 664, 100)):
        backend.bridge.operation_event.emit(
            OperationProgress(operation_id, ScanLibraryStage.SCANNING_FILES, current, total)
        )
        assert backend.progressPercent == percent


def test_status_and_worker_events_notify_their_bindings_without_refreshing_the_library(backend, qtbot, tmp_path):
    assert backend.scan(str(tmp_path), False)
    operation = backend.session_state.active_operation
    refreshes = []
    updates = []
    backend.changed.connect(lambda: refreshes.append(backend.busy))

    # Follow each property's actual Qt notification, just as a QML binding does.
    def observe(name):
        meta = backend.metaObject()
        signal = meta.property(meta.indexOfProperty(name)).notifySignal()
        getattr(backend, bytes(signal.name()).decode()).connect(lambda: updates.append((name, backend.property(name))))

    for name in ("status", "reviewMessage", "progress", "progressCount", "progressLog"):
        observe(name)

    backend.set_status("Waiting for files")
    assert ("status", "Waiting for files") in updates
    assert ("reviewMessage", "Waiting for files") in updates
    assert not refreshes

    backend.bridge.operation_event.emit(OperationProgress(operation.operation_id, "reading", 1, 2))
    assert ("status", "Reading") in updates
    assert ("progress", 0.5) in updates
    assert ("progressCount", "1 / 2 files") in updates
    assert ("progressLog", "reading") in updates
    assert not refreshes

    backend.bridge.operation_event.emit(
        FileStageChanged(operation.operation_id, "first", tmp_path / "first.wav", FileTransactionStage.WRITING_METADATA)
    )
    assert ("status", "Writing metadata") in updates
    assert ("reviewMessage", "Writing metadata") in updates
    assert not refreshes

    backend.executor.run_next()
    qtbot.waitUntil(lambda: not backend.busy)
    assert refreshes[-1] is False
    assert ("progress", -1.0) in updates
    assert ("status", backend.status) in updates


def test_single_review_target_identifies_its_directory_without_changing_the_filename(backend):
    backend.selectFile("first", False)
    assert backend.reviewTargetLabel == "album/first.flac"
    assert backend.currentFilename == "first.flac"


def test_review_scope_and_write_summary_reuse_the_same_snapshot_until_inputs_change(backend):
    backend.selectAllFiles()
    backend.selectField("title")
    backend.reviewAction("clear")
    backend.setIncluded("first", True)
    ids = backend._scope_ids()
    summary = backend.included_batch().summary
    assert summary.write_file_count == 1
    backend.files.sortByColumn(2, True)
    assert backend.selectedFileIds == ["second", "first"]
    assert backend.scopeFileIds == ["first", "second"]
    assert backend._scope_ids() is ids
    assert backend.included_batch().summary is summary

    backend.setReviewScope("included")
    assert backend.scopeFileIds == ["first"]
    backend.setIncluded("second", True)
    assert backend.scopeFileIds == ["first", "second"]
    assert backend.included_batch().summary.write_file_count == 2
    backend.undo()
    assert not backend.hasChangesToApply


def test_failed_and_late_completions_do_not_replace_the_session(backend, qtbot, tmp_path):
    assert backend.scan(str(tmp_path), False)
    handle, _, _ = backend.executor.pending.pop()
    handle.future.set_exception(OSError("Read failed"))
    qtbot.waitUntil(lambda: not backend.busy)
    assert backend.files.rowCount() == 2
    assert "Read failed" in backend.status

    assert backend.scan(str(tmp_path), False)
    active = backend.session_state.active_operation
    backend.bridge.failed.emit(handle.operation_id, OperationCancelledError())
    assert backend.session_state.active_operation == active
    backend.executor.run_next()
    qtbot.waitUntil(lambda: not backend.busy)


def test_shutdown_cancels_pending_scan_and_rejects_new_work(backend, tmp_path):
    assert backend.scan(str(tmp_path), False)
    handle = backend.executor.pending[0][0]
    backend.shutdown()
    assert handle.is_cancel_requested()
    assert not backend.scan(str(tmp_path), False)


def test_invalid_ids_and_fields_do_not_change_the_session(backend):
    backend.selectFile("missing", False)
    backend.setIncluded("missing", True)
    backend.selectGroup("missing")
    backend.selectField("missing")
    assert backend.selectedFileIds == []
    assert backend.includedFileIds == []
    assert backend.groupId == "album"
    assert backend.selectedField == "title"
    assert not backend.files.setData(backend.files.index(0, 0), "bad", Qt.ItemDataRole.EditRole)


def test_scan_reducer_rejects_a_result_with_obsolete_session_lineage(backend, qtbot, tmp_path):
    groups = backend.session_state.groups
    assert backend.scan(str(tmp_path), False)
    # Simulate a future command that changes evidence while a scan is running.
    # The interface must keep the canonical reducer's revision check intact.
    backend.session_state = replace(backend.session_state, revision=1)
    backend.executor.run_next()
    qtbot.waitUntil(lambda: not backend.busy)
    assert backend.session_state.groups == groups
    assert "outdated" in backend.status


def test_editor_rejects_an_obsolete_revision_even_with_same_selected_ids(backend):
    backend.selectFile("first", False)
    backend.selectField("title")
    assert backend.beginEdit()
    backend.session_state = replace(backend.session_state, revision=1)
    assert not backend.commitEdit("Obsolete edit")
    assert "revision" in backend.editError
    assert backend.session_state.groups[0].reviewed_files == ()


def test_keep_and_clear_are_explicit_undoable_decisions(backend):
    backend.selectFile("first", False)
    backend.selectField("title")
    backend.reviewAction("keep_existing")
    assert backend.hasPendingWork
    assert backend.review.index(0, 4).data() == "First title"
    backend.reviewAction("clear")
    assert backend.review.index(0, 4).data() == "Empty"
    backend.undo()
    assert backend.review.index(0, 4).data() == "First title"


def test_changing_album_clears_highlighting_but_retains_inclusion(backend):
    other = make_group("other", "third", "Other title")
    backend.session_state = replace(backend.session_state, groups=(*backend.session_state.groups, other))
    backend.selectFile("first", False)
    backend.setIncluded("first", True)
    backend.selectGroup("other")
    assert backend.selectedFileIds == []
    assert backend.includedFileIds == ["first"]
    assert backend.files.index(0, 2).data() == "third.flac"
    backend.moveFile(1)
    assert backend.selectedFileIds == ["third"]
    assert backend.currentFileRow == 0


def test_worker_runs_off_ui_thread_and_publishes_on_ui_thread(qapp, qtbot, tmp_path):
    from threading import get_ident

    from metadata_polisher.application.scanning import ScanLibraryService
    from metadata_polisher.formats.registry import FormatRegistry
    from metadata_polisher.scanner.scanner import ScanResult
    from metadata_polisher.ui.quick.backend import QuickBackend

    worker_threads = []
    ui_threads = []

    def scanner(root, registry, *, cancellation, on_progress):
        worker_threads.append(get_ident())
        on_progress(1, 1)
        return ScanResult((), (), ())

    instance = QuickBackend(scanner=ScanLibraryService(FormatRegistry(), scanner=scanner))
    instance.changed.connect(lambda: ui_threads.append(get_ident()))
    try:
        assert instance.scan(str(tmp_path), False)
        qtbot.waitUntil(lambda: not instance.busy)
        assert worker_threads and worker_threads[0] != get_ident()
        assert set(ui_threads) == {get_ident()}
    finally:
        instance.shutdown()
