"""Expose QML-friendly roles around the shared table model projections."""

from typing import cast

from PySide6.QtCore import (
    Property,
    QAbstractItemModel,
    QByteArray,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
    Signal,
    Slot,
)

from metadata_polisher.domain.metadata import MetadataField
from metadata_polisher.session.state import UnsupportedSelection
from metadata_polisher.ui.models.diff_model import (
    FINAL_CHANGED_ROLE,
    PLACEHOLDER_ROLE,
    TAG_VALUES_ROLE,
    MetadataDiffModel,
)
from metadata_polisher.ui.models.file_table_model import (
    STATUS_ACCENT_ROLE,
    STATUS_LABEL_ROLE,
    TRACK_NUMBER_ROLE,
    FileTableModel,
)
from metadata_polisher.ui.models.group_model import ALBUM_DETAILS_ROLE, GroupListModel


class QuickTableModel(QSortFilterProxyModel):
    """Keep formatting and headers in the shared models; add presentation roles."""

    IDENTITY = Qt.ItemDataRole.UserRole + 1
    HIGHLIGHTED = IDENTITY + 1
    INCLUDED = IDENTITY + 2
    PLACEHOLDER = IDENTITY + 3
    ROW_LABEL = IDENTITY + 4
    SUBTITLE = IDENTITY + 5
    sortingChanged = Signal()
    proposalsChanged = Signal()

    def __init__(self, source: QAbstractItemModel, parent: QObject, *, sortable: bool = False) -> None:
        super().__init__(parent)
        self._highlighted: frozenset[str] = frozenset()
        self._visible_ids: tuple[str, ...] | None = None
        self._row_by_id: dict[str, int] = {}
        self._sortable = sortable
        self._sort_column = -1
        self._sort_descending = False
        # Explicit header sorting should not move a checkbox away from the
        # pointer as its inclusion state changes. Complete snapshot resets and
        # deliberate sort requests still apply the selected order.
        self.setDynamicSortFilter(False)
        self.setSourceModel(source)
        # Identity is immutable within a source snapshot. Only structural
        # changes and proxy reordering can move an identity to a different row.
        self.modelReset.connect(self._clear_order)
        self.layoutChanged.connect(self._clear_order)
        self.rowsInserted.connect(self._clear_order)
        self.rowsRemoved.connect(self._clear_order)
        self.rowsMoved.connect(self._clear_order)
        if isinstance(source, FileTableModel):
            source.dataChanged.connect(self._source_data_changed)
        if isinstance(source, MetadataDiffModel):
            source.proposals_changed.connect(self.proposalsChanged)
        self._apply_sort()

    def _has_proposals(self) -> bool:
        source = self.sourceModel()
        return isinstance(source, MetadataDiffModel) and source.has_proposals

    hasProposals = Property(bool, _has_proposals, notify=proposalsChanged)
    sortingEnabled = Property(bool, lambda self: self._sortable, constant=True)
    sortColumnIndex = Property(int, lambda self: self._sort_column, notify=sortingChanged)
    sortDescending = Property(bool, lambda self: self._sort_descending, notify=sortingChanged)
    sortLabel = Property(
        str,
        lambda self: (
            "Disc → Track → File" if isinstance(self.sourceModel(), FileTableModel)
            else "Original order"
        ) if self._sort_column < 0 else str(self.headerData(self._sort_column, Qt.Orientation.Horizontal)),
        notify=sortingChanged,
    )

    def _apply_sort(self) -> None:
        # Qt uses -1 to restore source order. The file default instead compares
        # a composite disc/track/name key through a real column in lessThan.
        column = self._sort_column

        if column < 0 and self._sortable and isinstance(self.sourceModel(), FileTableModel):
            column = 2

        self.invalidate()
        self.sort(column, Qt.SortOrder.DescendingOrder if self._sort_descending else Qt.SortOrder.AscendingOrder)

    @Slot(int, bool)
    def sortByColumn(self, column: int, descending: bool) -> None:
        if not self._sortable or not 0 <= column < self.columnCount():
            return

        self._sort_column = column
        self._sort_descending = descending
        self._apply_sort()
        self.sortingChanged.emit()

    @Slot()
    def restoreDefaultSort(self) -> None:
        if not self._sortable:
            return

        self._sort_column = -1
        self._sort_descending = False
        self._apply_sort()
        self.sortingChanged.emit()

    def lessThan(self, left: QModelIndex | QPersistentModelIndex, right: QModelIndex | QPersistentModelIndex) -> bool:
        source = self.sourceModel()

        if isinstance(source, FileTableModel):
            left_key = source.sort_key(left, library_order=self._sort_column < 0)
            right_key = source.sort_key(right, library_order=self._sort_column < 0)

            if left_key[0] != right_key[0] and self._sort_descending:
                # Qt reverses this comparison for descending order. Reverse
                # only the missing-value bucket here so absent numeric values
                # remain at the end in either direction, after known values.
                return left_key[0] > right_key[0]

            return left_key < right_key

        # Albums use case-insensitive labels, with their stable identity as a
        # deterministic tie breaker. Their source/session order stays intact.
        left_text, right_text = str(left.data() or ""), str(right.data() or "")

        return (left_text.casefold(), left_text, str(left.data(Qt.ItemDataRole.UserRole))) < (
            right_text.casefold(), right_text, str(right.data(Qt.ItemDataRole.UserRole)),
        )

    def _clear_order(self) -> None:
        self._visible_ids = None
        self._row_by_id.clear()

    def visible_ids(self) -> tuple[str, ...]:
        """Resolve current visual rows to stable identities for navigation."""
        if self._visible_ids is None:
            self._visible_ids = tuple(str(self.index(row, 0).data(self.IDENTITY)) for row in range(self.rowCount()))
            self._row_by_id = {key: row for row, key in enumerate(self._visible_ids)}

        return self._visible_ids

    def row_for_id(self, key: str) -> int:
        self.visible_ids()
        return self._row_by_id.get(key, -1)

    def in_visual_order(self, identities: tuple[str, ...]) -> tuple[str, ...]:
        selected = frozenset(identities)
        return tuple(key for key in self.visible_ids() if key in selected)

    def row_label(self, row: int) -> str:
        """Expose the file, album or field name even when its column is scrolled away."""
        column = 2 if isinstance(self.sourceModel(), FileTableModel) else 0
        return str(super().data(self.index(row, column), Qt.ItemDataRole.DisplayRole) or "")

    def roleNames(self) -> dict[int, QByteArray]:
        return {
            Qt.ItemDataRole.DisplayRole: QByteArray(b"display"),
            self.IDENTITY: QByteArray(b"stableId"),
            self.HIGHLIGHTED: QByteArray(b"highlighted"),
            self.INCLUDED: QByteArray(b"included"),
            self.PLACEHOLDER: QByteArray(b"placeholder"),
            self.ROW_LABEL: QByteArray(b"rowLabel"),
            self.SUBTITLE: QByteArray(b"subtitle"),
            FINAL_CHANGED_ROLE: QByteArray(b"finalChanged"),
            TAG_VALUES_ROLE: QByteArray(b"tagValues"),
            ALBUM_DETAILS_ROLE: QByteArray(b"albumDetails"),
            STATUS_LABEL_ROLE: QByteArray(b"statusLabel"),
            STATUS_ACCENT_ROLE: QByteArray(b"statusAccent"),
            TRACK_NUMBER_ROLE: QByteArray(b"trackNumber"),
            Qt.ItemDataRole.ToolTipRole: QByteArray(b"tooltip"),
        }

    # The shared source model owns labels and column order. QML must not keep a
    # second translated list which can drift from the table it actually displays.
    columnTitles = Property(
        list,
        lambda self: [str(self.headerData(column, Qt.Orientation.Horizontal)) for column in range(self.columnCount())],
        constant=True,
    )

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object | None:
        if not index.isValid():
            return None

        if role == self.ROW_LABEL:
            return self.row_label(index.row())

        if role == self.SUBTITLE:
            # Resolve the sibling in proxy order so sorting keeps each artist
            # with its title and each review status with its album.
            if isinstance(self.sourceModel(), FileTableModel) and index.column() == 5:
                return str(super().data(self.index(index.row(), 6), Qt.ItemDataRole.DisplayRole) or "")

            if isinstance(self.sourceModel(), GroupListModel) and index.column() == 0:
                return str(super().data(self.index(index.row(), 1), Qt.ItemDataRole.DisplayRole) or "")

            return ""

        if role == FINAL_CHANGED_ROLE:
            return bool(super().data(index, role))

        if role == STATUS_ACCENT_ROLE and isinstance(self.sourceModel(), MetadataDiffModel):
            # A manual edit can leave the final tag unchanged. Use the actual
            # change flag from Final instead of inferring one from the label.
            return index.column() == 1 and bool(super().data(self.index(index.row(), 4), FINAL_CHANGED_ROLE))

        if role in {self.IDENTITY, self.HIGHLIGHTED}:
            value = super().data(index, Qt.ItemDataRole.UserRole)
            identity = (
                value.value
                if isinstance(value, MetadataField)
                else "@unsupported"
                if isinstance(value, UnsupportedSelection)
                else str(value)
            )
            return identity if role == self.IDENTITY else identity in self._highlighted

        if role == self.INCLUDED:
            # The shared file model deliberately accepts Qt check states, not
            # arbitrary booleans. QML commands go through the backend instead.
            first = self.index(index.row(), 0)
            return bool(super().data(first, Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked)

        if role == self.PLACEHOLDER:
            # Sources without typed absence simply return None. This lets every
            # table share one delegate without guessing from visible strings.
            return bool(super().data(index, PLACEHOLDER_ROLE))

        if role == Qt.ItemDataRole.ToolTipRole and not isinstance(self.sourceModel(), MetadataDiffModel):
            # Library models supply row diagnostics, whereas the review model
            # already includes the cell value. Preserve complete elided library
            # names before appending those diagnostics to the shared tooltip.
            value = str(super().data(index, Qt.ItemDataRole.DisplayRole) or "")
            details = super().data(index, role)

            return f"{value}\n{details}" if details else value

        return cast(object, super().data(index, role))

    def setData(
        self,
        index: QModelIndex | QPersistentModelIndex,
        value: object,
        role: int = Qt.ItemDataRole.EditRole,
    ) -> bool:
        # A delegate must not bypass stable-ID commands or review validation.
        return False

    def set_highlighted(self, identities: frozenset[str]) -> None:
        if identities == self._highlighted:
            return

        changed = identities ^ self._highlighted
        self._highlighted = identities
        rows = [row for key in changed if (row := self.row_for_id(key)) >= 0]
        if rows:
            self._notify_rows(min(rows), max(rows), self.HIGHLIGHTED)

    def _notify_rows(self, first: int, last: int, role: int) -> None:
        self.dataChanged.emit(self.index(first, 0), self.index(last, self.columnCount() - 1), [role])

    def _source_data_changed(self, first: QModelIndex, last: QModelIndex, roles: list[int]) -> None:
        # QSortFilterProxyModel forwards the original roles. Notify the additional
        # Boolean role too, otherwise a reused checkbox can keep its old value.
        if not roles or Qt.ItemDataRole.CheckStateRole in roles:
            if first.row() == last.row():
                row = self.mapFromSource(first).row()
                if row >= 0:
                    self._notify_rows(row, row, self.INCLUDED)
            elif self.rowCount():
                # A contiguous source range need not be contiguous after a sort.
                self._notify_rows(0, self.rowCount() - 1, self.INCLUDED)
