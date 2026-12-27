"""Read-only metadata diff rows for the current review scope."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, QPersistentModelIndex, Qt, Signal

from metadata_polisher.domain.media import LocalMediaFile
from metadata_polisher.domain.metadata import FieldReadState, MetadataField, Position, metadata_value
from metadata_polisher.domain.review import FieldDecisionKind, FieldReviewState, FieldValue
from metadata_polisher.session.review_editing import AggregatedValue, AggregateValueState, aggregate_review_fields
from metadata_polisher.session.review_previews import reviewed_files_by_id
from metadata_polisher.session.state import ReviewedFileState, SessionState, VerifiedWriteReceipt

# The invalid parent is read-only and represents this flat model's root.
_ROOT_INDEX = QModelIndex()

# Keep semantic absence separate from display text: an actual title can be
# called Empty or No suggestion and must still look like ordinary metadata.
PLACEHOLDER_ROLE = Qt.ItemDataRole.UserRole + 10
FINAL_CHANGED_ROLE = Qt.ItemDataRole.UserRole + 11
TAG_VALUES_ROLE = Qt.ItemDataRole.UserRole + 12

DIFF_HEADERS = (
    "Field",
    "Status",
    "Existing",
    "Proposed",
    "Final",
    "Sources",
)

FIELD_LABELS = {
    MetadataField.TITLE: "Title",
    MetadataField.ARTISTS: "Artists",
    MetadataField.ALBUM: "Album",
    MetadataField.ALBUM_ARTISTS: "Album artists",
    MetadataField.COMPOSERS: "Composers",
    MetadataField.TRACK: "Track",
    MetadataField.DISC: "Disc",
    MetadataField.DATE: "Date",
    MetadataField.GENRES: "Genres",
}


@dataclass(frozen=True)
class DiffRow:
    """One managed field projection keyed by its MetadataField enum member."""

    field: MetadataField
    values: tuple[FieldValue, ...]
    tooltip: str
    placeholder_columns: frozenset[int] = frozenset()
    final_changed: bool = False

    def detail(self, column: int) -> str:
        return f"{DIFF_HEADERS[column]}: {format_field_value(self.values[column], detailed=True)}"

    def display(self, column: int) -> str:
        value = self.values[column]
        compact = format_field_value(value)
        # Expand only collisions. This includes not-yet-accepted proposals.
        if isinstance(value, tuple) and any(
            other != value and format_field_value(other) == compact for other in self.values[2:5]
        ):
            return format_field_value(value, detailed=True)

        return compact


def format_field_value(value: FieldValue | None, *, detailed: bool = False) -> str:
    if value is None:
        return "—"

    if isinstance(value, tuple):
        # A literal semicolon can occur inside one tag. Keep the typed values
        # until rendering so full details can distinguish it from a separator.
        if detailed:
            return json.dumps(value, ensure_ascii=False)

        return "; ".join(value) or "—"

    if isinstance(value, Position):
        if value.number is None and value.total is None:
            return "—"

        if value.total is None:
            return str(value.number) if value.number is not None else "—"

        return f"{value.number or '—'}/{value.total}"

    return value


def format_library_path(path: Path, root: Path | None) -> str:
    """Identify a file within its scanned library without hiding its directory."""
    if root is not None:
        try:
            return path.relative_to(root).as_posix()
        except ValueError:
            # Unusual imported snapshots may not share the root's path form.
            # Retain their unambiguous path rather than collapsing to a basename.
            pass

    return path.as_posix()


def _is_empty(value: FieldValue | None) -> bool:
    return value is None or value == () or value == Position() or value == ""


def _display_value(value: FieldValue | None, empty_label: str = "Empty") -> FieldValue:
    return empty_label if value is None or _is_empty(value) else value


def _existing_value(value: FieldValue | None, read_state: FieldReadState) -> FieldValue:
    # A read failure is unavailable evidence, never an empty field which could
    # safely receive an addition. Preserve this distinction in the value cell.
    if read_state in {FieldReadState.UNREADABLE, FieldReadState.UNSUPPORTED}:
        return "Unreadable" if read_state is FieldReadState.UNREADABLE else "Unsupported"

    return _display_value(value)


def _final_value(review: FieldReviewState) -> FieldValue | None:
    if review.decision is FieldDecisionKind.USE_PROPOSAL:
        return review.selected_proposal.value if review.selected_proposal is not None else None

    if review.decision is FieldDecisionKind.USE_MANUAL:
        return review.manual_value

    if review.decision is FieldDecisionKind.CLEAR:
        return None

    return review.existing_value


def _sources(review: FieldReviewState) -> str:
    proposal = review.proposals[0] if review.proposals else None

    if proposal is None:
        return "—"

    labels = tuple(
        dict.fromkeys(
            f"{member.provenance.engine_id} / {member.provenance.source_id}"
            for member in proposal.members
        )
    )

    return "; ".join(labels)


def _status(review: FieldReviewState) -> str:
    if review.read_state in {FieldReadState.UNREADABLE, FieldReadState.UNSUPPORTED}:
        return "⛔ Blocked"

    if review.requires_review:
        return "Needs review"

    # Describe the review decision rather than deriving an action from whether
    # the final value happens to equal the existing value. A deliberate edit can
    # be a semantic no-op and is still a completed review choice.
    return {
        FieldDecisionKind.USE_PROPOSAL: "Accepted",
        FieldDecisionKind.KEEP_EXISTING: "Kept",
        FieldDecisionKind.USE_MANUAL: "Edited",
        FieldDecisionKind.CLEAR: "Cleared",
        FieldDecisionKind.UNRESOLVED: "Needs review",
    }[review.decision]


def _tooltip(review: FieldReviewState) -> str:
    codes = tuple(
        dict.fromkeys(
            code.value
            for code in (
                *review.reason_codes,
                *(code for proposal in review.proposals for code in proposal.reason_codes),
                *(
                    code
                    for proposal in review.proposals
                    for member in proposal.members
                    for code in member.reason_codes
                ),
            )
        )
    )

    lines = list(codes) or ["No review reason codes."]

    # Keep the evidence attached to each proposal. A batch can contain mixed
    # suggestions, and its copyable details must explain the value before the
    # user accepts it, including which release supplied that particular text.
    for proposal in review.proposals:
        lines.append(f"Proposal: {format_field_value(proposal.value, detailed=True)} · {proposal.confidence.value}")

        for member in proposal.members:
            provenance = member.provenance
            lines.append(f"Sources: {provenance.engine_id} / {provenance.source_id}")

            if provenance.record_id is not None:
                lines.append(f"Record: {provenance.record_id}")

            if provenance.source_url is not None:
                lines.append(f"Source URL: {provenance.source_url}")

            if provenance.language is not None:
                lines.append(f"Language: {provenance.language}")

    return "\n".join(lines)


def _diff_rows(
    source: LocalMediaFile,
    reviewed: ReviewedFileState | None,
    written_files: tuple[VerifiedWriteReceipt, ...] = (),
) -> tuple[DiffRow, ...]:
    # Match the complete refreshed source, not just its reusable file ID. A receipt
    # for an older disk snapshot cannot certify the values currently on display.
    written_fields = frozenset(field for receipt in written_files if receipt.source == source
                               for field in receipt.changed_fields)
    reviews_by_field = (
        {review.field: review for review in reviewed.reviews}
        if reviewed is not None
        else {}
    )
    change_set = reviewed.change_set if reviewed is not None else None
    changed = {item.field: item.new_value for item in change_set.metadata_changes} if change_set else {}
    rows: list[DiffRow] = []

    for field in MetadataField:
        review = reviews_by_field.get(field)

        if review is None:
            read_state = source.read_result.field_states[field]
            # A latent value in the snapshot is not readable evidence when the
            # reader marked this field missing, unsupported or unreadable.
            existing = (
                metadata_value(source.read_result.metadata, field)
                if read_state is FieldReadState.PRESENT
                else None
            )
            status = {
                FieldReadState.PRESENT: "Needs review",
                FieldReadState.MISSING: "Needs review",
                FieldReadState.UNREADABLE: "✖ Unreadable",
                FieldReadState.UNSUPPORTED: "! Unsupported",
            }[read_state]
            if field in written_fields:
                status = "✓ Written"
            rows.append(
                DiffRow(
                    field,
                    (
                        FIELD_LABELS[field],
                        status,
                        _existing_value(existing, read_state),
                        "No suggestion",
                        _existing_value(existing, read_state),
                        "—",
                    ),
                    f"Read state: {read_state.value}",
                    frozenset({2, 3, 4} if read_state is FieldReadState.MISSING else {3}),
                )
            )

            continue

        recommended = review.proposals[0].value if review.proposals else None

        # Position decisions can supply only one component. The ChangeSet has
        # already resolved the retained number/total, so it is the final preview's
        # authority just as it is the writer's authority.
        final = changed.get(field, review.existing_value) if change_set else _final_value(review)

        status = _status(review)

        # A receipt describes the last verified disk result. Any pending edit or
        # unresolved review takes precedence over that historical acknowledgement.
        if field in written_fields and status == "Kept" and final == review.existing_value:
            status = "✓ Written"

        readable = review.read_state in {FieldReadState.PRESENT, FieldReadState.MISSING}
        placeholders = frozenset(
            column for column, absent in (
                (2, readable and _is_empty(review.existing_value)),
                (3, not review.proposals),
                (4, readable and _is_empty(final)),
            ) if absent
        )

        rows.append(
            DiffRow(
                field=field,
                values=(
                    FIELD_LABELS[field],
                    status,
                    _existing_value(review.existing_value, review.read_state),
                    _display_value(recommended, "No suggestion"),
                    _existing_value(final, review.read_state),
                    _sources(review),
                ),
                tooltip=f"{_tooltip(review)}\nSources: {_sources(review)}",
                placeholder_columns=placeholders,
                final_changed=field in changed,
            )
        )

    return tuple(rows)


_FIELD_ORDER = tuple(MetadataField)
type _Rows = tuple[DiffRow, ...] | Callable[[], tuple[DiffRow, ...]]


class MetadataDiffModel(QAbstractTableModel):
    """Thin six-column model preserving MetadataField declaration order."""

    proposals_changed = Signal()

    def __init__(
        self,
        source_file: LocalMediaFile | None = None,
        reviewed_file: ReviewedFileState | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        _validate_file_pair(source_file, reviewed_file)
        self._rows: _Rows = (
            _diff_rows(source_file, reviewed_file)
            if source_file is not None
            else ()
        )

    def set_file(
        self,
        source_file: LocalMediaFile | None,
        reviewed_file: ReviewedFileState | None,
        written_files: tuple[VerifiedWriteReceipt, ...] = (),
    ) -> None:
        _validate_file_pair(source_file, reviewed_file)

        self._replace_rows(
            _diff_rows(source_file, reviewed_file, written_files)
            if source_file is not None
            else ()
        )

    def set_selection(self, state: SessionState, file_ids: tuple[str, ...], *, defer: bool = False) -> None:
        # Selecting a range in Files need not build every file's evidence for
        # a closed review. Publish the fixed field identities immediately and
        # capture only this immutable snapshot until a value is actually read.
        project = partial(self._batch_rows, state, file_ids)
        self._replace_rows(project if defer else project())

    @staticmethod
    def _batch_rows(state: SessionState, file_ids: tuple[str, ...]) -> tuple[DiffRow, ...]:
        """Present heterogeneous values without manufacturing writable text."""
        aggregate = aggregate_review_fields(state, file_ids, _FIELD_ORDER)
        selected = frozenset(file_ids)
        reviews = reviewed_files_by_id(state)
        per_file = tuple(
            (
                format_library_path(source.path, state.root),
                _diff_rows(source, reviews.get(source.file_id), state.written_files),
            )
            for group in state.groups
            for source in group.group.files
            if source.file_id in selected
        )

        def display(value: AggregatedValue, *, proposed: bool = False) -> FieldValue:
            # Mixed is only a display label. The aggregate retains its typed state
            # so a batch command still resolves each file's own semantic value.
            if value.state in {AggregateValueState.MISSING, AggregateValueState.EMPTY}:
                return "No suggestion" if proposed else "Empty"

            if value.state is AggregateValueState.VALUE:
                assert value.value is not None
                return value.value

            return "Mixed values" if value.state is AggregateValueState.MIXED else value.state.value.capitalize()

        rows = []

        for index, item in enumerate(aggregate):
            statuses = dict.fromkeys(str(file_rows[index].values[1]) for _, file_rows in per_file)
            details = "\n\n".join(
                f"File: {path}\n"
                f"{file_rows[index].detail(2)}\n"
                f"{file_rows[index].detail(3)}\n"
                f"{file_rows[index].detail(4)}\n"
                f"{file_rows[index].tooltip}"
                for path, file_rows in per_file
            )
            rows.append(DiffRow(
                field=item.field,
                values=(
                    FIELD_LABELS[item.field], " / ".join(statuses), display(item.existing),
                    display(item.proposed, proposed=True), display(item.final), "Per-file sources in details",
                ),
                tooltip=details,
                placeholder_columns=frozenset(
                    column for column, value in ((2, item.existing), (3, item.proposed), (4, item.final))
                    if value.state in {AggregateValueState.MISSING, AggregateValueState.EMPTY}
                ),
                final_changed=any(file_rows[index].final_changed for _, file_rows in per_file),
            ))

        return tuple(rows)

    def _materialised_rows(self) -> tuple[DiffRow, ...]:
        if callable(self._rows):
            self._rows = self._rows()

        return self._rows

    def _replace_rows(self, rows: _Rows) -> None:
        # A populated review always has the same ordered field identities.
        # Keep their Qt indexes and delegates alive when only the values change.
        previous = self._rows
        deferred = callable(previous) or callable(rows)
        had_proposals = not deferred and self.has_proposals
        count = len(_FIELD_ORDER) if callable(rows) else len(rows)
        if self.rowCount() != count:
            self.beginResetModel()
            self._rows = rows
            self.endResetModel()
        elif callable(previous) or callable(rows):
            self._rows = rows
            self.dataChanged.emit(self.index(0, 0), self.index(count - 1, len(DIFF_HEADERS) - 1))
        else:
            self._rows = rows
            for index, (old, new) in enumerate(zip(previous, rows, strict=True)):
                if old != new:
                    self.dataChanged.emit(self.index(index, 0), self.index(index, len(DIFF_HEADERS) - 1))

        if deferred or had_proposals != self.has_proposals:
            self.proposals_changed.emit()

    @property
    def has_proposals(self) -> bool:
        return any(3 not in row.placeholder_columns for row in self._materialised_rows())

    def field_details(self, fields: tuple[MetadataField, ...]) -> str:
        """Return the highlighted rows in table order, including source evidence."""
        sections = []
        for row in self._materialised_rows():
            if row.field in fields:
                lines = [FIELD_LABELS[row.field], *(row.detail(column) for column in range(1, len(DIFF_HEADERS)))]
                sections.append("\n".join((*lines, row.tooltip)))

        return "\n\n".join(sections)

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX) -> int:
        if parent.isValid():
            return 0

        return len(_FIELD_ORDER) if callable(self._rows) else len(self._rows)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX) -> int:
        return 0 if parent.isValid() else len(DIFF_HEADERS)

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object | None:
        if (
            not index.isValid()
            or index.model() is not self
            or not 0 <= index.row() < self.rowCount()
            or not 0 <= index.column() < len(DIFF_HEADERS)
        ):
            return None

        if role == Qt.ItemDataRole.UserRole:
            return _FIELD_ORDER[index.row()]

        row = self._materialised_rows()[index.row()]

        if role in {Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole}:
            return row.display(index.column())

        if role == Qt.ItemDataRole.ToolTipRole:
            # The cell's complete text stays inspectable when the table elides
            # it, followed by the existing provenance and review diagnostics.
            return f"{row.detail(index.column())}\n{row.tooltip}"

        if role == PLACEHOLDER_ROLE:
            return index.column() in row.placeholder_columns

        if role == FINAL_CHANGED_ROLE:
            return index.column() == 4 and row.final_changed

        if role == TAG_VALUES_ROLE:
            # A semicolon can belong to a single artist. Preserve the original
            # value boundaries for the visual tags, including after batch edits.
            value = row.values[index.column()]
            return list(value) if isinstance(value, tuple) else []

        return None

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object | None:
        if role != Qt.ItemDataRole.DisplayRole:
            return None

        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(DIFF_HEADERS):
            return DIFF_HEADERS[section]

        if orientation == Qt.Orientation.Vertical and 0 <= section < self.rowCount():
            return FIELD_LABELS[_FIELD_ORDER[section]]

        return None

    def flags(self, index: QModelIndex | QPersistentModelIndex) -> Qt.ItemFlag:
        if (
            not index.isValid()
            or index.model() is not self
            or not 0 <= index.row() < self.rowCount()
            or not 0 <= index.column() < len(DIFF_HEADERS)
        ):
            return Qt.ItemFlag.NoItemFlags

        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    def setData(
        self,
        index: QModelIndex | QPersistentModelIndex,
        value: object,
        role: int = Qt.ItemDataRole.EditRole,
    ) -> bool:
        # Editing a cell cannot bypass the explicit review command and ChangeSet
        # validation path, including when Qt invokes setData programmatically.
        del index, value, role

        return False


def _validate_file_pair(
    source_file: LocalMediaFile | None,
    reviewed_file: ReviewedFileState | None,
) -> None:
    if source_file is not None and not isinstance(source_file, LocalMediaFile):
        raise TypeError("source_file must be a LocalMediaFile or None")

    if reviewed_file is not None and not isinstance(reviewed_file, ReviewedFileState):
        raise TypeError("reviewed_file must be a ReviewedFileState or None")

    if source_file is None and reviewed_file is not None:
        raise ValueError("reviewed_file requires a source_file")

    if (
        source_file is not None
        and reviewed_file is not None
        and reviewed_file.file_id != source_file.file_id
    ):
        raise ValueError("reviewed_file must belong to source_file")
