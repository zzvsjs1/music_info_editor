"""Capture and restore bounded in-memory review actions with stale-source checks."""

from collections.abc import Callable
from dataclasses import dataclass, replace

from metadata_polisher.application.changes import RenameDecision
from metadata_polisher.application.review import require_new_candidate_decision
from metadata_polisher.domain.metadata import MetadataField
from metadata_polisher.domain.review import DecisionOrigin
from metadata_polisher.infrastructure.settings import RenameSettings
from metadata_polisher.session.review_previews import (
    checked_review_groups,
    complete_reviewed_files_by_id,
    rebuild_reviewed_files,
    rename_intent,
    review_sources_by_id,
    reviewed_files_by_id,
)
from metadata_polisher.session.state import (
    GroupState,
    ReviewedFileState,
    ReviewUndoEntry,
    ReviewUndoFile,
    SessionState,
)

REVIEW_UNDO_LIMIT = 30


@dataclass(frozen=True)
class NextReviewUndoAction:
    """Describe the usable files and history remaining after the chosen action."""

    history: tuple[ReviewUndoEntry, ...] = ()
    targets: tuple[ReviewUndoFile, ...] = ()


def record_review_action(before: SessionState, groups: tuple[GroupState, ...], *, revision: int) -> SessionState:
    """Publish one complete review action and its Undo entry as a single snapshot."""
    # Only published reviews can contribute a change. An edit to one file
    # must not build local review objects for every untouched library entry.
    published = frozenset(item.file_id for group in groups for item in group.reviewed_files)
    previous = complete_reviewed_files_by_id(before, published)
    sources = review_sources_by_id(before)
    changed: list[ReviewUndoFile] = []

    for group in groups:
        for reviewed in group.reviewed_files:
            old = previous.get(reviewed.file_id)

            if old is None:
                continue

            if reviewed.reviews == old.reviews and rename_intent(reviewed) is rename_intent(old):
                continue

            changed.append(ReviewUndoFile(sources[reviewed.file_id].source, old, reviewed))

    if not changed:
        return before

    # A multi-file action still occupies one history entry. Retain only the
    # latest actions to bound memory, independently of how many files they touch.
    entry = ReviewUndoEntry(tuple(changed))
    history = (*before.review_undo, entry)[-REVIEW_UNDO_LIMIT:]

    return replace(before, groups=groups, revision=revision, review_undo=history, _scan_origin=before)


def project_group_review_undo(
    state: SessionState,
    group: GroupState,
    rename_settings: RenameSettings,
    project: Callable[[ReviewedFileState], ReviewedFileState],
) -> tuple[ReviewUndoEntry, ...]:
    """Project both sides of each retained action onto the current provider evidence."""
    sources = {source.file_id: source for source in group.group.files}
    history: list[ReviewUndoEntry] = []
    invalidated: set[tuple[str, MetadataField]] = set()

    def project_snapshot(previous: ReviewedFileState) -> ReviewedFileState:
        projected = project(previous)
        fields = []
        for review in projected.reviews:
            key = (projected.file_id, review.field)
            if review.needs_new_candidate_decision:
                invalidated.add(key)
            elif review.decision_origin is DecisionOrigin.DEFAULT and key in invalidated:
                review = require_new_candidate_decision(review)
            fields.append(review)

        return replace(projected, reviews=tuple(fields), change_set=None)

    # Walk in Undo order, from each action's result back to its prior state.
    # An obsolete approval can cover an earlier manual edit. Undo may restore
    # that edit, but undoing it in turn must still require review of the new track.
    for entry in reversed(state.review_undo):
        retained: list[ReviewUndoFile] = []

        for item in entry.files:
            source = sources.get(item.source.file_id)

            if source is None:
                retained.append(item)
                continue

            # A new mapping or language cannot rehabilitate replaced sources or
            # a group whose filesystem state already requires a fresh scan.
            if group.requires_rescan or source != item.source:
                continue

            after = project_snapshot(item.after)
            before = project_snapshot(item.before)
            before_rename, after_rename = rename_intent(item.before), rename_intent(item.after)
            if before.reviews == after.reviews and (before_rename is after_rename or not rename_settings.enabled):
                continue

            # Render each side separately. The two snapshots belong to the same
            # file at different moments and must not reserve each other's names.
            (before,) = rebuild_reviewed_files(
                state, group, (before,), rename_settings, rename_decisions={source.file_id: before_rename},
            )
            (after,) = rebuild_reviewed_files(
                state, group, (after,), rename_settings, rename_decisions={source.file_id: after_rename},
            )
            retained.append(ReviewUndoFile(source, before, after))

        if retained:
            history.append(ReviewUndoEntry(tuple(retained)))

    return tuple(reversed(history))


def next_review_undo_action(state: SessionState) -> NextReviewUndoAction:
    """Skip stale actions and select the newest action with usable file members."""
    sources = review_sources_by_id(state)
    current = reviewed_files_by_id(state)
    history = list(state.review_undo)

    # Availability and restoration share these exact checks. A wholly stale
    # action is skipped, while unchanged members of a partial batch remain usable.
    while history:
        entry = history.pop()
        usable: list[ReviewUndoFile] = []

        for item in entry.files:
            file_id = item.source.file_id
            located = sources.get(file_id)
            live = current.get(file_id)

            if located is None or live is None:
                continue

            if located.group.requires_rescan or located.source != item.source:
                continue

            before_fields = {review.field: review for review in item.before.reviews}
            after_fields = {review.field: review for review in item.after.reviews}
            live_fields = {review.field: review for review in live.reviews}
            changed_fields = {
                field for field in before_fields if before_fields[field] != after_fields[field]
            }
            rename_changed = rename_intent(item.before) is not rename_intent(item.after)

            # The touched fields must still hold this action's output. Restoring
            # them after another decision would overwrite more recent user intent.
            if any(live_fields.get(field) != after_fields[field] for field in changed_fields):
                continue

            if rename_changed and rename_intent(live) is not rename_intent(item.after):
                continue

            usable.append(item)

        if usable:
            return NextReviewUndoAction(history=tuple(history), targets=tuple(usable))

    return NextReviewUndoAction()


def review_undo_targets(state: SessionState) -> tuple[ReviewUndoFile, ...]:
    """Describe precisely what Undo can restore, independently of UI selection."""
    if state.active_operation is not None:
        return ()

    return next_review_undo_action(state).targets


def undo_last_review_action(state: SessionState, rename_settings: RenameSettings) -> SessionState:
    """Undo one valid review action without restoring stale or already-written files."""
    if state.active_operation is not None:
        raise ValueError("Wait for the current operation before undoing review decisions.")

    if not state.review_undo:
        return state

    action = next_review_undo_action(state)

    if not action.targets:
        return replace(state, review_undo=action.history, _scan_origin=state)

    sources = review_sources_by_id(state)
    current = reviewed_files_by_id(state)
    revised: dict[str, ReviewedFileState] = {}
    renames: dict[str, RenameDecision] = {}

    for item in action.targets:
        file_id = item.source.file_id
        live = current[file_id]
        before_fields = {review.field: review for review in item.before.reviews}
        after_fields = {review.field: review for review in item.after.reviews}
        changed_fields = {
            field for field in before_fields if before_fields[field] != after_fields[field]
        }
        rename_changed = rename_intent(item.before) is not rename_intent(item.after)

        # Restore only this action's fields. Later unrelated field choices and
        # the current filename validation must survive the Undo operation.
        restored_reviews = []

        for review in live.reviews:
            restored = before_fields[review.field] if review.field in changed_fields else review
            restored_reviews.append(restored)

        revised[file_id] = replace(live, change_set=None, reviews=tuple(restored_reviews))
        renames[file_id] = rename_intent(item.before) if rename_changed else rename_intent(live)

    changed_groups = {sources[file_id].group.group.group_id for file_id in revised}
    groups: list[GroupState] = []

    for group in state.groups:
        if group.group.group_id not in changed_groups:
            groups.append(group)
            continue

        reviewed_files = tuple(revised.get(item.file_id, item) for item in group.reviewed_files)
        rebuilt = rebuild_reviewed_files(state, group, reviewed_files, rename_settings, rename_decisions=renames)
        groups.append(replace(group, selected_metadata=None, reviewed_files=rebuilt, revision=group.revision + 1))

    # Resolve reservations against the complete restored batch. Undo changes
    # decisions only and must not re-read the scanned files.
    return replace(
        state, groups=checked_review_groups(state, tuple(groups)),
        review_undo=action.history, revision=state.revision + 1, _scan_origin=state,
    )
