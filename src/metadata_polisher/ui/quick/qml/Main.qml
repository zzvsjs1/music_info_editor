import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQuick.Window

ApplicationWindow {
    id: window
    required property QtObject backend
    // Qt can mark both a parent window and its transient review active.
    // Only the one with keyboard focus should register their shared shortcuts.
    readonly property bool ownsShortcuts: visible && activeFocusItem !== null
    readonly property bool interactionEnabled: !backend.busy && !backend.editing
                                               && !discardDialog.visible && !backend.confirmationVisible
                                               && !backend.libraryUi.discVisible
    readonly property bool compactHeight: height < metrics.mainCompactHeight
    readonly property string loadedRoot: backend.libraryLoaded ? backend.rootPath : ""
    property bool discardCloseConfirmed: false
    property string pendingScanPath: ""
    objectName: "quickWindow"
    visible: true
    width: metrics.mainWidth
    height: metrics.mainHeight
    minimumWidth: Math.min(840, Screen.desktopAvailableWidth - metrics.screenHorizontalMargin)
    minimumHeight: Math.min(580, Screen.desktopAvailableHeight - metrics.screenVerticalMargin)
    title: "Metadata Polisher"
    color: theme.surface

    AppTheme { id: theme; target: window }

    UiMetrics {
        id: metrics
    }

    // Commands own their labels, availability and effects. Buttons and menus
    // only choose where to present them; menu snapshots add a local stale-state
    // check without disabling read-only diagnostics during a running operation.
    Action {
        id: findSelectedAction
        text: "Find Metadata for Selected"
        enabled: window.interactionEnabled && backend.lookupUi.canFind
        onTriggered: backend.lookupUi.findSelected()
    }

    Action {
        id: findAllAction
        text: "Find All Incomplete"
        enabled: window.interactionEnabled && backend.lookupUi.canFindAll
        onTriggered: backend.lookupUi.findAll()
    }

    Action {
        id: settingsAction
        text: "Settings"
        enabled: window.interactionEnabled
        onTriggered: backend.settingsUi.open()
    }

    Action {
        id: diagnosticsAction
        text: "Diagnostics…"
        onTriggered: {
            diagnosticsWindow.show();
            diagnosticsWindow.raise();
            diagnosticsWindow.requestActivate();
        }
    }

    Action {
        id: clearFileSelectionAction
        text: "Clear selection"
        enabled: window.interactionEnabled && backend.selectedFileIds.length > 0
        onTriggered: backend.clearSelection()
    }

    Action {
        id: renameFilesAction
        text: "Rename files…"
        enabled: window.interactionEnabled && backend.applyUi.canRename
        onTriggered: backend.applyUi.beginRename()
    }

    Action {
        id: splitAction
        text: "Split selected files"
        enabled: window.interactionEnabled && backend.libraryUi.canSplit
        onTriggered: backend.libraryUi.split()
    }

    Action {
        id: mergeAction
        text: "Merge groups"
        enabled: window.interactionEnabled && backend.libraryUi.canMerge
        onTriggered: backend.libraryUi.merge()
    }

    Action {
        id: discAction
        text: "Disc number…"
        enabled: window.interactionEnabled && backend.libraryUi.canDisc
        onTriggered: backend.libraryUi.beginDisc()
    }

    Action {
        id: chooseCandidateAction
        text: "Choose candidate…"
        enabled: window.interactionEnabled && backend.lookupUi.canChoose
        onTriggered: backend.lookupUi.showCandidates()
    }

    Action {
        id: mapTracksAction
        text: "Map tracks…"
        enabled: window.interactionEnabled && backend.lookupUi.canMap
        onTriggered: backend.lookupUi.beginMapping()
    }

    Action {
        id: searchTermsAction
        text: "Edit search terms…"
        enabled: window.interactionEnabled && backend.groupId.length > 0
        onTriggered: backend.lookupUi.beginSearch()
    }

    Component.onCompleted: {
        width = Math.min(metrics.mainWidth, Screen.desktopAvailableWidth - metrics.screenHorizontalMargin);
        height = Math.min(metrics.mainHeight, Screen.desktopAvailableHeight - metrics.screenVerticalMargin);
        backend.layoutUi.watchWindow(window, "MainWindow");
        albumsPane.SplitView.preferredWidth = backend.layoutUi.albumWidth || metrics.albumPaneWidth;
        groupTable.resetColumns(backend.layoutUi.columnWidths("MainWindow/groupView", groupTable.scaledWidths(metrics.albumColumns)),
                                backend.layoutUi.hiddenColumns("MainWindow/groupView", metrics.hiddenAlbumColumns));
        fileTable.resetColumns(backend.layoutUi.columnWidths("MainWindow/fileTableView", fileTable.scaledWidths(metrics.fileColumns)),
                               backend.layoutUi.hiddenColumns("MainWindow/fileTableView", metrics.hiddenFileColumns));
    }

    function captureLayout() {
        backend.layoutUi.captureWindow(window, "MainWindow");
        backend.layoutUi.setAlbumWidth(Math.round(albumsPane.width));
        backend.layoutUi.saveColumns("MainWindow/groupView", groupTable.storedWidths(), groupTable.hiddenColumns);
        backend.layoutUi.saveColumns("MainWindow/fileTableView", fileTable.storedWidths(), fileTable.hiddenColumns);
        reviewWindow.captureLayout();
    }

    function openHelp() {
        helpWindow.show();
        helpWindow.raise();
        helpWindow.requestActivate();
    }

    function requestScan() {
        pendingScanPath = folderPath.text;

        if (backend.hasPendingWork) {
            discardDialog.purpose = "scan";
            discardDialog.show();
        } else {
            backend.scan(pendingScanPath, false);
        }
    }

    function restoreLoadedPath() {
        // Browsing assigns a draft imperatively. Restore the binding as well
        // as the text, so a later successful replacement displays its new root.
        folderPath.text = Qt.binding(function() { return backend.rootPath; });
    }

    onLoadedRootChanged: restoreLoadedPath()

    function focusAlbumTracks(groupId) {
        if (!groupId.length) {
            return;
        }

        if (backend.groupId !== groupId) {
            backend.selectGroup(groupId);
        }

        if (backend.groupId === groupId && backend.files.rowCount() > 0) {
            if (!backend.selectedFileIds.length) {
                backend.moveFile(1);
            }

            fileTable.forceActiveFocus();
        }
    }

    function openReview(requireSelection = false) {
        if (backend.selectedFileIds.length) {
            backend.setReviewScope("selected");
        } else if (requireSelection) {
            return;
        }

        backend.openReview();
        if (reviewWindow.visibility === Window.Minimized) {
            reviewWindow.showNormal();
        }

        reviewWindow.raise();
        reviewWindow.requestActivate();
    }

    function resetLayout() {
        backend.layoutUi.reset();
        width = Math.min(metrics.mainWidth, Screen.desktopAvailableWidth - metrics.screenHorizontalMargin);
        height = Math.min(metrics.mainHeight, Screen.desktopAvailableHeight - metrics.screenVerticalMargin);
        albumsPane.SplitView.preferredWidth = metrics.albumPaneWidth;
        groupTable.resetColumns(groupTable.scaledWidths(metrics.albumColumns), metrics.hiddenAlbumColumns);
        fileTable.resetColumns(fileTable.scaledWidths(metrics.fileColumns), metrics.hiddenFileColumns);
        reviewWindow.resetLayout();
    }

    onClosing: function(event) {
        if (discardCloseConfirmed) {
            captureLayout();
            backend.closeReview();
            return;
        }

        if (backend.busy) {
            event.accepted = false;
            backend.cancelScan();
        } else if (backend.hasPendingWork || backend.editing) {
            event.accepted = false;
            discardDialog.purpose = "close";
            discardDialog.show();
        } else {
            captureLayout();
            backend.closeReview();
        }
    }

    Shortcut {
        sequence: "Ctrl+O"
        enabled: window.ownsShortcuts && window.interactionEnabled
        onActivated: folderDialog.open()
    }

    Shortcut {
        sequence: "F5"
        enabled: window.ownsShortcuts && window.interactionEnabled
        onActivated: window.requestScan()
    }

    Shortcut {
        sequence: "Ctrl+E"
        enabled: window.ownsShortcuts && window.interactionEnabled && backend.libraryLoaded
        onActivated: window.openReview()
    }

    Shortcut {
        sequence: "F1"
        enabled: window.ownsShortcuts && window.interactionEnabled
        onActivated: window.openHelp()
    }

    Shortcut {
        sequence: "Ctrl+L"
        enabled: window.ownsShortcuts && window.interactionEnabled && backend.lookupUi.canFind
        onActivated: backend.lookupUi.findSelected()
    }

    Shortcut {
        sequences: ["Ctrl+Return", "Ctrl+Enter"]
        enabled: window.ownsShortcuts && window.interactionEnabled && backend.applyUi.canApply
        onActivated: backend.applyUi.beginApply()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: window.compactHeight ? metrics.spacingSmall : 9
        // At minimum height, decorative margins and section gaps give space to
        // readable controls. Action groups keep their full shared spacing; the
        // diagnostic viewport and complete first table row remain available.
        spacing: window.compactHeight ? metrics.spacingCompact : metrics.spacing
        RowLayout {
            spacing: metrics.controlSpacing
            Layout.fillWidth: true
            AppTextField {
                id: folderPath
                objectName: "folderPath"
                Layout.fillWidth: true

                text: backend.rootPath
                enabled: window.interactionEnabled
                placeholderText: "Choose a music library folder"
                selectByMouse: true
                Accessible.name: "Music folder"
                onAccepted: window.requestScan()
            }

            ActionButton {
                objectName: "browseButton"
                text: "Browse"
                highlighted: !backend.libraryLoaded && !folderPath.text.trim().length
                enabled: window.interactionEnabled
                onClicked: folderDialog.open()
            }

            ActionButton {
                objectName: "scanButton"
                text: window.loadedRoot.length && folderPath.text.trim() === window.loadedRoot ? "Rescan" : "Scan"
                highlighted: !backend.libraryLoaded && folderPath.text.trim().length > 0
                enabled: window.interactionEnabled && folderPath.text.trim().length > 0
                onClicked: window.requestScan()
            }
        }

        Label {
            objectName: "loadedLibraryLabel"
            Layout.fillWidth: true
            visible: window.loadedRoot.length > 0 && folderPath.text.trim() !== window.loadedRoot
            text: "Loaded library: " + window.loadedRoot
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            Accessible.name: text
            ToolTip.visible: loadedRootHover.hovered
            ToolTip.text: text
            HoverHandler { id: loadedRootHover }
        }

        // Wrapping actions retain their full labels when larger desktop fonts
        // no longer fit a single row. The workspace receives the remaining height.
        Flow {
            Layout.fillWidth: true
            spacing: metrics.controlSpacing
            ActionButton {
                objectName: "findSelectedButton"
                highlighted: !backend.applyUi.canApply
                text: findSelectedAction.text
                enabled: findSelectedAction.enabled
                onClicked: findSelectedAction.trigger()
            }

            ActionButton {
                objectName: "findAllIncompleteButton"
                flat: true
                text: findAllAction.text
                visible: !window.compactHeight
                enabled: findAllAction.enabled
                onClicked: findAllAction.trigger()
            }

            ActionButton {
                objectName: "groupToolsButton"
                flat: true
                text: window.compactHeight ? "Library actions" : "Group tools"
                onClicked: groupMenu.popup()
            }

            RowLayout {
                spacing: metrics.controlSpacing
                visible: !window.compactHeight
                Label {
                    text: "Language:"
                }

                AppComboBox {
                    objectName: "languageCombo"
                    Layout.preferredWidth: Math.max(125, implicitWidth)
                    model: backend.lookupUi.languageChoices
                    textRole: "label"
                    valueRole: "value"
                    currentIndex: indexOfValue(backend.lookupUi.language)
                    enabled: window.interactionEnabled && backend.groupId.length > 0
                    Accessible.name: "Metadata language preference"
                    onActivated: backend.lookupUi.setLanguage(currentValue)
                }
            }

            ActionButton {
                objectName: "settingsButton"
                flat: true
                text: settingsAction.text
                visible: !window.compactHeight
                enabled: settingsAction.enabled
                onClicked: settingsAction.trigger()
            }

            ActionButton {
                objectName: "diagnosticsButton"
                flat: true
                text: diagnosticsAction.text
                visible: !window.compactHeight
                enabled: diagnosticsAction.enabled
                onClicked: diagnosticsAction.trigger()
            }
        }

        Label {
            Layout.fillWidth: true
            text: backend.providerLabel
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
        }

        SplitView {
            id: mainSplitter
            objectName: "mainSplitter"
            Layout.fillWidth: true
            Layout.fillHeight: true
            orientation: Qt.Horizontal
            handle: Rectangle { implicitWidth: 7; color: SplitHandle.hovered ? theme.accent : theme.divider }
            ColumnLayout {
                id: albumsPane
                objectName: "albumsPane"
                SplitView.preferredWidth: metrics.albumPaneWidth
                SplitView.minimumWidth: 150
                spacing: window.compactHeight ? metrics.spacingCompact : metrics.spacing
                Label {
                    text: "Albums"
                    font.bold: true
                    font.pixelSize: window.font.pixelSize + 3
                    Layout.leftMargin: 9
                    Layout.topMargin: window.compactHeight ? metrics.spacingCompact : 9
                }

                DataTable {
                    id: groupTable
                    objectName: "groupTable"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.leftMargin: 9
                    Layout.rightMargin: 9
                    Layout.bottomMargin: window.compactHeight ? metrics.spacingCompact : 9
                    model: backend.albumModel
                    sortable: backend.albumModel.sortingEnabled
                    sortColumn: backend.albumModel.sortColumnIndex
                    sortDescending: backend.albumModel.sortDescending
                    onSortRequested: function(column, descending) {
                        backend.albumModel.sortByColumn(column, descending);
                    }
                    enabled: window.interactionEnabled
                    currentRow: backend.currentGroupRow
                    columnWidths: scaledWidths(metrics.albumColumns)
                    stretchLastColumn: true
                    hiddenColumns: metrics.hiddenAlbumColumns
                    subtitleColumn: hiddenColumns.includes(1) ? 0 : -1
                    gridLines: false
                    headerBold: false
                    headerAlignment: Qt.AlignLeft
                    tableName: "Albums"
                    currentRowName: backend.currentAlbumTitle
                    emptyText: backend.libraryLoaded ? "No albums found." : "Choose a folder and scan it to see albums."
                    onRowSelected: function(id, toggle, extend) { backend.selectGroupExtended(id, toggle, extend); }
                    onCellActivated: function(id) { window.focusAlbumTracks(id); }
                    onActivateRequested: window.focusAlbumTracks(backend.groupId)
                    onMoveExtendedRequested: function(delta, extend, additive) { backend.moveGroup(delta, extend, additive); }
                    onSelectAllRequested: backend.selectAllGroups()
                    onClearSelectionRequested: backend.clearGroupSelection()
                    onContextRequested: function(id, highlighted, x, y) {
                        backend.focusContextGroup(id);
                        albumMenu.popup(groupTable, x, y);
                    }
                }
            }

            ColumnLayout {
                objectName: "filesPane"
                SplitView.fillWidth: true
                SplitView.minimumWidth: 430
                spacing: window.compactHeight ? metrics.spacingCompact : metrics.spacing
                Label {
                    text: backend.currentAlbumTitle || "Files"
                    textFormat: Text.PlainText
                    font.bold: true
                    font.pixelSize: window.font.pixelSize + 3
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.rightMargin: 9
                    Layout.leftMargin: 9
                    Layout.topMargin: window.compactHeight ? metrics.spacingCompact : 9
                }

                Flow {
                    Layout.fillWidth: true
                    Layout.leftMargin: 9
                    Layout.rightMargin: 9
                    spacing: metrics.controlSpacing
                    ActionButton {
                        objectName: "selectAllFilesButton"
                        flat: true
                        text: "Select all"
                        enabled: window.interactionEnabled && backend.groupId.length > 0 && backend.files.rowCount() > 0
                        onClicked: backend.selectAllFiles()
                    }

                    ActionButton {
                        objectName: "clearFileSelectionButton"
                        flat: true
                        text: clearFileSelectionAction.text
                        visible: !window.compactHeight
                        enabled: clearFileSelectionAction.enabled
                        onClicked: clearFileSelectionAction.trigger()
                    }

                    ActionButton {
                        objectName: "renameFilesButton"
                        text: renameFilesAction.text
                        visible: !window.compactHeight
                        enabled: renameFilesAction.enabled
                        onClicked: renameFilesAction.trigger()
                    }

                    ActionButton {
                        objectName: "openReviewButton"
                        text: "Metadata review…"
                        enabled: window.interactionEnabled && backend.libraryLoaded
                        onClicked: window.openReview()
                    }

                    ActionButton {
                        objectName: "compactFileActionsButton"
                        flat: true
                        text: "File actions"
                        visible: window.compactHeight
                        enabled: window.interactionEnabled
                        onClicked: compactFileMenu.popup()
                    }
                }

                DataTable {
                    id: fileTable
                    objectName: "fileTable"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.leftMargin: 9
                    Layout.rightMargin: 9
                    // Keep one complete row available at the supported minimum
                    // window size. Larger windows still give this table all spare
                    // space, with eight rows as the initial preferred viewport.
                    Layout.minimumHeight: minimumTableHeight
                    Layout.preferredHeight: 8 * rowHeight + headerHeight + horizontalScrollBarHeight + 2
                    enabled: window.interactionEnabled
                    model: backend.files
                    sortable: backend.files.sortingEnabled
                    sortColumn: backend.files.sortColumnIndex
                    sortDescending: backend.files.sortDescending
                    defaultSortColumns: [4, 3]
                    defaultSortLabel: "Disc / track order"
                    onSortRequested: function(column, descending) {
                        backend.files.sortByColumn(column, descending);
                    }
                    onRestoreDefaultSortRequested: backend.files.restoreDefaultSort()
                    currentRow: backend.currentFileRow
                    tableName: "Files"
                    currentRowName: backend.currentFileName
                    activationSelection: backend.selectedFileIds
                    onRestoreActivationSelection: function(id, ids) { backend.restoreActivatedFiles(id, ids); }
                    inclusionColumn: backend.canIncludeFiles
                    canToggleInclusion: backend.groupId.length > 0
                    columnWidths: scaledWidths(metrics.fileColumns)
                    hiddenColumns: metrics.hiddenFileColumns
                    columnOrder: [0, 3, 5, 2, 1, 4]
                    leadingColumns: [0, 3, 5]
                    leadingValueColumn: 5
                    stretchColumns: [5]
                    subtitleColumn: 5
                    compactRows: window.compactHeight
                    showFilenameWithTitle: width < 650
                    emptyText: backend.libraryLoaded && backend.albumModel.rowCount() > 0
                        ? "Select an album to see its files." : ""
                    onRowSelected: function(id, toggle, extend) { backend.selectFileExtended(id, toggle, extend); }
                    onCellActivated: function(id, value, column) {
                        if (column === 0) {
                            return;
                        }

                        // Activation must identify its own target: after scrolling,
                        // a preceding click may not have updated the selection.
                        // Retain a wider selection when the hit file belongs to it.
                        if (backend.selectedFileIds.indexOf(id) < 0) {
                            backend.selectFileExtended(id, false, false);
                        }

                        // A stale identity can be rejected by the backend. In that
                        // case, do not fall back to opening the previous file.
                        if (backend.selectedFileIds.indexOf(id) >= 0) {
                            window.openReview(true);
                        }
                    }
                    onContextRequested: function(id, highlighted, x, y) {
                        if (!highlighted) {
                            backend.selectFileExtended(id, false, false);
                        }

                        if (backend.selectedFileIds.indexOf(id) >= 0) {
                            fileMenu.popup(fileTable, x, y);
                        }
                    }
                    onInclusionRequested: function(id, included) { backend.setIncluded(id, included); }
                    onMoveExtendedRequested: function(delta, extend, additive) { backend.moveFileExtended(delta, extend, additive); }
                    onToggleInclusionRequested: backend.toggleSelectedIncluded()
                    onSelectAllRequested: backend.selectAllFiles()
                    onClearSelectionRequested: backend.clearSelection()
                    onActivateRequested: window.openReview(true)
                }

                Flow {
                    id: inclusionActions
                    Layout.fillWidth: true
                    Layout.leftMargin: 9
                    Layout.rightMargin: 9
                    Layout.bottomMargin: window.compactHeight ? metrics.spacingCompact : 9
                    spacing: metrics.controlSpacing

                    Label {
                        id: selectionScopeLabel
                        objectName: "selectionScopeLabel"
                        // Short command labels leave room for both counts.
                        // Wrap the commands if unusually long counts still need it.
                        readonly property bool actionsFit: implicitWidth + includeSelectedButton.implicitWidth
                            + excludeSelectedButton.implicitWidth + 2 * inclusionActions.spacing <= inclusionActions.width
                        width: actionsFit
                            ? Math.max(0, inclusionActions.width - includeSelectedButton.implicitWidth
                                - excludeSelectedButton.implicitWidth - 2 * inclusionActions.spacing)
                            : inclusionActions.width
                        height: Math.max(includeSelectedButton.implicitHeight, excludeSelectedButton.implicitHeight)
                        verticalAlignment: Text.AlignVCenter
                        text: "Highlighted " + backend.selectedFileIds.length + " · Included " + backend.includedFileIds.length
                        elide: Text.ElideRight
                        Accessible.name: text
                        ToolTip.visible: scopeHover.hovered
                        ToolTip.text: text
                        HoverHandler { id: scopeHover }
                    }

                    ActionButton {
                        id: includeSelectedButton
                        objectName: "includeSelectedButton"
                        text: window.compactHeight ? "Include" : "Add selected files"
                        Accessible.name: "Add selected files to the batch"
                        enabled: window.interactionEnabled && backend.canIncludeFiles && backend.selectedFileIds.length > 0
                        onClicked: backend.includeSelection(true)
                    }

                    ActionButton {
                        id: excludeSelectedButton
                        objectName: "excludeSelectedButton"
                        flat: true
                        text: window.compactHeight ? "Remove" : "Remove from batch"
                        Accessible.name: "Remove selected files from the batch"
                        enabled: window.interactionEnabled && backend.selectedFileIds.length > 0
                        onClicked: backend.includeSelection(false)
                    }
                }
            }
        }

        RowLayout {
            spacing: metrics.controlSpacing
            Layout.fillWidth: true
            Layout.minimumHeight: metrics.controlMinimumHeight
            Label {
                objectName: "summaryCountsLabel"
                Layout.maximumWidth: window.width * (messages.visible || backend.busy ? 0.42 : 1)
                Layout.minimumWidth: 0
                text: backend.summary
                color: theme.secondary
                elide: Text.ElideRight
                ToolTip.visible: summaryHover.hovered
                ToolTip.text: text
                HoverHandler { id: summaryHover }
            }

            ToolButton {
                id: messages
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                visible: !backend.busy && (backend.reviewMessage.length > 0 || backend.scanHasWarnings)
                checkable: true
                text: backend.reviewMessage || backend.scanSummary
                Accessible.name: (checked ? "Hide details: " : "Show details: ") + text
                ToolTip.visible: hovered
                ToolTip.text: text
                contentItem: Label {
                    text: (messages.checked ? "Hide details" : "Details") + "  ·  " + messages.text
                    textFormat: Text.PlainText
                    verticalAlignment: Text.AlignVCenter
                    maximumLineCount: 1
                    elide: Text.ElideRight
                }
                readonly property bool needsAttention: backend.scanHasWarnings || backend.progressFailed
                onNeedsAttentionChanged: checked = needsAttention
                onTextChanged: checked = needsAttention
            }
            Item { Layout.fillWidth: true; visible: !messages.visible }

            ToolButton {
                id: progressButton
                objectName: "operationStageButton"
                Layout.preferredWidth: Math.min(180, implicitWidth)
                Layout.minimumWidth: 40
                Layout.maximumWidth: 180
                text: backend.busy ? backend.progressStage : (enabled ? "Progress details…" : "")
                enabled: backend.busy || backend.progressLog.length > 0
                Accessible.name: "Progress details: " + backend.progressStage
                ToolTip.visible: hovered && enabled
                ToolTip.text: backend.busy ? "Show progress details" : backend.progressStage
                contentItem: Label {
                    text: progressButton.text
                    font: progressButton.font
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                    horizontalAlignment: Text.AlignHCenter
                }
                onClicked: backend.showProgress()
            }

            ProgressBar {
                visible: backend.busy
                Layout.preferredWidth: 140
                indeterminate: backend.progress < 0
                value: Math.max(0, backend.progress)
            }

            ActionButton {
                objectName: "cancelButton"
                text: backend.cancelling ? "Cancelling…" : "Cancel operation"
                visible: backend.busy
                enabled: backend.busy && !backend.cancelling
                onClicked: backend.cancelScan()
            }
        }

        AppScrollView {
            Layout.fillWidth: true
            Layout.minimumHeight: implicitHeight
            Layout.preferredHeight: implicitHeight
            Layout.maximumHeight: implicitHeight
            // Keep routine updates on the same line as the counts. Users can
            // expand and copy the full message without opening a new window.
            implicitHeight: Math.ceil(statusMetrics.height) * (window.compactHeight ? 1 : 2)
                + statusText.topPadding + statusText.bottomPadding + 2
            visible: messages.visible && messages.checked
            clip: true
            contentWidth: availableWidth
            FontMetrics {
                id: statusMetrics
                font: statusText.font
            }

            TextArea {
                id: statusText
                objectName: "statusText"
                text: messages.text + (backend.scanHasWarnings ? "\n" + backend.scanDetails : "")
                textFormat: TextEdit.PlainText
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.WrapAnywhere
                Accessible.name: "Workflow messages"
            }
        }

        RowLayout {
            spacing: metrics.controlSpacing
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: backend.libraryLoaded ? backend.applyUi.guidance : ""
                wrapMode: window.compactHeight ? Text.NoWrap : Text.WordWrap
                elide: window.compactHeight ? Text.ElideRight : Text.ElideNone
                Accessible.name: text
                ToolTip.visible: guidanceHover.hovered
                ToolTip.text: text
                HoverHandler { id: guidanceHover }
            }

            ActionButton {
                objectName: "applyResultsButton"
                text: "Apply results…"
                visible: backend.applyUi.hasResults
                enabled: backend.applyUi.hasResults
                onClicked: backend.applyUi.showResults()
            }

            ActionButton {
                objectName: "applySelectedButton"
                highlighted: true
                text: "Review && Apply…"
                Accessible.name: "Review & Apply"
                enabled: window.interactionEnabled && backend.applyUi.canApply
                onClicked: backend.applyUi.beginApply()
            }
        }
    }

    Menu {
        id: groupMenu
        property int snapshotRevision: backend.revision
        readonly property bool commandsCurrent: snapshotRevision === backend.revision
        onAboutToShow: snapshotRevision = backend.revision
        // Short windows retain the primary lookup action above the table.
        // Less frequent commands move here without losing their full labels.
        MenuItem {
            text: findAllAction.text
            visible: window.compactHeight
            enabled: groupMenu.commandsCurrent && findAllAction.enabled
            onTriggered: findAllAction.trigger()
        }

        Menu {
            title: "Language"
            enabled: groupMenu.commandsCurrent && window.interactionEnabled && backend.groupId.length > 0

            Repeater {
                model: backend.lookupUi.languageChoices

                MenuItem {
                    required property var modelData
                    text: modelData.label
                    checkable: true
                    checked: backend.lookupUi.language === modelData.value
                    onTriggered: backend.lookupUi.setLanguage(modelData.value)
                }
            }
        }

        MenuItem {
            text: settingsAction.text
            visible: window.compactHeight
            enabled: groupMenu.commandsCurrent && settingsAction.enabled
            onTriggered: settingsAction.trigger()
        }

        MenuItem {
            text: diagnosticsAction.text
            visible: window.compactHeight
            enabled: diagnosticsAction.enabled
            onTriggered: diagnosticsAction.trigger()
        }

        MenuSeparator { visible: window.compactHeight }

        MenuItem {
            text: splitAction.text
            enabled: groupMenu.commandsCurrent && splitAction.enabled
            onTriggered: splitAction.trigger()
        }

        MenuItem {
            text: mergeAction.text
            enabled: groupMenu.commandsCurrent && mergeAction.enabled
            onTriggered: mergeAction.trigger()
        }

        MenuItem {
            text: discAction.text
            enabled: groupMenu.commandsCurrent && discAction.enabled
            onTriggered: discAction.trigger()
        }

        MenuItem {
            text: chooseCandidateAction.text
            enabled: groupMenu.commandsCurrent && chooseCandidateAction.enabled
            onTriggered: chooseCandidateAction.trigger()
        }

        MenuItem {
            text: mapTracksAction.text
            enabled: groupMenu.commandsCurrent && mapTracksAction.enabled
            onTriggered: mapTracksAction.trigger()
        }

        MenuItem {
            text: searchTermsAction.text
            enabled: groupMenu.commandsCurrent && searchTermsAction.enabled
            onTriggered: searchTermsAction.trigger()
        }

        MenuSeparator {
        }

        MenuItem {
            text: "Reset layout"
            enabled: groupMenu.commandsCurrent && window.interactionEnabled
            onTriggered: window.resetLayout()
        }

        MenuItem {
            text: "Help and shortcuts (F1)"
            enabled: groupMenu.commandsCurrent && window.interactionEnabled
            onTriggered: window.openHelp()
        }
    }

    Menu {
        id: compactFileMenu
        property int snapshotRevision: backend.revision
        onAboutToShow: snapshotRevision = backend.revision
        enabled: snapshotRevision === backend.revision && window.interactionEnabled

        MenuItem {
            text: clearFileSelectionAction.text
            enabled: clearFileSelectionAction.enabled
            onTriggered: clearFileSelectionAction.trigger()
        }

        MenuItem {
            text: renameFilesAction.text
            enabled: renameFilesAction.enabled
            onTriggered: renameFilesAction.trigger()
        }
    }

    Menu {
        id: fileMenu
        property int snapshotRevision: backend.revision
        onAboutToShow: snapshotRevision = backend.revision
        enabled: snapshotRevision === backend.revision && window.interactionEnabled
        MenuItem {
            text: backend.selectedFileIds.length === 1 ? "1 file selected" : backend.selectedFileIds.length + " files selected"
            enabled: false
        }

        MenuSeparator {
        }

        MenuItem {
            text: "Metadata review… (Ctrl+E)"
            onTriggered: window.openReview(true)
        }

        MenuItem {
            text: renameFilesAction.text
            enabled: renameFilesAction.enabled
            onTriggered: renameFilesAction.trigger()
        }

        MenuItem {
            text: "Add selected files"
            enabled: includeSelectedButton.enabled
            onTriggered: backend.includeSelection(true)
        }

        MenuItem {
            text: "Remove from batch"
            enabled: excludeSelectedButton.enabled
            onTriggered: backend.includeSelection(false)
        }
    }

    Menu {
        id: albumMenu
        property int snapshotRevision: backend.revision
        onAboutToShow: snapshotRevision = backend.revision
        enabled: snapshotRevision === backend.revision && window.interactionEnabled
        MenuItem {
            text: backend.selectedGroupIds.length === 1 ? "1 album selected" : backend.selectedGroupIds.length + " albums selected"
            enabled: false
        }

        MenuSeparator {
        }

        MenuItem {
            text: "Find metadata (Ctrl+L)"
            enabled: findSelectedAction.enabled
            onTriggered: findSelectedAction.trigger()
        }

        MenuItem {
            text: mergeAction.text
            enabled: mergeAction.enabled
            onTriggered: mergeAction.trigger()
        }

        MenuSeparator { }
        MenuItem {
            text: backend.currentAlbumTitle
            enabled: false
        }

        MenuItem {
            text: chooseCandidateAction.text
            enabled: chooseCandidateAction.enabled
            onTriggered: chooseCandidateAction.trigger()
        }

        MenuItem {
            text: mapTracksAction.text
            enabled: mapTracksAction.enabled
            onTriggered: mapTracksAction.trigger()
        }

        MenuItem {
            text: searchTermsAction.text
            enabled: searchTermsAction.enabled
            onTriggered: searchTermsAction.trigger()
        }

        MenuItem {
            text: splitAction.text
            enabled: splitAction.enabled
            onTriggered: splitAction.trigger()
        }

        MenuItem {
            text: discAction.text
            enabled: discAction.enabled
            onTriggered: discAction.trigger()
        }
    }

    FolderDialog {
        id: folderDialog
        title: "Choose a music folder"
        onAccepted: {
            folderPath.text = backend.pathFromUrl(selectedFolder);
            window.requestScan();
        }
    }

    ReviewWindow {
        id: reviewWindow
        backend: window.backend
        onHelpRequested: window.openHelp()
    }

    ProgressWindow {
        backend: window.backend
    }

    ApplyWindows {
        backend: window.backend
    }

    CandidateWindow {
        lookup: backend.lookupUi
    }

    SearchWindow {
        lookup: backend.lookupUi
    }

    MappingWindow {
        lookup: backend.lookupUi
    }

    SettingsWindow {
        settings: backend.settingsUi
        layout: backend.layoutUi
    }

    DiagnosticsWindow {
        id: diagnosticsWindow
        backend: window.backend
    }

    HelpWindow {
        id: helpWindow
        backend: window.backend
    }

    ApplicationWindow {
        id: discardDialog
        property string purpose: "scan"
        objectName: "discardDialog"
        transientParent: window
        x: window.x + (window.width - width) / 2
        y: window.y + (window.height - height) / 2
        width: Math.min(640, Screen.desktopAvailableWidth - metrics.screenHorizontalMargin)
        height: 240
        minimumWidth: 460
        minimumHeight: 220
        modality: Qt.WindowModal
        flags: Qt.Dialog | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowCloseButtonHint
        visible: false
        title: "Discard pending review work?"
        color: palette.window
        onClosing: {
            if (purpose === "scan") {
                window.restoreLoadedPath();
            }
        }

        // A real transient window gives the warning a native title bar, close
        // button and keyboard focus. Its native close button is a safe cancel.
        onVisibleChanged: {
            if (visible) {
                // Closing the owner can leave a review window active until the
                // next event turn. Activate after the native child is exposed
                // so Escape reaches this confirmation instead of that review.
                Qt.callLater(function() {
                    if (!discardDialog.visible) {
                        return;
                    }

                    discardDialog.raise();
                    discardDialog.requestActivate();
                    cancelDiscardButton.forceActiveFocus();
                });
            }
        }

        Shortcut {
            sequences: ["Escape", "Return", "Enter"]
            // This QML object is owned by Main, while the confirmation has
            // its own native window. Scope the shortcut to the application,
            // then gate it to this active child so keyboard cancel still works.
            context: Qt.ApplicationShortcut
            enabled: discardDialog.visible && discardDialog.active
            onActivated: discardDialog.close()
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: metrics.windowMargin
            spacing: metrics.spacingLarge

            Label {
                Layout.fillWidth: true
                text: discardDialog.purpose === "scan"
                      ? "A successful scan will replace the entire library session, including review edits and inclusion choices across all albums."
                      : "Closing will discard pending review decisions and inclusion choices across the entire library."
                wrapMode: Text.WordWrap
            }

            AppScrollView {
                objectName: "discardWorkScroll"
                Layout.fillWidth: true
                Layout.minimumHeight: metrics.diagnosticHeight
                Layout.preferredHeight: metrics.diagnosticHeight
                Layout.maximumHeight: metrics.diagnosticHeight
                contentWidth: availableWidth
                clip: true

                // Counts describe the whole session even when the visible album
                // has no edits. The text remains copyable without enlarging the
                // confirmation or moving its explicit choices out of reach.
                TextArea {
                    objectName: "discardWorkDescription"
                    text: backend.pendingWorkDescription
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.WrapAnywhere
                    textFormat: TextEdit.PlainText
                    Accessible.name: "Pending work across the entire library"
                }
            }

            Item {
                Layout.fillHeight: true
            }

            RowLayout {
                spacing: metrics.controlSpacing
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignRight
                ActionButton {
                    id: cancelDiscardButton
                    objectName: "cancelDiscardButton"
                    text: "Cancel"
                    Keys.onEscapePressed: discardDialog.close()
                    Keys.onReturnPressed: discardDialog.close()
                    Keys.onEnterPressed: discardDialog.close()
                    onClicked: discardDialog.close()
                }

                ActionButton {
                    objectName: "confirmDiscardButton"
                    text: discardDialog.purpose === "scan" ? "Discard and scan" : "Discard and close"
                    onClicked: {
                        discardDialog.close();

                        if (discardDialog.purpose === "scan") {
                            backend.scan(window.pendingScanPath, true);
                        } else {
                            window.discardCloseConfirmed = true;
                            window.close();
                        }
                    }
                }
            }
        }
    }

    Dialog {
        id: confirmationDialog
        parent: Overlay.overlay
        x: (parent.width - width) / 2
        y: (parent.height - height) / 2
        width: Math.min(620, window.width - 48)
        modal: true
        visible: backend.confirmationVisible
        title: backend.confirmationTitle
        closePolicy: Popup.NoAutoClose
        onOpened: {
            window.raise();
            window.requestActivate();
            cancelConfirmationButton.forceActiveFocus();
        }
        contentItem: ColumnLayout {
            AppScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(300, confirmationText.implicitHeight + 12)
                Layout.maximumHeight: 300
                implicitHeight: Math.min(300, confirmationText.implicitHeight + 12)
                clip: true
                contentWidth: availableWidth
                TextArea {
                    id: confirmationText
                    text: backend.confirmationText
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.WrapAnywhere
                }
            }

            RowLayout {
                spacing: metrics.controlSpacing
                Layout.alignment: Qt.AlignRight
                ActionButton {
                    id: cancelConfirmationButton
                    text: "Cancel"
                    onClicked: backend.cancelConfirmation()
                }

                ActionButton {
                    text: "Continue"
                    onClicked: backend.confirmAction()
                }
            }
        }

        Shortcut {
            sequence: "Escape"
            enabled: confirmationDialog.visible
            onActivated: backend.cancelConfirmation()
        }
    }

    Dialog {
        id: discDialog
        parent: Overlay.overlay
        x: (parent.width - width) / 2
        y: (parent.height - height) / 2
        width: 380
        title: "Disc number for lookup"
        modal: true
        visible: backend.libraryUi.discVisible
        closePolicy: Popup.NoAutoClose
        onOpened: discNumber.value = backend.libraryUi.discValue
        contentItem: ColumnLayout {
            Label {
                text: "Disc number for " + backend.currentAlbumTitle
                textFormat: Text.PlainText
                Layout.fillWidth: true
                wrapMode: Text.WrapAnywhere
            }

            Label {
                Layout.fillWidth: true
                text: "Changing the disc number clears this group's candidate selection and track mapping. "
                      + "Candidate choices require review again. Manual values, Clear, Keep existing and filename choices are retained."
                wrapMode: Text.WordWrap
            }

            AppSpinBox {
                id: discNumber
                from: 0
                to: 9999
                editable: true
                textFromValue: function(value, locale) { return value === 0 ? "Auto" : String(value); }
                valueFromText: function(text, locale) { return text.toLowerCase() === "auto" ? 0 : Number(text); }
            }

            Label {
                Layout.fillWidth: true
                text: backend.libraryUi.discError
                wrapMode: Text.WordWrap
            }

            RowLayout {
                spacing: metrics.controlSpacing
                Layout.alignment: Qt.AlignRight
                ActionButton {
                    text: "Cancel"
                    onClicked: backend.libraryUi.cancelDisc()
                }

                ActionButton {
                    text: "OK"
                    onClicked: backend.libraryUi.commitDisc(discNumber.value)
                }
            }
        }

        Shortcut {
            sequence: "Escape"
            enabled: discDialog.visible
            onActivated: backend.libraryUi.cancelDisc()
        }
    }
}
