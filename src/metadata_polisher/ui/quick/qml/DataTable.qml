import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Templates as T

// A table projects backend state. Recycled cells never own selection or inclusion.
Control {
    id: root

    enum Presentation { Standard, Albums, Files, Review }
    property int presentation: DataTable.Standard
    readonly property bool empty: table.rows === 0
    property int albumCount: table.rows
    readonly property bool albumList: presentation === DataTable.Albums && omittedColumns.includes(1)
    readonly property bool files: presentation === DataTable.Files
    readonly property bool review: presentation === DataTable.Review
    readonly property int cellPadding: review ? 18 : 8

    property alias model: table.model
    property var columnWidths: []
    property var columnTitles: model ? model.columnTitles : []
    property var hiddenColumns: []
    // Context-dependent omissions must never become saved user preferences.
    property var inactiveColumns: []
    readonly property var omittedColumns: hiddenColumns.concat(inactiveColumns)
    property var leadingColumns: []
    property int leadingValueColumn: -1
    property int subtitleColumn: -1
    property bool showFilenameWithTitle: false
    // Exact preferred widths drive responsive ordering. The TableView's
    // estimated content size can vary with whichever columns are loaded.
    property real preferredVisibleColumnsWidth: 0
    // These lists contain model column indices. Moving their visual positions
    // must not change persisted widths or the field identified by a command.
    property var columnOrder: []
    property var stretchColumns: []
    property var appliedColumnOrder: []
    property int protectedColumn: -1
    property bool compactRows: false
    property int rowHeight: subtitleColumn >= 0 && !compactRows
        ? Math.max(albumList ? 62 : metrics.trackRowHeight, Math.ceil(textMetrics.height) * 2 + (albumList ? 13 : 8))
        : Math.max(review && !compactRows ? 40 : 31, Math.ceil(textMetrics.height) + (review ? 12 : 8))
    property int headerHeight: Math.max(albumList ? 48 : 34, Math.ceil(textMetrics.height) + 8)
    property bool gridLines: true
    property bool headerBold: false
    property int headerAlignment: Qt.AlignLeft
    property bool stretchLastColumn: false
    property bool inclusionColumn: false
    property bool canToggleInclusion: inclusionColumn
    property string tableName: "Metadata fields"
    property string currentRowName: ""
    property var activationSelection: []
    // Sorting is opt-in: metadata fields keep their deliberate review order.
    // These indices are logical model columns, just like persisted widths.
    property bool sortable: false
    property int sortColumn: -1
    property bool sortDescending: false
    property var defaultSortColumns: []
    property string defaultSortLabel: ""
    property string emptyText: "No rows to display."
    property int currentRow: -1
    // Include the largest possible gutter in the minimum size, so the first
    // row always fits even when a user expands a column or unhides another.
    readonly property real horizontalScrollBarHeight: horizontalScrollBar.implicitHeight
    readonly property real minimumTableHeight: headerHeight + rowHeight + horizontalScrollBarHeight + 2

    UiMetrics { id: metrics }
    AppTheme { id: theme; target: root }
    readonly property color gridColour: theme.rowDivider
    // Resolve hover once in the viewport. Recycling or scrolling a
    // delegate under a stationary pointer must not leave a stale row.
    readonly property int hoveredRow: !bodyHover.hovered || theme.highContrast ? -1
        : Math.floor((bodyHover.point.position.y + table.contentY - table.originY) / root.rowHeight)

    signal rowSelected(string stableId, bool toggle, bool extend)
    signal cellActivated(string stableId, string value, int column)
    signal restoreActivationSelection(string stableId, var ids)
    signal contextRequested(string stableId, bool highlighted, real x, real y)
    signal valueRequested(string value)
    signal inclusionRequested(string stableId, bool included)
    signal moveExtendedRequested(int delta, bool extend, bool additive)
    signal toggleInclusionRequested()
    signal selectAllRequested()
    signal clearSelectionRequested()
    signal activateRequested()
    signal editRequested()
    signal sortRequested(int column, bool descending)
    signal restoreDefaultSortRequested()

    activeFocusOnTab: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Table
    Accessible.name: currentRowName ? tableName + ", " + currentRowName : tableName

    FontMetrics {
        id: textMetrics
        font: root.font
    }

    function scaledWidths(values) {
        return values.map(function(value) { return Math.round(value * textMetrics.advanceWidth("M") / 10); });
    }

    // Row numbers are used only to position the viewport. Commands use stable IDs.
    function revealCurrentRow() {
        if (currentRow >= 0 && currentRow < table.rows) {
            table.positionViewAtRow(currentRow, TableView.Contain);
        }
    }

    onCurrentRowChanged: Qt.callLater(revealCurrentRow)
    onOmittedColumnsChanged: {
        if (table) table.forceLayout();
        Qt.callLater(updatePreferredVisibleColumnsWidth);
    }
    onColumnWidthsChanged: {
        if (table) table.forceLayout();
        Qt.callLater(updatePreferredVisibleColumnsWidth);
    }
    onColumnOrderChanged: Qt.callLater(applyColumnOrder)
    onModelChanged: {
        if (!table || !root.review) return;

        // The review detaches while hidden, when Qt cannot polish the
        // viewport on its next frame. Release the old delegates immediately.
        // On reopening, establish the visual order before the first paint.
        table.forceLayout();
        if (!model) return;

        updatePreferredVisibleColumnsWidth();
        applyColumnOrder();
        header.forceLayout();
    }
    onStretchColumnsChanged: { if (table) table.forceLayout(); }
    onWidthChanged: { if (table && (stretchLastColumn || stretchColumns.length || leadingColumns.length)) table.forceLayout(); }
    onLeadingColumnsChanged: { if (table) table.forceLayout(); }
    onRowHeightChanged: { if (table) table.forceLayout(); }

    Component.onCompleted: Qt.callLater(applyColumnOrder)

    function applyColumnOrder() {
        if (!table || table.columns === 0) {
            return;
        }

        let order = [];

        // Ignore invalid or duplicated entries and append omitted columns.
        // This also lets a table restore optional detail columns later without
        // changing which logical columns its header menu and callbacks mean.
        for (let column of columnOrder) {
            if (Number.isInteger(column) && column >= 0 && column < table.columns
                    && order.indexOf(column) < 0) {
                order.push(column);
            }
        }

        for (let column = 0; column < table.columns; column++) {
            if (order.indexOf(column) < 0) {
                order.push(column);
            }
        }

        if (JSON.stringify(order) === JSON.stringify(appliedColumnOrder)) {
            return;
        }

        table.clearColumnReordering();
        let current = Array.from({length: table.columns}, function(_, column) { return column; });

        for (let destination = 0; destination < order.length; destination++) {
            const source = current.indexOf(order[destination]);

            if (source !== destination) {
                table.moveColumn(source, destination);
                current.splice(destination, 0, current.splice(source, 1)[0]);
            }
        }

        appliedColumnOrder = order;
        table.forceLayout();

        // An automatic layout change gives the leading columns a new meaning.
        // Reveal that context instead of keeping an offset into the old order.
        table.contentX = table.originX;
    }

    function takeFocus(reason) {
        // Qt sends no new focus event when the user changes input device
        // while staying in the same table. Keep the focus cue in sync.
        root.forceActiveFocus(reason);
        root.focusReason = reason;
    }

    function requestSort(column, reason = Qt.TabFocusReason) {
        if (!sortable) {
            return;
        }

        sortRequested(column, column === sortColumn ? !sortDescending : false);
        root.takeFocus(reason);
        Qt.callLater(revealCurrentRow);
    }

    function preferredColumnWidth(column) {
        const explicit = table.explicitColumnWidth(visualColumn(column));
        return explicit >= 36 ? explicit : (columnWidths[column] || 160);
    }

    function updatePreferredVisibleColumnsWidth() {
        if (!table || table.columns === 0) {
            return;
        }

        let total = 0;

        for (let column = 0; column < columnTitles.length; column++) {
            // Keep the breakpoint stable when an empty comparison column
            // temporarily disappears as the user moves between files.
            if (hiddenColumns.indexOf(column) < 0) {
                total += preferredColumnWidth(column);
            }
        }

        // Layout notifications also cover header dragging, whose explicit
        // widths are exposed through methods rather than bindable properties.
        // Only publish a changed total; spare stretched space is not preferred.
        if (preferredVisibleColumnsWidth !== total) {
            preferredVisibleColumnsWidth = total;
        }
    }

    function logicalColumn(visual) {
        return visual < appliedColumnOrder.length ? appliedColumnOrder[visual] : visual;
    }

    function visualColumn(logical) {
        const visual = appliedColumnOrder.indexOf(logical);
        return visual >= 0 ? visual : logical;
    }

    function stretchedValueWidth(column) {
        const explicit = table.explicitColumnWidth(visualColumn(column));

        if (explicit >= 36) {
            return explicit;
        }

        let preferredTotal = 0;
        let flexible = [];

        for (let other = 0; other < columnTitles.length; other++) {
            if (omittedColumns.indexOf(other) >= 0) {
                continue;
            }

            preferredTotal += preferredColumnWidth(other);

            if (stretchColumns.indexOf(other) >= 0 && table.explicitColumnWidth(visualColumn(other)) < 36) {
                flexible.push(other);
            }
        }

        // Reserve the compact fixed columns first, then share spare space
        // between values. User-resized columns retain their exact widths;
        // narrower windows keep the readable defaults and scroll horizontally.
        const spare = Math.max(0, table.width - preferredTotal);
        const position = flexible.indexOf(column);
        const share = position < 0 ? 0
            : Math.floor(spare * (position + 1) / flexible.length)
              - Math.floor(spare * position / flexible.length);
        return preferredColumnWidth(column) + share;
    }

    // Fit the identifying columns before the vertical scrollbar. Constrain the
    // viewport only: restoring a wider window must recover the user's widths.
    function leadingWidth(column) {
        // The file action already reserves its own scrollbar inset. Fill
        // the compact viewport so no sliver of the next filename is visible.
        const inlineFilename = files && showFilenameWithTitle && !omittedColumns.includes(1);
        const available = Math.floor(table.width - (inlineFilename ? 0 : metrics.scrollBarThickness));
        if (available <= 0 || !leadingColumns.includes(column)) return -1;

        const limit = Math.floor(available * 0.30);
        let remaining = available;
        for (const key of leadingColumns) {
            if (key === leadingValueColumn || omittedColumns.includes(key)) continue;
            const fixed = Math.min(limit, preferredColumnWidth(key));
            if (key === column) return fixed;
            remaining -= fixed;
        }

        if (inlineFilename && table.explicitColumnWidth(visualColumn(column)) < 36) {
            return remaining;
        }

        const flexible = stretchColumns.includes(column);
        const value = flexible ? stretchedValueWidth(column) : preferredColumnWidth(column);
        // In the compact review, give the spare room to Final when even the
        // next heading would be clipped. Keep all comparison columns scrollable.
        if (review && flexible && table.explicitColumnWidth(visualColumn(column)) < 36) {
            const next = columnOrder.find(key => !leadingColumns.includes(key) && !omittedColumns.includes(key));
            if (next !== undefined && remaining - value < 2 * cellPadding + textMetrics.advanceWidth(columnTitles[next])) {
                return remaining;
            }
        }

        return Math.min(value, remaining);
    }

    function storedWidths() {
        let widths = [];

        for (let column = 0; column < columnTitles.length; column++) {
            let resized = table.explicitColumnWidth(visualColumn(column));
            widths.push(resized >= 36 ? resized : (columnWidths[column] || 160));
        }

        return widths;
    }

    function resetColumns(widths, hidden) {
        table.clearColumnWidths();
        columnWidths = widths;
        hiddenColumns = hidden;
        table.forceLayout();
    }

    Keys.onPressed: function(event) {
        root.focusReason = Qt.TabFocusReason;
        const control = Boolean(event.modifiers & Qt.ControlModifier);
        const extend = Boolean(event.modifiers & Qt.ShiftModifier);
        const page = Math.max(1, Math.floor(table.height / root.rowHeight));
        let delta = null;

        if (event.key === Qt.Key_Menu
                || (event.key === Qt.Key_F10 && event.modifiers === Qt.ShiftModifier)) {
            tableNav.openColumnMenu(headerMenu, root);
            event.accepted = true;
            return;
        }

        // Keep row movement in the existing stable-ID backend commands. The
        // viewport supplies only a distance, and Shift retains the same anchor
        // used for pointer selection; write-batch membership is unaffected.
        if (event.key === Qt.Key_Up || event.key === Qt.Key_Down) {
            delta = event.key === Qt.Key_Up ? -1 : 1;
        } else if (event.key === Qt.Key_PageUp || event.key === Qt.Key_PageDown) {
            delta = event.key === Qt.Key_PageUp ? -page : page;
        } else if (control && event.key === Qt.Key_Home) {
            delta = -root.currentRow;
        } else if (control && event.key === Qt.Key_End) {
            delta = table.rows - 1 - root.currentRow;
        }

        if (delta !== null) {
            root.moveExtendedRequested(delta, extend, control && extend);
            Qt.callLater(root.revealCurrentRow);
            event.accepted = true;
        } else if (event.key === Qt.Key_Left || event.key === Qt.Key_Right) {
            tableNav.scroll((event.key === Qt.Key_Left ? -1 : 1) * root.rowHeight * 3);
            event.accepted = true;
        } else if (event.key === Qt.Key_Home || event.key === Qt.Key_End) {
            // A plain boundary key follows the current row across its columns;
            // Ctrl supplies the separate first/last-row operation above.
            tableNav.scroll(event.key === Qt.Key_Home ? -table.contentWidth : table.contentWidth);
            event.accepted = true;
        } else if (event.key === Qt.Key_Space && root.canToggleInclusion) {
            root.toggleInclusionRequested();
            event.accepted = true;
        } else if (event.key === Qt.Key_A && (event.modifiers & Qt.ControlModifier)) {
            if (event.modifiers & Qt.ShiftModifier) {
                root.clearSelectionRequested();
            } else {
                root.selectAllRequested();
            }
            event.accepted = true;
        } else if (event.key === Qt.Key_F2 && event.modifiers === Qt.NoModifier) {
            root.editRequested();
            event.accepted = true;
        } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            root.activateRequested();
            event.accepted = true;
        }
    }

    Rectangle {
        anchors.fill: parent
        color: theme.surface
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.presentation === DataTable.Standard ? 1 : 0
        spacing: 0

        HorizontalHeaderView {
            id: header

            Layout.fillWidth: true
            Layout.preferredHeight: root.headerHeight
            syncView: table
            clip: true
            interactive: false
            resizableColumns: true

            // Attach to the viewport itself, not a delegate or the moving
            // content item. Empty space must recover even an all-hidden table.
            MouseArea {
                parent: header
                anchors.fill: parent
                acceptedButtons: Qt.RightButton
                onClicked: headerMenu.popup()
            }

            delegate: Rectangle {
                id: headerCell
                required property var display
                required property int column
                readonly property int defaultPriority: root.defaultSortColumns.indexOf(column)
                readonly property bool sorted: root.sortable && (column === root.sortColumn
                    || (root.sortColumn < 0 && defaultPriority >= 0))
                readonly property string caption: root.albumList && column === 0 ? "Albums · " + root.albumCount
                    : root.files && column === 3 ? "#"
                    : root.files && column === 5 && root.omittedColumns.includes(6) && !root.compactRows
                      && !root.showFilenameWithTitle ? "Title / Artist" : display
                objectName: "sortHeader" + column

                implicitHeight: root.headerHeight
                color: headerHover.hovered && root.sortable ? theme.selection : theme.surface
                activeFocusOnTab: root.sortable
                Accessible.role: root.sortable ? Accessible.Button : Accessible.ColumnHeader
                Accessible.name: (root.albumList ? caption : display) + (sorted
                    ? (root.sortDescending ? ", descending" : ", ascending")
                      + (root.sortColumn < 0 ? ", priority " + (defaultPriority + 1) : "") : "")
                Accessible.description: root.sortable ? "Activate to sort by this column" : ""
                Accessible.onPressAction: root.requestSort(column)
                Keys.onSpacePressed: root.requestSort(column)
                Keys.onReturnPressed: root.requestSort(column)

                // Passive tap handling leaves the header's existing drag
                // gesture available for column resizing. A drag never sorts.
                TapHandler {
                    enabled: root.sortable
                    acceptedButtons: Qt.LeftButton
                    gesturePolicy: TapHandler.DragThreshold
                    onTapped: root.requestSort(headerCell.column, Qt.MouseFocusReason)
                }

                HoverHandler { id: headerHover }
                ToolTip.visible: root.sortable && headerHover.hovered
                ToolTip.delay: 900
                ToolTip.text: "Sort by " + display + (sorted && root.sortColumn < 0
                    ? " · " + root.defaultSortLabel : "")

                Label {
                    anchors.fill: parent
                    anchors.leftMargin: root.albumList ? 20 : root.cellPadding
                    anchors.rightMargin: sortIndicator.visible ? sortIndicator.width + 12 : 8
                    text: headerCell.caption
                    textFormat: Text.PlainText
                    verticalAlignment: Text.AlignVCenter
                    horizontalAlignment: root.files && headerCell.column === 0 ? Text.AlignHCenter : root.headerAlignment
                    font.weight: root.headerBold || root.albumList ? Font.DemiBold : Font.Medium
                    color: headerHover.hovered && theme.highContrast ? theme.selectedText : theme.secondary
                    elide: Text.ElideRight
                }

                Label {
                    id: sortIndicator
                    anchors.right: parent.right
                    anchors.rightMargin: 5
                    anchors.verticalCenter: parent.verticalCenter
                    visible: headerCell.sorted && (root.sortColumn >= 0 || !root.files)
                    color: theme.secondary
                    text: (root.sortDescending ? "↓" : "↑")
                        + (root.sortColumn < 0 ? headerCell.defaultPriority + 1 : "")
                    font.pixelSize: Math.max(9, textMetrics.height * 0.8)
                }

                Rectangle {
                    anchors.fill: parent
                    visible: headerCell.activeFocus
                    color: "transparent"
                    border.color: theme.accent
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            visible: theme.highContrast && (root.files || root.review)
            color: theme.divider
        }

        TableView {
            id: table

            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            reuseItems: true
            pointerNavigationEnabled: false
            keyNavigationEnabled: false
            columnSpacing: 0
            rowSpacing: 0

            HoverHandler {
                id: bodyHover
                parent: table
            }

            // Keep the readable viewport white while the frame and scrollbar
            // gutters use the window surface. An explicit parent prevents the
            // Flickable from moving this background with recycled rows.
            Rectangle {
                parent: table
                anchors.fill: parent
                z: -1
                color: root.albumList ? theme.surface : theme.base
            }

            columnWidthProvider: function(visual) {
                // Qt's sizing APIs use visual positions, while delegate roles
                // still expose model indices. Convert here so the compact
                // Status column cannot inherit a metadata value's saved width.
                const column = root.logicalColumn(visual);

                if (root.omittedColumns.includes(column)) {
                    return 0;
                }

                const leading = root.leadingWidth(column);
                if (leading >= 0) return leading;

                if (root.stretchColumns.indexOf(column) >= 0) {
                    return root.stretchedValueWidth(column);
                }

                let lastVisual = root.columnTitles.length - 1;

                while (lastVisual >= 0 && root.omittedColumns.includes(root.logicalColumn(lastVisual))) {
                    lastVisual--;
                }

                if (root.stretchLastColumn && visual === lastVisual) {
                    let previousWidth = 0;

                    for (let position = 0; position < lastVisual; position++) {
                        const other = root.logicalColumn(position);

                        if (!root.omittedColumns.includes(other)) {
                            previousWidth += root.preferredColumnWidth(other);
                        }
                    }

                    // Stretch supplies a minimum useful width, but it must
                    // not discard a user's explicit resize when Qt evaluates
                    // the provider again after a model or layout update.
                    const preferred = root.preferredColumnWidth(column);
                    return Math.max(preferred, table.width - previousWidth);
                }

                let resized = table.explicitColumnWidth(visual);
                if (resized >= 36) {
                    return resized;
                }

                return root.columnWidths[column] || 160;
            }

            rowHeightProvider: function(row) {
                return root.rowHeight;
            }

            onRowsChanged: Qt.callLater(root.revealCurrentRow)
            // Initial layout can shrink the viewport after the model has
            // positioned its selection. Keep the whole active row clickable.
            onHeightChanged: Qt.callLater(root.revealCurrentRow)
            onColumnsChanged: Qt.callLater(root.applyColumnOrder)
            onLayoutChanged: Qt.callLater(root.updatePreferredVisibleColumnsWidth)

            // The attached bar still follows TableView's content position,
            // while its visual parent is the dedicated gutter below the view.
            // Qt's style supplies the gutter's thickness.
            ScrollBar.horizontal: AppScrollBar {
                id: horizontalScrollBar
                parent: horizontalScrollGutter
                anchors.fill: parent
                policy: ScrollBar.AsNeeded
                active: true
            }
            ScrollBar.vertical: AppScrollBar { id: verticalScrollBar; policy: ScrollBar.AsNeeded; active: true }

            TableNavigation {
                id: tableNav
                viewport: table
                rowHeight: root.rowHeight
            }

            // Native wheel steps are shorter than one of the two-line rows.
            // Use the same row units for both axes, including high DPI screens.
            WheelHandler {
                target: null
                orientation: Qt.Vertical
                onWheel: function(event) {
                    // The horizontal handler already applies both components
                    // for diagonal gestures.
                    if (!event.pixelDelta.x && !event.angleDelta.x) tableNav.scrollWheel(event);
                }
            }

            delegate: Rectangle {
                id: cell

                required property int row
                required property int column
                required property string display
                required property string stableId
                required property bool highlighted
                required property var model
                readonly property bool included: column === 0 && Boolean(model.included)
                // Optional roles keep the generic table compatible with small
                // standalone models while the application supplies richer
                // explanations and semantic empty-value formatting.
                readonly property bool placeholder: !root.files && Boolean(model.placeholder)
                // A batch tooltip can contain evidence for thousands of files.
                // Only request it while the pointer is over this particular cell.
                readonly property string tooltip: cellMouse.containsMouse ? model.tooltip ?? display : ""
                readonly property string rowName: String(model.rowLabel ?? stableId)
                readonly property bool finalChanged: !root.files && column === 4 && Boolean(model.finalChanged)
                readonly property bool fileStatus: root.files && column === 1
                readonly property bool statusAccent: column === 1 && (root.files || root.review) && Boolean(model.statusAccent)
                readonly property bool fileDetail: root.files && (column === 2 || column === 3 || fileStatus)
                readonly property bool selectedContrast: highlighted && theme.highContrast
                readonly property bool hasAction: fileStatus && root.canToggleInclusion && width >= 90
                readonly property int actionInset: hasAction ? reviewAction.width + reviewAction.anchors.rightMargin + 4 : 8
                readonly property bool showStatusIcon: hasAction && width - root.cellPadding - actionInset
                    >= 21 + Math.ceil(12 * textMetrics.averageCharacterWidth)
                readonly property int rightInset: verticalScrollBar.size < 1 ? metrics.scrollBarThickness : 0
                readonly property var values: root.review ? model.tagValues ?? [] : []
                readonly property bool withFilename: column === root.subtitleColumn && root.showFilenameWithTitle
                readonly property string subtitle: column !== root.subtitleColumn || root.compactRows ? ""
                    : root.albumList ? String(model.albumDetails ?? "")
                    : withFilename ? rowName : String(model.subtitle ?? "")
                readonly property bool showInclusion: column === 0 && (root.inclusionColumn || (root.canToggleInclusion && included))
                Accessible.role: Accessible.Cell
                Accessible.name: rowName + ", " + root.columnTitles[column] + (display ? ", " + display : "")
                    + (subtitle && subtitle !== rowName ? ", " + subtitle : "")
                Accessible.description: root.albumList ? String(model.subtitle ?? "") : ""
                Accessible.selectable: true
                Accessible.selected: highlighted

                implicitWidth: 160
                implicitHeight: root.rowHeight
                // A Rectangle can inherit the application palette while its
                // labels use a style override. Keep cell colours paired.
                color: root.albumList ? theme.surface : highlighted ? theme.selection
                    : row === root.hoveredRow ? theme.rowHover : theme.base

                Rectangle {
                    visible: root.albumList
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: verticalScrollBar.size < 1 ? 18 : 10
                    anchors.topMargin: 2
                    anchors.bottomMargin: 2
                    radius: 7
                    color: cell.highlighted ? theme.selection : cellMouse.containsMouse ? theme.base : "transparent"
                }

                Rectangle {
                    id: disc
                    visible: root.albumList && cell.width >= 135
                    anchors.left: parent.left
                    anchors.leftMargin: 20
                    anchors.verticalCenter: parent.verticalCenter
                    width: 16
                    height: 16
                    radius: width / 2
                    color: "transparent"
                    border.color: cell.selectedContrast ? theme.selectedText : cell.highlighted ? theme.accent : theme.secondary
                    Rectangle {
                        anchors.centerIn: parent
                        width: 6
                        height: 6
                        radius: 3
                        color: "transparent"
                        border.color: disc.border.color
                    }
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    // A logical pixel alternates between one and two device
                    // pixels at 125% scaling, making otherwise equal rows vary.
                    height: 1 / Screen.devicePixelRatio
                    color: root.gridColour
                    visible: root.gridLines && !cell.highlighted
                }

                Rectangle {
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.left: parent.left
                    width: 3
                    color: theme.accent
                    visible: !root.albumList && cell.highlighted && root.visualColumn(cell.column) === 0
                }

                Loader {
                    active: cell.showStatusIcon
                    anchors.left: parent.left
                    anchors.leftMargin: root.cellPadding
                    anchors.verticalCenter: parent.verticalCenter
                    sourceComponent: AppIcon {
                        glyph: cell.statusAccent ? AppIcon.Ready : AppIcon.Pending
                        color: cell.selectedContrast ? theme.selectedText : cell.statusAccent ? theme.accent : theme.secondary
                    }
                }

                Column {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    readonly property int inset: root.albumList ? (disc.visible ? 46 : 18)
                        : root.cellPadding + (cell.showStatusIcon ? 21 : 0)
                    spacing: root.albumList ? 3 : 1
                    visible: !cell.showInclusion && !cell.values.length
                    Label {
                        width: parent.width
                        leftPadding: parent.inset
                        rightPadding: root.albumList ? 22 : cell.actionInset
                        text: cell.fileStatus ? cell.model.statusLabel
                            : root.files && cell.column === 3 ? cell.model.trackNumber ?? cell.display
                            : cell.withFilename && root.compactRows ? cell.rowName + "  ·  " + cell.display : cell.display
                        textFormat: Text.PlainText
                        font.weight: cell.finalChanged || cell.statusAccent || cell.column === root.subtitleColumn
                            || (root.review && cell.column === 0) ? Font.DemiBold : Font.Normal
                        font.pixelSize: root.font.pixelSize + (!cell.fileDetail && (root.albumList || root.files || root.review) ? 1 : 0)
                        color: cell.selectedContrast ? theme.selectedText
                            : cell.finalChanged || cell.statusAccent || (root.albumList && cell.highlighted) ? theme.accent
                            : cell.fileDetail || (cell.placeholder && !cell.highlighted) ? theme.secondary : theme.ink
                        elide: Text.ElideRight
                    }
                    Label {
                        width: parent.width
                        leftPadding: parent.inset
                        rightPadding: root.albumList ? 22 : 8
                        visible: text.length > 0
                        text: cell.subtitle
                        textFormat: Text.PlainText
                        color: cell.selectedContrast ? theme.selectedText : theme.secondary
                        elide: cell.withFilename ? Text.ElideMiddle : Text.ElideRight
                    }
                }

                // Bound the number of delegates by the available width. A
                // count indicates further values without losing them in the
                // tooltip, accessible text, or copyable field details.
                RowLayout {
                    anchors.left: parent.left
                    anchors.leftMargin: root.cellPadding
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    visible: cell.values.length > 0
                    spacing: 4
                    clip: true
                    readonly property int shown: Math.min(cell.values.length, Math.max(0, Math.floor(width / 58)))
                    Repeater {
                        model: parent.shown
                        TagChip {
                            required property int index
                            objectName: "reviewTagValue"
                            text: cell.values[index] ?? ""
                            maximumLineCount: 1
                            highlighted: cell.finalChanged
                            onSelection: cell.highlighted
                            Layout.minimumWidth: 0
                            // Layouts round allocations to logical pixels. At
                            // fractional DPI, rounding down elides the last
                            // letter even when the cell has room to spare.
                            Layout.maximumWidth: Math.ceil(implicitWidth) + 1
                            Layout.preferredWidth: Layout.maximumWidth
                            Layout.fillWidth: true
                        }
                    }
                    Label {
                        visible: parent.shown < cell.values.length
                        text: "+" + (cell.values.length - parent.shown)
                        color: cell.selectedContrast ? theme.selectedText : theme.secondary
                    }
                    Item { Layout.fillWidth: true }
                }

                MouseArea {
                    id: cellMouse

                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    hoverEnabled: true
                    property var selectionBeforeClick: []
                    property string clickedId: ""

                    onClicked: function(mouse) {
                        root.takeFocus(Qt.MouseFocusReason);

                        if (mouse.button === Qt.RightButton) {
                            let point = cellMouse.mapToItem(root, mouse.x, mouse.y);
                            root.contextRequested(cell.stableId, cell.highlighted, point.x, point.y);
                        } else {
                            // A plain click selects immediately. If Qt recognises
                            // its second click as activation, the review can use
                            // the batch that this same visible cell belonged to.
                            clickedId = cell.stableId;
                            selectionBeforeClick = (mouse.modifiers === Qt.NoModifier && cell.highlighted
                                && root.activationSelection.length > 1) ? root.activationSelection : [];
                            root.rowSelected(cell.stableId, Boolean(mouse.modifiers & Qt.ControlModifier),
                                             Boolean(mouse.modifiers & Qt.ShiftModifier));
                        }
                    }

                    onDoubleClicked: function(mouse) {
                        if (mouse.button === Qt.LeftButton) {
                            if (clickedId === cell.stableId && selectionBeforeClick.length > 1 && cell.column !== 0) {
                                root.restoreActivationSelection(cell.stableId, selectionBeforeClick);
                            }
                            selectionBeforeClick = [];
                            root.cellActivated(cell.stableId, cell.display, cell.column);
                        }
                    }
                }

                T.Button {
                    id: reviewAction
                    objectName: "reviewFileAction"
                    visible: cell.hasAction
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.right: parent.right
                    anchors.rightMargin: cell.width >= 145 ? 14 : 5 + cell.rightInset
                    width: 34
                    height: Math.min(34, cell.height - 2)
                    focusPolicy: Qt.NoFocus
                    hoverEnabled: true
                    Accessible.name: "Review " + cell.rowName
                    ToolTip.visible: hovered
                    ToolTip.delay: 600
                    ToolTip.text: Accessible.name
                    contentItem: Loader {
                        active: cell.hasAction
                        sourceComponent: AppIcon {
                            glyph: AppIcon.SmallChevron
                            color: cell.selectedContrast ? theme.selectedText : reviewAction.hovered ? theme.accent : theme.secondary
                        }
                    }
                    background: Rectangle {
                        radius: 5
                        color: parent.hovered && !theme.highContrast ? theme.hover : "transparent"
                    }
                    onClicked: root.cellActivated(cell.stableId, cell.display, cell.column)
                }

                T.CheckBox {
                    id: inclusionToggle
                    implicitWidth: 24
                    implicitHeight: 24
                    anchors.centerIn: parent
                    visible: cell.showInclusion
                    checked: cell.included
                    focusPolicy: Qt.NoFocus
                    Accessible.name: "Include " + cell.rowName

                    indicator: CheckIndicator { control: inclusionToggle; selected: cell.highlighted }

                    // Reading the current role avoids retaining a toggled value in
                    // a delegate that TableView may reuse for another file later.
                    nextCheckState: function() {
                        return cell.included ? Qt.Unchecked : Qt.Checked;
                    }

                    onClicked: {
                        root.takeFocus(Qt.MouseFocusReason);
                        root.inclusionRequested(cell.stableId, !cell.included);
                    }
                }

                ToolTip {
                    id: valueTip

                    visible: cell.tooltip.length > 0
                    delay: 900
                    width: Math.min(360, implicitWidth)
                    text: cell.tooltip.length > 300
                          ? cell.tooltip.slice(0, 300) + "…"
                          : cell.tooltip

                    // ToolTip is a popup; wrapping belongs to its text item.
                    contentItem: Label {
                        text: valueTip.text
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                        // Embedded newlines can make even a short string tall.
                        // Full values remain available in the details surface.
                        maximumLineCount: 12
                        elide: Text.ElideRight
                    }
                }
            }

            Label {
                // Flickable normally reparents children into its moving content
                // item, which has no height when empty. Anchor this hint to the
                // control's viewport so the header cannot clip it away.
                parent: root
                anchors.centerIn: parent
                width: Math.max(0, parent.width - 32)
                visible: root.empty
                text: root.emptyText
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
                color: palette.placeholderText
            }
        }

        Rectangle {
            id: horizontalScrollGutter
            // The vertical bar overlays the viewport, so changing its height
            // cannot change the available column width. Keep the gutter while
            // dragging even if a model refresh changes the estimated extent.
            visible: horizontalScrollBar.size < 1 || horizontalScrollBar.pressed
            Layout.fillWidth: true
            Layout.preferredHeight: root.horizontalScrollBarHeight
            Layout.minimumHeight: root.horizontalScrollBarHeight
            Layout.maximumHeight: root.horizontalScrollBarHeight
            color: horizontalScrollBar.size < 1 ? root.palette.window : root.albumList ? theme.surface : theme.base
            clip: true
        }
    }

    TableFocus {
        colours: theme
        keyboardFocus: root.visualFocus
        headerBottom: header.parent.y + header.y + header.height
    }

    Menu {
        id: headerMenu

        MenuItem {
            objectName: "restoreDefaultSortAction"
            text: root.defaultSortLabel
            visible: root.sortable && root.defaultSortLabel.length > 0
            height: visible ? implicitHeight : 0
            onTriggered: {
                root.restoreDefaultSortRequested();
                root.takeFocus(Qt.TabFocusReason);
                Qt.callLater(root.revealCurrentRow);
            }
        }

        Instantiator {
            model: root.columnTitles

            delegate: MenuItem {
                required property int index
                required property string modelData

                text: modelData
                checkable: true
                checked: !root.omittedColumns.includes(index)
                enabled: index !== root.protectedColumn && !root.inactiveColumns.includes(index)
                onTriggered: {
                    let hidden = root.hiddenColumns.slice();
                    let position = hidden.indexOf(index);

                    if (position >= 0) {
                        hidden.splice(position, 1);
                    } else {
                        hidden.push(index);
                    }

                    root.hiddenColumns = hidden;
                }
            }

            onObjectAdded: function(index, object) { headerMenu.insertItem(index + 1, object); }
            onObjectRemoved: function(index, object) { headerMenu.removeItem(object); }
        }
    }
}
