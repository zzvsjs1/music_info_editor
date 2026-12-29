import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQuick.Window

AppWindow {
    id: window
    appBar: libraryBar
    required property QtObject backend
    // Qt can mark both a parent window and its transient review active.
    // Only the one with keyboard focus should register their shared shortcuts.
    readonly property bool ownsShortcuts: visible && activeFocusItem !== null
    readonly property bool interactionEnabled: !backend.busy && !backend.editing
                                               && !discardDialog.visible && !backend.confirmationVisible
                                               && !backend.libraryUi.discVisible
    readonly property bool compactHeight: height < metrics.mainCompactHeight
    readonly property bool scanning: backend.busy && backend.progressKind === "scan"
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
    color: theme.base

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
        onTriggered: diagnosticsLoader.present()
    }

    Action {
        id: clearFileSelectionAction
        text: "Clear selection"
        enabled: window.interactionEnabled && backend.selectedFileIds.length > 0
        onTriggered: backend.clearSelection()
    }

    Action {
        id: includeFilesAction
        text: "Add selected files"
        enabled: window.interactionEnabled && backend.canIncludeFiles && backend.selectedFileIds.length > 0
        onTriggered: backend.includeSelection(true)
    }

    Action {
        id: excludeFilesAction
        text: "Remove from batch"
        enabled: window.interactionEnabled && backend.selectedFileIds.length > 0
        onTriggered: backend.includeSelection(false)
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
        helpLoader.present();
    }

    function openProgress() {
        backend.showProgress();
        if (progressWindow.visibility === Window.Minimized) {
            progressWindow.showNormal();
        }

        progressWindow.raise();
        progressWindow.requestActivate();
    }

    function requestScan() {
        pendingScanPath = libraryBar.path;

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
        libraryBar.path = Qt.binding(function() { return backend.rootPath; });
    }

    onLoadedRootChanged: restoreLoadedPath()
    onScanningChanged: {
        // A busy notification also invalidates rootPath. Keep the captured
        // draft on screen until the scan is accepted, fails or is cancelled.
        if (scanning && pendingScanPath.length) {
            libraryBar.path = pendingScanPath;
        } else if (!scanning) {
            pendingScanPath = "";
            restoreLoadedPath();
        }
    }

    function focusAlbumTracks(groupId, reason) {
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

            fileTable.takeFocus(reason);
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
        enabled: window.ownsShortcuts && findSelectedAction.enabled
        onActivated: backend.lookupUi.findSelected()
    }

    Shortcut {
        sequences: ["Ctrl+Return", "Ctrl+Enter"]
        enabled: window.ownsShortcuts && window.interactionEnabled && backend.applyUi.canApply
        onActivated: backend.applyUi.beginApply()
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        AppBar {
            id: libraryBar
            captionInset: window.captionInset
            Layout.fillWidth: true
            editable: true
            pathEnabled: window.interactionEnabled
            path: backend.rootPath
            onAccepted: window.requestScan()
            actions: [
                ActionButton {
                    objectName: "browseButton"
                    text: "Browse"
                    flat: !highlighted
                    highlighted: !backend.libraryLoaded && !libraryBar.path.trim().length
                    enabled: window.interactionEnabled
                    onClicked: folderDialog.open()
                },
                ActionButton {
                    objectName: "scanButton"
                    text: window.loadedRoot.length && libraryBar.path.trim() === window.loadedRoot ? "Rescan" : "Scan"
                    flat: !highlighted
                    highlighted: !backend.libraryLoaded && libraryBar.path.trim().length > 0
                    enabled: window.interactionEnabled && libraryBar.path.trim().length > 0
                    onClicked: window.requestScan()
                },
                ActionButton {
                    objectName: "groupToolsButton"
                    flat: true
                    text: "Library actions"
                    onClicked: groupMenu.popup(this, 0, height)
                }
            ]
        }

        Label {
            objectName: "loadedLibraryLabel"
            Layout.fillWidth: true
            visible: window.loadedRoot.length > 0 && libraryBar.path.trim() !== window.loadedRoot
            text: "Loaded library: " + window.loadedRoot
            textFormat: Text.PlainText
            padding: metrics.spacing
            leftPadding: 18
            elide: Text.ElideMiddle
            Accessible.name: text
            ToolTip.visible: loadedRootHover.hovered
            ToolTip.text: text
            HoverHandler { id: loadedRootHover }
        }

        SplitView {
            id: mainSplitter
            objectName: "mainSplitter"
            Layout.fillWidth: true
            Layout.fillHeight: true
            orientation: Qt.Horizontal
            handle: Rectangle {
                implicitWidth: 1
                // Keep the divider fine without making it a one-pixel drag target.
                containmentMask: Item { x: -3; width: 7; height: mainSplitter.height }
                color: SplitHandle.hovered || SplitHandle.pressed ? theme.accent : theme.highContrast ? theme.ink : theme.surface
            }

            ColumnLayout {
                id: albumsPane
                objectName: "albumsPane"
                SplitView.preferredWidth: metrics.albumPaneWidth
                SplitView.minimumWidth: 150
                spacing: 0

                DataTable {
                    id: groupTable
                    objectName: "groupTable"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    presentation: DataTable.Albums
                    albumCount: backend.albumCount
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
                    emptyText: backend.libraryLoaded ? "No albums found." : "Albums from your folder will appear here."
                    onRowSelected: function(id, toggle, extend) { backend.selectGroupExtended(id, toggle, extend); }
                    onCellActivated: function(id) { window.focusAlbumTracks(id, Qt.MouseFocusReason); }
                    onActivateRequested: window.focusAlbumTracks(backend.groupId, Qt.TabFocusReason)
                    onMoveExtendedRequested: function(delta, extend, additive) { backend.moveGroup(delta, extend, additive); }
                    onSelectAllRequested: backend.selectAllGroups()
                    onClearSelectionRequested: backend.clearGroupSelection()
                    onContextRequested: function(id, highlighted, x, y) {
                        backend.focusContextGroup(id);
                        albumMenu.popup(groupTable, x, y);
                    }
                }
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: providerInfo.implicitHeight + 28
                    color: theme.surface
                    ColumnLayout {
                        id: providerInfo
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.margins: 16
                        spacing: 3
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.bottomMargin: 8
                            implicitHeight: 1
                            color: theme.divider
                        }
                        Label {
                            Layout.fillWidth: true
                            text: "Metadata provider"
                            color: theme.secondary
                            elide: Text.ElideRight
                        }
                        Label {
                            Layout.fillWidth: true
                            text: backend.lookupUi.providerName
                            color: theme.ink
                            font.weight: Font.DemiBold
                            elide: Text.ElideRight
                            ToolTip.visible: providerHover.hovered
                            ToolTip.text: backend.providerLabel
                            HoverHandler { id: providerHover }
                        }
                        ToolbarSelector {
                            objectName: "languageCombo"
                            Layout.topMargin: 3
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            model: backend.lookupUi.languageChoices
                            textRole: "label"
                            valueRole: "value"
                            // indexOfValue is unavailable until the native
                            // control completes, including on the first scan.
                            currentIndex: model.findIndex(choice => choice.value === backend.lookupUi.language)
                            enabled: window.interactionEnabled && backend.groupId.length > 0
                            Accessible.name: "Metadata language preference"
                            ToolTip.visible: hovered
                            ToolTip.text: "Language: " + displayText
                            onActivated: backend.lookupUi.setLanguage(currentValue)
                        }
                    }
                }
            }

            ColumnLayout {
                id: filesPane
                objectName: "filesPane"
                SplitView.fillWidth: true
                SplitView.minimumWidth: 430
                spacing: 0
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 18
                    Layout.rightMargin: 18
                    Layout.preferredHeight: Math.max(implicitHeight + 16, window.compactHeight ? 60 : 76)
                    spacing: metrics.controlSpacing
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 3
                        Label {
                            objectName: "albumTitle"
                            text: backend.currentAlbumTitle || "Files"
                            textFormat: Text.PlainText
                            font.weight: Font.DemiBold
                            font.pixelSize: Math.max(18, window.font.pixelSize + 5)
                            color: theme.ink
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            ToolTip.visible: truncated && titleHover.hovered
                            ToolTip.text: text
                            HoverHandler { id: titleHover }
                        }
                        Label {
                            objectName: "albumDetails"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            visible: text.length > 0
                            text: backend.currentAlbumDetails
                            textFormat: Text.PlainText
                            color: theme.secondary
                            elide: Text.ElideRight
                        }
                    }

                    ActionButton {
                        objectName: "findSelectedButton"
                        glyph: filesPane.width >= 620 ? AppIcon.Search : -1
                        text: backend.selectedGroupIds.length > 1 ? "Find for selected" : "Find metadata"
                        Accessible.name: findSelectedAction.text
                        enabled: findSelectedAction.enabled
                        ToolTip.visible: hovered
                        ToolTip.text: findSelectedAction.text + " (Ctrl+L)"
                        onClicked: findSelectedAction.trigger()
                    }

                    ActionButton {
                        objectName: "openReviewButton"
                        glyph: filesPane.width >= 620 ? AppIcon.Review : -1
                        text: "Metadata review"
                        enabled: window.interactionEnabled && backend.libraryLoaded
                        onClicked: window.openReview()
                    }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: !backend.libraryLoaded
                    Column {
                        width: parent.width - 36
                        anchors.centerIn: parent
                        spacing: metrics.controlSpacing
                        visible: !backend.busy || window.scanning
                        Rectangle {
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: 64
                            height: 64
                            radius: 32
                            color: theme.selection
                            AppIcon {
                                anchors.centerIn: parent
                                glyph: AppIcon.Folder
                                color: theme.highContrast ? theme.selectedText : theme.accent
                                scale: 2
                            }
                        }
                        Label {
                            width: parent.width
                            topPadding: metrics.spacing
                            horizontalAlignment: Text.AlignHCenter
                            font.pixelSize: Math.max(18, window.font.pixelSize + 5)
                            font.weight: Font.DemiBold
                            color: theme.ink
                            text: window.scanning ? "Scanning your music folder"
                                : libraryBar.path.trim().length ? "Scan your music folder" : "Choose a music folder"
                        }
                        Label {
                            objectName: "firstScanHint"
                            width: parent.width
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.WordWrap
                            color: theme.secondary
                            text: window.scanning ? "Reading tags without changing your files."
                                : libraryBar.path.trim().length ? "Select Scan or press Enter in the folder field."
                                : "Select Browse, or paste a path above and press Enter."
                        }
                    }
                }

                DataTable {
                    id: fileTable
                    objectName: "fileTable"
                    visible: backend.libraryLoaded
                    presentation: DataTable.Files
                    Layout.fillWidth: true
                    Layout.fillHeight: true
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
                    // Once the title also identifies the file, prioritise
                    // Status and its review action over repeating that name.
                    columnOrder: showFilenameWithTitle ? [0, 3, 5, 1, 2, 4] : [0, 3, 5, 2, 1, 4]
                    leadingColumns: showFilenameWithTitle ? [0, 3, 5, 1] : [0, 3, 5]
                    leadingValueColumn: 5
                    stretchColumns: [5]
                    subtitleColumn: 5
                    compactRows: window.compactHeight
                    showFilenameWithTitle: width < preferredVisibleColumnsWidth && !hiddenColumns.includes(5)
                    emptyText: groupTable.empty ? "No files to display."
                        : backend.albumCount ? "Select an album to see its files." : "Select Unsupported files to see the list."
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

                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 18
                    Layout.rightMargin: 18
                    Layout.preferredHeight: 44
                    visible: !window.scanning
                    spacing: metrics.controlSpacing

                    Label {
                        objectName: "selectionScopeLabel"
                        Layout.minimumWidth: 0
                        Layout.maximumWidth: filesPane.width * 0.42
                        text: backend.selectedFileIds.length + " highlighted"
                            + (backend.selectedFileIds.length === 1 ? "  ·  " + backend.currentFileName : "")
                        textFormat: Text.PlainText
                        color: theme.secondary
                        elide: Text.ElideMiddle
                        Accessible.name: text
                        ToolTip.visible: scopeHover.hovered
                        ToolTip.text: text
                        HoverHandler { id: scopeHover }
                    }
                    ActionButton {
                        objectName: "compactFileActionsButton"
                        flat: true
                        text: "File actions"
                        enabled: window.interactionEnabled
                        onClicked: fileActionsMenu.popup(this, 0, 0)
                    }

                    ToolButton {
                        id: messages
                        objectName: "workflowDetailsButton"
                        Layout.minimumWidth: 0
                        visible: !backend.busy && (backend.reviewMessage.length > 0 || backend.scanHasWarnings)
                        checkable: true
                        text: backend.reviewMessage || backend.scanSummary
                        Accessible.name: (checked ? "Hide details: " : "Show details: ") + text
                        ToolTip.visible: hovered
                        ToolTip.text: text
                        contentItem: Label {
                            text: messages.checked ? "Hide details" : "Details"
                            color: theme.accent
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        readonly property bool needsAttention: backend.scanHasWarnings || backend.progressFailed
                        onNeedsAttentionChanged: checked = needsAttention
                        onTextChanged: checked = needsAttention
                        Connections {
                            target: window.backend
                            function onScanDetailsChanged() { messages.checked = messages.needsAttention; }
                        }
                    }
                    Label {
                        objectName: "summaryCountsLabel"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        horizontalAlignment: Text.AlignRight
                        // Keep feedback visible even if the details panel is
                        // closed, especially when a command cannot proceed.
                        text: backend.busy ? "" : backend.reviewMessage || (backend.libraryLoaded ? backend.scanSummary : "")
                        textFormat: Text.PlainText
                        maximumLineCount: 1
                        color: theme.secondary
                        elide: Text.ElideRight
                        ToolTip.visible: summaryHover.hovered
                        ToolTip.text: summaryHover.hovered ? text + "\n" + backend.scanSummary + "\n" + backend.summary : ""
                        HoverHandler { id: summaryHover }
                    }
                }
            }
        }

        RowLayout {
            id: operationBar
            readonly property bool inlineProgress: !backend.progressVisible || progressWindow.visibility === Window.Minimized
            spacing: metrics.spacingLarge
            Layout.fillWidth: true
            Layout.leftMargin: 18
            Layout.rightMargin: 18
            Layout.preferredHeight: Math.max(62, implicitHeight + 12)
            visible: backend.busy

            Label {
                Layout.minimumWidth: 0
                Layout.maximumWidth: window.width * 0.24
                text: backend.cancelling ? "Cancelling…" : backend.progressStage
                textFormat: Text.PlainText
                font.weight: Font.DemiBold
                color: theme.ink
                elide: Text.ElideRight
            }
            Label {
                objectName: "inlineProgressCount"
                visible: operationBar.inlineProgress && text.length > 0
                text: backend.progressCount
                color: theme.secondary
            }
            AppProgressBar {
                objectName: "inlineProgress"
                Layout.fillWidth: true
                Layout.minimumWidth: 48
                visible: operationBar.inlineProgress
                Accessible.name: backend.progressStage
                indeterminate: backend.progress < 0
                value: Math.max(0, backend.progress)
            }
            Label {
                visible: operationBar.inlineProgress && backend.progressPercent >= 0
                text: backend.progressPercent + "%"
                color: theme.ink
                font.weight: Font.DemiBold
            }
            Item { Layout.fillWidth: true; visible: !operationBar.inlineProgress }
            ActionButton {
                objectName: "operationStageButton"
                text: "Details"
                flat: true
                enabled: backend.busy || backend.progressLog.length > 0
                Accessible.name: "Progress details: " + backend.progressStage
                onClicked: window.openProgress()
            }
            ActionButton {
                objectName: "cancelButton"
                text: "Cancel"
                visible: backend.busy
                enabled: backend.busy && !backend.cancelling
                onClicked: backend.cancelScan()
            }
        }

        ScanMessages {
            backend: window.backend
            textName: "statusText"
            accessibleName: "Workflow messages"
            lines: window.compactHeight ? 1 : 2
            message: window.backend.reviewMessage
            Layout.fillWidth: true
            Layout.minimumHeight: implicitHeight
            Layout.preferredHeight: implicitHeight
            Layout.maximumHeight: implicitHeight
            visible: window.visible && messages.visible && messages.checked
        }

        Rectangle {
            Layout.fillWidth: true
            visible: !window.scanning
            implicitHeight: Math.max(62, batchActions.implicitHeight + 16)
            color: theme.surface
            Rectangle {
                width: parent.width
                height: 1
                color: theme.divider
            }
            RowLayout {
                id: batchActions
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.margins: 18
                spacing: metrics.controlSpacing
                Label {
                    visible: backend.libraryLoaded
                    text: backend.includedFileIds.length + " included"
                    font.weight: Font.DemiBold
                    font.pixelSize: window.font.pixelSize + 1
                    color: theme.ink
                }
                Label {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: !backend.libraryLoaded ? "Scanning reads tags without changing your files."
                        : backend.applyUi.canApply ? backend.changesToApplySummary : backend.applyUi.guidance
                    color: theme.secondary
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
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
                    glyph: AppIcon.Forward
                    trailingIcon: true
                    Layout.minimumWidth: 156
                    text: "Review && Apply…"
                    Accessible.name: "Review & Apply"
                    enabled: window.interactionEnabled && backend.applyUi.canApply
                    onClicked: backend.applyUi.beginApply()
                }
            }
        }
    }

    Menu {
        id: groupMenu
        property int snapshotRevision: backend.revision
        readonly property bool commandsCurrent: snapshotRevision === backend.revision
        onAboutToShow: snapshotRevision = backend.revision
        MenuItem {
            objectName: "findAllIncompleteButton"
            text: findAllAction.text
            enabled: groupMenu.commandsCurrent && findAllAction.enabled
            onTriggered: findAllAction.trigger()
        }

        MenuItem {
            objectName: "settingsButton"
            text: settingsAction.text
            enabled: groupMenu.commandsCurrent && settingsAction.enabled
            onTriggered: settingsAction.trigger()
        }

        MenuItem {
            objectName: "diagnosticsButton"
            text: diagnosticsAction.text
            enabled: diagnosticsAction.enabled
            onTriggered: diagnosticsAction.trigger()
        }

        MenuItem {
            text: "Progress details…"
            visible: backend.progressLog.length > 0
            onTriggered: window.openProgress()
        }

        MenuSeparator { }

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
        id: fileActionsMenu
        property int snapshotRevision: backend.revision
        onAboutToShow: snapshotRevision = backend.revision
        enabled: snapshotRevision === backend.revision && window.interactionEnabled

        MenuItem {
            objectName: "selectAllFilesButton"
            text: "Select all"
            enabled: backend.groupId.length > 0 && backend.files.rowCount() > 0
            onTriggered: backend.selectAllFiles()
        }
        MenuItem {
            objectName: "clearFileSelectionButton"
            text: clearFileSelectionAction.text
            enabled: clearFileSelectionAction.enabled
            onTriggered: clearFileSelectionAction.trigger()
        }
        MenuSeparator { }
        MenuItem {
            objectName: "renameFilesButton"
            text: renameFilesAction.text
            enabled: renameFilesAction.enabled
            onTriggered: renameFilesAction.trigger()
        }
        MenuItem {
            objectName: "includeSelectedButton"
            action: includeFilesAction
        }
        MenuItem {
            objectName: "excludeSelectedButton"
            action: excludeFilesAction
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

        MenuItem { action: includeFilesAction }
        MenuItem { action: excludeFilesAction }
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
            libraryBar.path = backend.pathFromUrl(selectedFolder);
            window.requestScan();
        }
    }

    ReviewWindow {
        id: reviewWindow
        backend: window.backend
        onHelpRequested: window.openHelp()
    }

    ProgressWindow {
        id: progressWindow
        backend: window.backend
    }

    ApplyWindows {
        backend: window.backend
    }

    // Load synchronously on the first request so the window can take focus
    // immediately. Keep it alive on close for its layout and subsequent opens.
    component DeferredWindow: Loader {
        property bool requested: false
        active: false
        onRequestedChanged: {
            if (requested)
                active = true;
        }

        function present() {
            active = true;
            item.show();
            item.raise();
            item.requestActivate();
        }
    }

    DeferredWindow {
        // The contact prompt can precede the first list of candidates.
        requested: backend.lookupUi.candidateVisible || backend.lookupUi.contactVisible || backend.lookupUi.whyVisible
        sourceComponent: CandidateWindow {
            transientParent: window
            lookup: window.backend.lookupUi
        }
    }

    DeferredWindow {
        requested: backend.lookupUi.searchVisible
        sourceComponent: SearchWindow {
            transientParent: window
            lookup: window.backend.lookupUi
        }
    }

    DeferredWindow {
        requested: backend.lookupUi.mappingVisible
        sourceComponent: MappingWindow {
            transientParent: window
            lookup: window.backend.lookupUi
        }
    }

    DeferredWindow {
        requested: backend.settingsUi.opened
        sourceComponent: SettingsWindow {
            transientParent: window
            settings: window.backend.settingsUi
            layout: window.backend.layoutUi
        }
    }

    DeferredWindow {
        id: diagnosticsLoader
        sourceComponent: DiagnosticsWindow {
            transientParent: window
            backend: window.backend
        }
    }

    DeferredWindow {
        id: helpLoader
        sourceComponent: HelpWindow {
            transientParent: window
            backend: window.backend
        }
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
                    text: discardDialog.visible ? backend.pendingWorkDescription : ""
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
