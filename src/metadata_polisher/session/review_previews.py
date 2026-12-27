"""Prepare local review snapshots and validate the complete rename destination set."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from metadata_polisher.application.changes import (
    ChangeValidationFacts,
    FileChangeSet,
    RenameDecision,
    build_change_set,
    preview_existing_filename,
    with_destination_collision,
)
from metadata_polisher.application.review import build_field_review_state
from metadata_polisher.domain.media import LocalMediaFile
from metadata_polisher.domain.metadata import MetadataField
from metadata_polisher.domain.review import FieldReviewState
from metadata_polisher.infrastructure.settings import RenameSettings
from metadata_polisher.rename.template import FilenameRenderPolicy
from metadata_polisher.rename.windows import windows_collision_key
from metadata_polisher.session.state import GroupState, ReviewedFileState, SessionState


@dataclass(frozen=True)
class ReviewFileSource:
    """Locate one stable file identity without relying on positional unpacking."""

    group: GroupState
    source: LocalMediaFile


def review_sources_by_id(state: SessionState) -> dict[str, ReviewFileSource]:
    sources: dict[str, ReviewFileSource] = {}

    for group in state.groups:
        for source in group.group.files:
            sources[source.file_id] = ReviewFileSource(group=group, source=source)

    return sources


def reviewed_files_by_id(state: SessionState) -> dict[str, ReviewedFileState]:
    """Index only published reviews, preserving the distinction from local drafts."""
    reviews: dict[str, ReviewedFileState] = {}

    for group in state.groups:
        for reviewed in group.reviewed_files:
            reviews[reviewed.file_id] = reviewed

    return reviews


def complete_reviewed_files_by_id(
    state: SessionState, file_ids: frozenset[str] | None = None,
) -> dict[str, ReviewedFileState]:
    """Include local-only files when a human command needs a complete review scope."""
    reviews: dict[str, ReviewedFileState] = {}

    for group in state.groups:
        for reviewed in complete_reviewed_files(group, file_ids):
            reviews[reviewed.file_id] = reviewed

    return reviews


def local_reviews(source: LocalMediaFile) -> ReviewedFileState:
    reviews: list[FieldReviewState] = []

    for field in MetadataField:
        reviews.append(build_field_review_state(
            field=field,
            read_state=source.read_result.field_states[field],
            existing_value=source.read_result.existing_value(field),
            proposals=(),
        ))

    return ReviewedFileState(source.file_id, reviews=tuple(reviews))


def complete_reviewed_files(
    group: GroupState, file_ids: frozenset[str] | None = None,
) -> tuple[ReviewedFileState, ...]:
    existing = {reviewed.file_id: reviewed for reviewed in group.reviewed_files}
    completed: list[ReviewedFileState] = []

    for source in group.group.files:
        if file_ids is not None and source.file_id not in file_ids:
            continue

        reviewed = existing.get(source.file_id)

        if reviewed is None or not reviewed.reviews:
            reviewed = local_reviews(source)

        completed.append(reviewed)

    return tuple(completed)


def rename_intent(reviewed: ReviewedFileState) -> RenameDecision:
    if reviewed.change_set is None:
        return RenameDecision.KEEP_FILENAME

    return reviewed.change_set.rename_decision


def scoped_change_sets(
    state: SessionState, file_ids: frozenset[str] | None = None,
) -> tuple[FileChangeSet, ...]:
    """Validate published changes against physical names and reservations in this batch."""
    return _checked_group_changes(state, state.groups, file_ids)


def _checked_group_changes(
    state: SessionState, groups: tuple[GroupState, ...], file_ids: frozenset[str] | None = None,
) -> tuple[FileChangeSet, ...]:
    batch = tuple(
        file.change_set for group in groups for file in group.reviewed_files
        if file.change_set is not None and (file_ids is None or file.file_id in file_ids)
    )
    return _checked_destinations(state, batch, batch)


def scoped_filename_previews(
    state: SessionState, file_ids: frozenset[str], included_ids: frozenset[str], settings: RenameSettings,
) -> tuple[FileChangeSet, ...]:
    """Preview local tags without publishing reviews or adding files to an Apply request."""
    if not file_ids:
        return ()

    displayed = []
    reservations = []
    policy = FilenameRenderPolicy(settings.minimum_track_digits, settings.minimum_disc_digits)

    for group in state.groups:
        if group.requires_rescan:
            continue

        by_id = {reviewed.file_id: reviewed for reviewed in group.reviewed_files}
        for source in group.group.files:
            reviewed = by_id.get(source.file_id)
            change = reviewed.change_set if reviewed is not None else None
            if source.file_id in file_ids:
                if change is None:
                    if reviewed is None or not reviewed.reviews:
                        change = preview_existing_filename(source, settings.template, policy)
                    else:
                        change = _review_change_set(source, reviewed, settings, RenameDecision.KEEP_FILENAME)

                displayed.append(change)
                reservations.append(change)
            elif source.file_id in included_ids and change is not None:
                reservations.append(change)

    return _checked_destinations(state, tuple(displayed), reservations)


def _review_change_set(
    source: LocalMediaFile, reviewed: ReviewedFileState, settings: RenameSettings, decision: RenameDecision,
) -> FileChangeSet:
    return build_change_set(
        source, reviewed.reviews, decision if settings.enabled else RenameDecision.KEEP_FILENAME,
        template=settings.template,
        rename_policy=FilenameRenderPolicy(settings.minimum_track_digits, settings.minimum_disc_digits),
        validation=ChangeValidationFacts(track_mapping_resolved=reviewed.track_mapping_resolved),
    )


def _checked_destinations(
    state: SessionState, changes: tuple[FileChangeSet, ...], reservations: Sequence[FileChangeSet],
) -> tuple[FileChangeSet, ...]:
    if not any(change.rename_preview is not None for change in changes):
        return changes

    def name_key(path: Path) -> tuple[Path, str]:
        return path.parent, windows_collision_key(path.name)

    occupied = Counter(name_key(file.path) for group in state.groups for file in group.group.files)
    occupied.update(name_key(file.path) for file in state.unsupported_files)
    occupied.update(name_key(change.rename_preview.new_path) for change in reservations
                    if change.rename_decision is RenameDecision.APPLY_RENAME and change.rename_preview is not None)

    checked = []
    for change in changes:
        preview = change.rename_preview
        if preview is not None:
            target = name_key(preview.new_path)
            # A case-only preview may occupy its own source slot. Its own queued
            # destination never counts against it, but every other owner counts.
            own_entries = int(name_key(preview.old_path) == target) + int(
                change.rename_decision is RenameDecision.APPLY_RENAME
            )
            change = with_destination_collision(change, occupied[target] > own_entries)
        checked.append(change)

    return tuple(checked)


def revalidate_review_destinations(state: SessionState) -> SessionState:
    """Refresh cross-group reservations while preserving unrelated snapshots and decisions."""
    groups = checked_review_groups(state, state.groups)
    return state if groups is state.groups else replace(state, groups=groups)


def checked_review_groups(state: SessionState, groups: tuple[GroupState, ...]) -> tuple[GroupState, ...]:
    """Check proposed reviews against the unchanged library before publishing a session."""
    # The scan owns physical names. Only the decisions in the proposed groups
    # can reserve new destinations, even when Undo affects multiple groups.
    checked = {change.file_id: change for change in _checked_group_changes(state, groups)}
    result = []
    for group in groups:
        if not any(item.change_set is not checked.get(item.file_id) for item in group.reviewed_files):
            result.append(group)
            continue

        reviews = tuple(replace(item, change_set=checked[item.file_id]) if item.change_set is not None else item
                        for item in group.reviewed_files)
        result.append(replace(group, reviewed_files=reviews, selected_metadata=None))

    if all(group is original for group, original in zip(result, groups, strict=True)):
        return groups

    return tuple(result)


def rebuild_reviewed_files(
    state: SessionState,
    group: GroupState,
    reviewed_files: Sequence[ReviewedFileState],
    rename_settings: RenameSettings,
    *,
    rename_decisions: Mapping[str, RenameDecision] | None = None,
) -> tuple[ReviewedFileState, ...]:
    """Derive all previews, then validate original and planned sibling names.

    A title edit can create or resolve a collision with another requested rename.
    The two passes use the complete destination set, rather than carrying old
    blockers into a new ChangeSet. Apply preflight checks live filesystem facts;
    this pure operation uses the directory entries already known to the session.
    """
    sources = {source.file_id: source for source in group.group.files}
    decisions = rename_decisions or {}
    preliminary: list[ReviewedFileState] = []

    # First render each file without reserving sibling destinations. Every file
    # in the second pass must see the same complete set of proposed names.
    for reviewed in reviewed_files:
        decision = decisions.get(reviewed.file_id, rename_intent(reviewed))

        source = sources[reviewed.file_id]
        derived_changes = _review_change_set(source, reviewed, rename_settings, decision)
        preliminary.append(replace(reviewed, change_set=derived_changes))

    changes = tuple(item.change_set for item in preliminary if item.change_set is not None)
    others = (item.change_set for other in state.groups if other.group.group_id != group.group.group_id
              for item in other.reviewed_files if item.change_set is not None)
    checked = _checked_destinations(state, changes, (*changes, *others))
    return tuple(replace(item, change_set=change) for item, change in zip(preliminary, checked, strict=True))
