"""Review evidence remains identifiable, complete and current before any write."""

from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtQuick import QQuickItem, QQuickWindow

from metadata_polisher.domain.metadata import MetadataField, MetadataSnapshot
from metadata_polisher.session.state import GroupSelection, SessionState, mark_groups_requires_rescan
from metadata_polisher.ui.quick.application import create_quick_engine
from metadata_polisher.ui.quick.backend import QuickBackend
from tests.ui.helpers import ControlledExecutor, make_group
from tests.unit.session.test_batch_review import make_batch_session
from tests.unit.session.test_review_editing import make_local_session, make_selected_session, make_source, proposal


@pytest.fixture
def audit_backend(qapp, tmp_path):
    instances = []

    def create(state):
        backend = QuickBackend(
            state=state,
            executor=ControlledExecutor(),
            settings_file=tmp_path / "settings.json",
        )
        instances.append(backend)

        return backend

    yield create

    for backend in instances:
        backend.shutdown()


def _same_named_files():
    # Stable IDs distinguish the tracks internally, while their identical
    # basenames require directory context in the user's final confirmation.
    groups = []

    for name in ("first", "second"):
        group = make_group(name, name, f"Original {name}")
        source = replace(group.group.files[0], path=Path("library") / name / "01.flac")
        groups.append(replace(group, group=replace(group.group, files=(source,))))

    return SessionState(Path("library"), groups=tuple(groups), selection=GroupSelection("first"))


def _prepare_same_named_changes(backend):
    for name in ("first", "second"):
        backend.selectGroup(name)
        backend.selectFile(name, False)
        backend.selectField("title")
        assert backend.beginEdit()
        assert backend.commitEdit(f"Corrected {name}")

    backend.set_included_file_ids(frozenset({"first", "second"}))
    assert backend.applyUi.beginApply()


def test_final_confirmation_distinguishes_same_names_and_exposes_actual_changes(audit_backend):
    backend = audit_backend(_same_named_files())
    _prepare_same_named_changes(backend)
    rows = backend.applyUi.summaryRows

    assert [row["file"] for row in rows] == ["first/01.flac", "second/01.flac"]

    for name, row in zip(("first", "second"), rows, strict=True):
        assert f"Title: Original {name} → Corrected {name}" in row.get("fieldDetails", "")

    assert not backend.executor.pending


@pytest.mark.parametrize("view", ["single", "batch", "confirmation"])
def test_multivalue_details_preserve_tag_boundaries(audit_backend, view):
    # A literal separator must not make the before and after cells identical.
    source = make_source("one.flac", MetadataSnapshot(artists=("川; 海",)))
    backend = audit_backend(make_local_session(source, make_source("two.flac")))
    backend.selectFile(source.file_id, False)
    backend.selectField("artists")
    assert backend.beginEdit()
    assert backend.commitEdit("川\n海")
    assert backend.review.index(1, 2).data() == '["川; 海"]'
    assert backend.review.index(1, 4).data() == '["川", "海"]'

    if view == "confirmation":
        backend.setIncluded(source.file_id, True)
        assert backend.applyUi.beginApply()
        assert 'Artists: ["川; 海"] → ["川", "海"]' in backend.applyUi.summaryRows[0]["fieldDetails"]
    else:
        if view == "batch":
            backend.selectAllFiles()
            assert "File: Album/one.flac" in backend.fieldDetails
        assert 'Existing: ["川; 海"]' in backend.fieldDetails
        assert 'Final: ["川", "海"]' in backend.fieldDetails


def test_proposal_details_preserve_individual_values_before_acceptance(audit_backend):
    state = make_selected_session((proposal(MetadataField.ARTISTS, ("One; Two", "Three")),))
    backend = audit_backend(state)
    backend.selectAllFiles()
    backend.selectField("artists")

    assert 'Proposed: ["One; Two", "Three"]' in backend.fieldDetails
    assert 'Proposal: ["One; Two", "Three"]' in backend.fieldDetails


def test_review_exposes_real_proposals_including_mixed_selection(audit_backend):
    backend = audit_backend(make_batch_session(absent_title_candidate=1))
    assert backend.review.property("hasProposals") is False
    backend.selectAllFiles()
    assert backend.review.property("hasProposals") is True
    backend.set_state(make_local_session(make_source()))
    backend.selectAllFiles()
    assert backend.review.property("hasProposals") is False


def test_library_subtitles_follow_sorted_album_and_track_rows(audit_backend):
    first = make_source("one.flac", MetadataSnapshot(title="A", artists=("Ada", "Bo")))
    second = make_source("two.flac", MetadataSnapshot(title="B", artists=("Lee",)))
    backend = audit_backend(make_local_session(first, second))
    files = backend.files
    albums = backend.albumModel
    roles = {bytes(name): key for key, name in files.roleNames().items()}
    assert b"subtitle" in roles
    role = roles[b"subtitle"]
    assert albums.index(0, 0).data(role) == "○ Not searched"
    assert albums.index(0, 1).data(role) == ""
    files.sortByColumn(5, True)
    assert files.index(0, 5).data(role) == "Lee"
    assert files.index(1, 5).data(role) == "Ada; Bo"
    assert files.index(1, 6).data(role) == ""


def test_final_highlight_tracks_actual_changes_instead_of_manual_decisions(audit_backend):
    source = make_source("one.flac", MetadataSnapshot(artists=("A; B",)))
    backend = audit_backend(make_local_session(source, make_source("two.flac")))
    backend.selectFile(source.file_id, False)
    backend.selectField("artists")
    roles = {bytes(name): key for key, name in backend.review.roleNames().items()}
    assert b"finalChanged" in roles
    role = roles[b"finalChanged"]
    assert backend.beginEdit() and backend.commitEdit("A; B")
    assert backend.review.index(1, 4).data(role) is False
    assert backend.beginEdit() and backend.commitEdit("A\nB")
    assert backend.review.index(1, 4).data(role) is True
    assert backend.review.index(1, 2).data(role) is False
    backend.selectAllFiles()
    assert backend.review.index(1, 4).data(role) is True
    backend.undo()
    assert backend.review.index(1, 4).data(role) is False


@pytest.mark.parametrize("stale", [False, True])
def test_rename_checks_previously_included_files_before_publishing_draft(audit_backend, stale):
    backend = audit_backend(_same_named_files())
    backend.setIncluded("first", True)
    if stale:
        backend.set_state(mark_groups_requires_rescan(backend.session_state, ("first",)))

    backend.selectGroup("second")
    backend.selectFile("second", False)
    original = backend.session_state
    facade = backend.applyUi
    assert facade.beginRename()
    assert not facade.renameCanAccept
    assert "first/01.flac" in facade.renameError
    assert ("rescan" if stale else "review") in facade.renameError.lower()
    assert not facade.acceptRename()
    assert facade.renameVisible and not facade.summaryVisible
    assert backend.session_state is original and backend.includedFileIds == ["first"]
    assert not backend.executor.pending

    facade.cancelRename()
    backend.set_included_file_ids(frozenset())
    assert facade.beginRename() and not facade.renameError
    assert facade.acceptRename() and facade.summaryCanApply


def test_filename_previews_distinguish_the_same_name_across_albums(audit_backend):
    backend = audit_backend(_same_named_files())
    backend.setReviewScope("library")
    backend.applyUi.showPreviews()
    assert [row["current"] for row in backend.applyUi.previewRows] == ["first/01.flac", "second/01.flac"]
    assert not backend.executor.pending


def test_open_filename_review_follows_rename_reservations_when_inclusion_changes(audit_backend):
    from metadata_polisher.application.changes import RenameDecision
    from metadata_polisher.infrastructure.settings import RenameSettings
    from metadata_polisher.session.review_editing import set_rename_decision

    sources = (make_source("a.flac"), make_source("b.flac"))
    ids = tuple(file.file_id for file in sources)
    state = set_rename_decision(make_local_session(*sources), "album", ids, RenameDecision.APPLY_RENAME,
                                RenameSettings(template="%title%"))
    backend = audit_backend(state)
    backend.selectFile(ids[0], False)
    backend.set_included_file_ids(frozenset(ids))
    backend.applyUi.showPreviews()
    assert "collides" in backend.applyUi.previewRows[0]["validation"]
    assert backend.filenameNeedsAttention

    backend.set_included_file_ids(frozenset(ids[:1]))
    assert backend.applyUi.previewRows[0]["validation"] == "Ready"
    backend.setReviewScope("included")
    assert not backend.filenameNeedsAttention
    assert "Blocked" not in backend.renameValidation
    backend.setReviewScope("library")
    assert all("collides" in row["validation"] for row in backend.applyUi.previewRows)


def test_final_confirmation_qml_details_retain_paths_and_before_after_values(audit_backend, qtbot):
    backend = audit_backend(_same_named_files())
    warnings = []
    engine = create_quick_engine(backend, warnings=warnings)
    main = engine.rootObjects()[0]

    try:
        _prepare_same_named_changes(backend)
        window = main.findChild(QQuickWindow, "applySummaryWindow")
        assert window is not None
        qtbot.waitUntil(window.isVisible)
        table = window.findChild(QQuickItem, "applySummaryFilesTable")
        assert table is not None
        table.setProperty("currentId", "second")
        qtbot.waitUntil(lambda: "Original second" in table.property("details"))
        details = table.property("details")

        assert "second/01.flac" in details
        assert "Title: Original second → Corrected second" in details
        assert not backend.executor.pending
    finally:
        for child in main.findChildren(QQuickWindow):
            child.hide()

        main.hide()
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    assert not warnings, warnings


def test_bulk_full_values_include_each_proposal_and_its_source_before_acceptance(audit_backend):
    backend = audit_backend(make_batch_session(absent_title_candidate=1))
    backend.selectAllFiles()
    backend.selectField("title")
    original = backend.session_state
    details = backend.fieldDetails

    for filename in ("01.flac", "02.flac", "03.flac"):
        assert f"File: Album/{filename}" in details

    assert "Existing: Local first" in details
    assert "Proposed: Candidate 1" in details
    assert "Final: Local first" in details
    assert "Proposed: No suggestion" in details
    assert "Proposed: Candidate 3" in details
    assert "Sources: musicbrainz / musicbrainz" in details
    assert "Record: release" in details
    assert backend.session_state is original
    assert not backend.executor.pending


def test_open_filename_preview_follows_edits_and_filename_decisions(audit_backend):
    backend = audit_backend(make_batch_session())
    source = backend.session_state.groups[0].group.files[0]
    backend.selectFile(source.file_id, False)
    backend.applyUi.showPreviews()
    previous_name = backend.applyUi.previewRows[0]["preview"]
    backend.selectField("title")
    assert backend.beginEdit()
    assert backend.commitEdit("New preview title")
    rows = backend.applyUi.previewRows

    assert backend.applyUi.previewsVisible
    assert rows[0]["preview"] != previous_name
    assert "New preview title" in rows[0]["preview"]
    backend.renameAction(True)
    assert backend.applyUi.previewRows[0]["decision"] == "Include rename"
    backend.renameAction(False)
    assert backend.applyUi.previewRows[0]["decision"] == "Keep filename"
    assert not backend.executor.pending


def test_open_filename_preview_follows_scope_and_clears_removed_targets(audit_backend):
    backend = audit_backend(make_batch_session())
    first, second, third = backend.session_state.groups[0].group.files
    backend.selectFile(first.file_id, False)
    backend.applyUi.showPreviews()
    backend.selectFile(second.file_id, False)

    assert [row["id"] for row in backend.applyUi.previewRows] == [second.file_id]
    backend.setReviewScope("library")
    assert [row["id"] for row in backend.applyUi.previewRows] == [
        first.file_id, second.file_id, third.file_id,
    ]
    backend.clearSelection()
    assert backend.applyUi.previewRows == []
    assert backend.applyUi.previewsVisible
    assert not backend.executor.pending
