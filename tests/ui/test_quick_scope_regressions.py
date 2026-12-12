"""QtQuick review gestures preserve the existing selected-scope safety contract."""

from dataclasses import replace
from pathlib import Path

import pytest

from metadata_polisher.domain.media import UnsupportedMediaFile
from metadata_polisher.domain.metadata import FieldReadState, MetadataField, MetadataSnapshot, Position
from metadata_polisher.domain.review import DecisionOrigin
from metadata_polisher.ui.quick.backend import QuickBackend
from tests.ui.helpers import ControlledExecutor, blocked_first_session, make_group
from tests.unit.session.test_batch_review import make_batch_session
from tests.unit.session.test_review_editing import make_local_session, make_source


@pytest.fixture
def make_backend(qapp):
    instances = []

    def create(state):
        backend = QuickBackend(state=state, executor=ControlledExecutor())
        instances.append(backend)
        return backend

    yield create
    for backend in instances:
        backend.shutdown()


@pytest.mark.parametrize("action", ("clear", "keep_existing", "use_candidate"))
def test_healthy_scope_members_remain_actionable_after_a_stale_album(make_backend, action):
    state = blocked_first_session()
    backend = make_backend(state)
    backend.setReviewScope("library")
    backend.selectField("title")
    assert backend.canEdit
    backend.reviewAction(action)
    assert backend.session_state.groups[0] == state.groups[0]
    assert "3 affected" in backend.status
    assert "1 blocked" in backend.status
    assert all(next(field for field in item.reviews if field.field is MetadataField.TITLE).decision_origin
               is DecisionOrigin.USER for item in backend.session_state.groups[1].reviewed_files)


def test_manual_common_value_applies_healthy_members_and_reports_blocked_members(make_backend):
    state = blocked_first_session()
    backend = make_backend(state)
    backend.setReviewScope("library")
    backend.selectField("title")
    assert backend.beginEdit()
    assert backend.commitEdit("Common correction")
    assert backend.session_state.groups[0] == state.groups[0]
    assert all(item.change_set.final_metadata.title == "Common correction"
               for item in backend.session_state.groups[1].reviewed_files)
    assert "blocked" in backend.status


def test_unreadable_selected_field_does_not_block_readable_selected_field(make_backend):
    state = make_local_session(make_source())
    group = state.groups[0]
    source = group.group.files[0]
    source = replace(source, read_result=replace(source.read_result, field_states={
        **source.read_result.field_states, MetadataField.TITLE: FieldReadState.UNREADABLE,
    }))
    state = replace(state, groups=(replace(group, group=replace(group.group, files=(source,))),))
    backend = make_backend(state)
    backend.selectFile(source.file_id, False)
    backend.selectField("title")
    backend.selectFieldExtended("album", True, False)
    assert backend.canEdit
    backend.reviewAction("clear")
    assert "1 affected" in backend.status
    assert "1 blocked" in backend.status
    assert backend.session_state.groups[0].reviewed_files[0].change_set.final_metadata.album is None


@pytest.mark.parametrize("scope", ("library", "included"))
@pytest.mark.parametrize("action", ("select_all", "clear"))
def test_table_selection_commands_return_review_to_highlighted_scope(make_backend, scope, action):
    state = make_batch_session()
    backend = make_backend(state)
    file_ids = tuple(source.file_id for group in state.groups for source in group.group.files)
    backend.set_included_file_ids(frozenset(file_ids))
    backend.setReviewScope(scope)
    if action == "select_all":
        backend.selectAllFiles()
    else:
        backend.clearSelection()
    assert backend.reviewScope == "selected"
    assert backend.scopeFileIds == (list(file_ids) if action == "select_all" else [])
    assert frozenset(backend.includedFileIds) == frozenset(file_ids)


def test_plain_unsupported_group_selection_clears_old_lookup_targets(make_backend):
    state = make_batch_session()
    state = replace(state, unsupported_files=(UnsupportedMediaFile(Path("library/extra.opus")),))
    backend = make_backend(state)
    assert backend.selectedGroupIds
    backend.selectGroupExtended("@unsupported", False, False)
    assert backend.selectedGroupIds == []
    assert not backend.lookupUi.canFind
    assert backend.scopeFileIds == []


def test_first_shift_move_after_file_clear_establishes_a_new_anchor(make_backend):
    backend = make_backend(make_batch_session())
    first, second, third = (file.file_id for file in backend.session_state.groups[0].group.files)
    backend.selectFile(third, False)
    backend.clearSelection()
    backend.moveFileExtended(1, True)
    assert backend.selectedFileIds == [first]
    backend.moveFileExtended(1, True)
    assert backend.selectedFileIds == [first, second]


def test_first_shift_move_after_field_clear_establishes_a_new_anchor(make_backend):
    backend = make_backend(make_batch_session())
    backend.selectAllFiles()
    backend.selectField("composers")
    backend.clearFieldSelection()
    backend.moveFieldExtended(1, True)
    assert backend.selectedFields == ["title"]
    backend.moveFieldExtended(1, True)
    assert backend.selectedFields == ["title", "artists"]


def test_first_shift_move_after_group_clear_establishes_a_new_anchor(make_backend):
    groups = tuple(make_group(key, f"file-{key}", key) for key in ("one", "two", "three"))
    backend = make_backend(replace(make_local_session(), groups=groups, selection=None))
    backend.selectGroup("three")
    backend.clearGroupSelection()
    backend.moveGroup(-1, True)
    assert backend.selectedGroupIds == ["two"]
    backend.moveGroup(-1, True)
    assert backend.selectedGroupIds == ["one", "two"]


def test_cleared_album_batch_stays_empty_through_a_field_decision(make_backend):
    backend = make_backend(make_batch_session())
    backend.selectAllFiles()
    backend.clearGroupSelection()
    backend.selectField("title")
    backend.reviewAction("keep_existing")
    assert backend.selectedGroupIds == []
    assert not backend.lookupUi.canFind


def test_use_proposed_requires_a_matching_file_and_field_but_skips_missing_members(make_backend):
    backend = make_backend(make_batch_session(absent_title_candidate=1))
    first, second, _third = (file.file_id for file in backend.session_state.groups[0].group.files)
    backend.selectFile(second, False)
    backend.selectField("title")
    backend.selectFieldExtended("artists", True, False)
    assert not backend.canUseCandidate

    backend.selectAllFiles()
    backend.selectField("artists")
    assert not backend.canUseCandidate

    backend.selectField("title")
    assert backend.canUseCandidate
    backend.reviewAction("use_candidate")
    assert "2 affected" in backend.status
    assert "1 skipped" in backend.status
    backend.selectFile(second, False)
    assert backend.review.index(0, 4).data() == "Local second"
    backend.selectFile(first, False)
    assert backend.review.index(0, 4).data() == "Candidate 1"


def test_use_proposed_excludes_unmapped_track_proposals_in_a_multi_field_selection(make_backend):
    from tests.unit.session.test_review_editing import make_selected_session, proposal

    state = make_selected_session((proposal(MetadataField.COMPOSERS, ("Composer",)),), mapping_resolved=False)
    backend = make_backend(state)
    backend.selectAllFiles()
    backend.selectField("composers")
    backend.selectFieldExtended("artists", True, False)
    assert not backend.canUseCandidate


def test_deselected_focused_field_cannot_supply_manual_seed_or_candidate(make_backend):
    backend = make_backend(make_batch_session())
    file_id = backend.session_state.groups[0].group.files[0].file_id
    backend.selectFile(file_id, False)
    backend.selectField("title")
    backend.selectFieldExtended("album", True, False)
    backend.selectFieldExtended("album", True, False)
    assert backend.selectedFields == ["title"]
    assert backend.canUseCandidate
    assert backend.beginEdit()
    assert backend.editLabel == "Title"
    assert backend.editValue == "Local first"


def test_safe_additions_do_not_require_highlighted_fields(make_backend):
    backend = make_backend(make_batch_session())
    file_id = backend.session_state.groups[0].group.files[0].file_id
    backend.selectFile(file_id, False)
    backend.selectField("title")
    backend.selectFieldExtended("title", True, False)
    assert backend.selectedFields == []
    assert backend.canAcceptSafe
    backend.reviewAction("accept_safe_additions")
    reviewed = backend.session_state.groups[0].reviewed_files[0]
    assert (next(field for field in reviewed.reviews if field.field is MetadataField.GENRES).decision_origin
            is DecisionOrigin.USER)
    assert not backend.canAcceptSafe


def test_safe_additions_exclude_unmapped_track_fields(make_backend):
    from tests.unit.session.test_review_editing import make_selected_session, proposal

    state = make_selected_session((proposal(MetadataField.COMPOSERS, ("Composer",)),), mapping_resolved=False)
    backend = make_backend(state)
    backend.setReviewScope("library")
    assert not backend.canAcceptSafe


def test_adding_mixed_review_scope_keeps_stale_album_out_of_healthy_batch(make_backend):
    state = blocked_first_session()
    backend = make_backend(state)
    backend.selectGroup(state.groups[1].group.group_id)
    backend.setReviewScope("group")
    backend.selectField("title")
    backend.reviewAction("clear")
    reviewed = backend.session_state
    untouched = make_group("untouched", "unreviewed", "Other title")
    backend.set_state(replace(reviewed, groups=(*reviewed.groups, untouched)))
    backend.setReviewScope("library")
    backend.includeScope()

    healthy_ids = {source.file_id for source in state.groups[1].group.files}
    assert set(backend.includedFileIds) == healthy_ids
    assert backend.applyUi.canApply
    assert not backend.canAddReviewScope
    assert "1 file needs a rescan" in backend.reviewScopeLabel
    assert "1 file awaiting review" in backend.reviewScopeLabel
    assert "1 file needs a rescan" in backend.reviewMessage
    assert "1 file awaiting review" in backend.reviewMessage
    backend.selectGroup("blocked")
    backend.setReviewScope("group")
    assert "1 file needs a rescan" in backend.reviewScopeLabel
    assert not backend.canAddReviewScope

    backend.selectGroup("untouched")
    assert not backend.canAddReviewScope
    backend.selectFile("unreviewed", False)
    backend.setReviewScope("selected")
    assert backend.canAddReviewScope
    backend.includeScope()
    assert set(backend.includedFileIds) == healthy_ids | {"unreviewed"}


@pytest.mark.parametrize("action", ("keep_existing", "include_rename"))
def test_group_inclusion_keeps_untouched_siblings_awaiting_review(make_backend, action):
    first, second = make_source("first.flac"), make_source("second.flac")
    backend = make_backend(make_local_session(first, second))
    backend.selectFile(first.file_id, False)
    if action == "include_rename":
        backend.renameAction(True)
    else:
        backend.selectField("title")
        backend.reviewAction(action)

    backend.setReviewScope("group")
    backend.includeScope()
    assert backend.includedFileIds == [first.file_id]
    assert "1 file awaiting review" in backend.reviewScopeLabel


def test_unchanged_filename_is_not_counted_as_a_rename(make_backend):
    matching = make_source("01. Overture.flac")
    other = make_source("source.flac", MetadataSnapshot(title="Finale", track=Position(2)))
    backend = make_backend(make_local_session(matching, other))
    backend.selectAllFiles()
    backend.renameAction(True)
    assert "Renames included: 1 of 2 files" in backend.renameValidation
    backend.applyUi.showPreviews()
    rows = {row["id"]: row for row in backend.applyUi.previewRows}
    assert rows[matching.file_id]["decision"] == "Keep filename"
    assert rows[other.file_id]["decision"] == "Include rename"
    backend.selectFile(matching.file_id, False)
    assert "Filename kept" in backend.renameValidation


def test_rename_dialogue_explains_a_matching_filename_and_stays_out_of_empty_apply(make_backend):
    source = make_source("01. Overture.flac")
    backend = make_backend(make_local_session(source))
    backend.selectFile(source.file_id, False)
    facade = backend.applyUi
    assert facade.beginRename()
    assert "already matches" in facade.renameRows[0]["validation"]
    assert not facade.renameCanAccept and not facade.acceptRename()
    assert not facade.summaryVisible and not backend.includedFileIds and not backend.canUndo

    facade.cancelRename()
    backend.selectField("album")
    backend.reviewAction("clear")
    assert facade.beginRename() and facade.renameCanAccept
    assert facade.acceptRename() and facade.summaryCanApply
    assert facade.summaryRows[0]["decision"] == "Keep filename"
    assert facade.summaryRows[0]["fieldNames"] == "Album"


def test_filename_actions_reach_healthy_members_of_mixed_scope(make_backend):
    state = blocked_first_session()
    backend = make_backend(state)
    backend.setReviewScope("library")
    assert backend.canRename
    backend.renameAction(False)
    assert backend.session_state.groups[0] == state.groups[0]
    # Healthy files already keep their filenames; the service reports these as
    # valid no-op members while retaining the separate stale-album blocker.
    assert "3 skipped" in backend.status
    assert "1 blocked" in backend.status


def test_include_checkboxes_refresh_the_included_review_scope(make_backend):
    backend = make_backend(make_batch_session())
    first, second = tuple(source.file_id for source in backend.session_state.groups[0].group.files)[:2]
    backend.set_included_file_ids(frozenset({first}))
    backend.setReviewScope("included")

    assert backend.scopeFileIds == [first]
    assert backend.review.index(0, 4).data() == "Local first"

    # Checkbox commands change the declared scope immediately. The table must
    # describe the same files which a subsequent review action will affect.
    backend.setIncluded(second, True)
    assert backend.review.index(0, 4).data() == "Mixed values"

    backend.setIncluded(first, False)
    assert backend.scopeFileIds == [second]
    assert backend.review.index(0, 4).data() == "Local second"

    backend.setIncluded(second, False)
    assert backend.scopeFileIds == []
    assert backend.review.rowCount() == 0
