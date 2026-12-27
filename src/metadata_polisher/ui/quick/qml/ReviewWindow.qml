import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Templates as T
import QtQuick.Window

ApplicationWindow {
    id: reviewWindow

    required property QtObject backend
    // Qt can mark both a parent window and its transient review active.
    // Only the one with keyboard focus should register their shared shortcuts.
    readonly property bool ownsShortcuts: visible && activeFocusItem !== null
    readonly property bool interactionEnabled: visible && !backend.busy && !backend.editing
                                               && !backend.confirmationVisible && !fullValueDialog.visible
    readonly property bool multiple: backend.scopeFileIds.length > 1 || backend.selectedFields.length > 1
    readonly property bool singleFile: backend.scopeFileIds.length === 1
    readonly property bool hasProposals: visible && backend.review.hasProposals
    readonly property bool individualInclusion: singleFile && backend.reviewScope === "selected" && height >= 560
    readonly property int inset: width < 760 ? 12 : 18
    readonly property bool scanFailed: backend.progressFailed && backend.progressKind === "scan"
    property bool layoutReady: false
    property int retainedWidth: metrics.reviewWidth
    property int retainedHeight: metrics.reviewHeight
    property string filenameContext: ""
    readonly property string diagnosticContext: backend.scanSummary + backend.scanDetails
        + (scanFailed ? backend.status : "")
    onDiagnosticContextChanged: diagnosticsToggle.checked = backend.scanHasWarnings || scanFailed
    signal helpRequested()

    UiMetrics {
        id: metrics
    }

    objectName: "metadataReviewWindow"
    title: "Metadata review — Metadata Polisher"
    width: metrics.reviewWidth
    height: metrics.reviewHeight
    minimumWidth: 600
    minimumHeight: 360
    modality: Qt.NonModal
    visible: backend.reviewVisible
    color: theme.base
    AppTheme { id: theme; target: reviewWindow }

    component FileStepButton: ActionButton {
        id: stepButton
        required property bool forward
        flat: true
        implicitWidth: 42
        implicitHeight: scopeSelector.implicitHeight
        Accessible.name: forward ? "Next file" : "Previous file"
        ToolTip.visible: hovered
        ToolTip.text: forward ? "Next file (Alt+Right)" : "Previous file (Alt+Left)"
        enabled: reviewWindow.interactionEnabled && backend.canNavigate
                 && (forward ? backend.currentFileRow + 1 < backend.files.rowCount() : backend.currentFileRow > 0)
        onClicked: backend.moveFile(forward ? 1 : -1)

        contentItem: AppIcon {
            glyph: AppIcon.Chevron
            rotation: stepButton.forward ? 0 : 180
            color: !stepButton.enabled ? stepButton.palette.buttonText
                : stepButton.selected ? theme.selectedText : theme.ink
        }
    }

    component ReviewCheckBox: T.CheckBox {
        id: toggle
        spacing: metrics.controlSpacing
        padding: metrics.spacingSmall
        hoverEnabled: true
        implicitWidth: implicitContentWidth + leftPadding + rightPadding
        implicitHeight: Math.max(metrics.controlMinimumHeight, Math.max(implicitContentHeight, implicitIndicatorHeight)
                                 + topPadding + bottomPadding)
        // Both decisions may be rejected or undone. Let the backend publish
        // the new check state after it has accepted the command.
        nextCheckState: function() { return checkState; }
        indicator: CheckIndicator {
            control: toggle
            x: devicePixelLength(toggle.mirrored ? toggle.width - width - toggle.rightPadding : toggle.leftPadding)
        }
        contentItem: Label {
            leftPadding: toggle.mirrored ? 0 : toggle.implicitIndicatorWidth + toggle.spacing
            rightPadding: toggle.mirrored ? toggle.implicitIndicatorWidth + toggle.spacing : 0
            verticalAlignment: Text.AlignVCenter
            color: toggle.enabled ? theme.ink : theme.secondary
            text: toggle.text
        }
        background: Rectangle {
            radius: 5
            color: toggle.hovered ? theme.surface : "transparent"
            border.color: toggle.visualFocus ? theme.accent : "transparent"
            border.width: 2
        }
    }

    Component.onCompleted: {
        // Apply screen bounds once. A live Screen binding would reset a user's
        // size when the platform detaches and reattaches a hidden window.
        width = Math.min(metrics.reviewWidth, Screen.desktopAvailableWidth - metrics.screenHorizontalMargin);
        height = Math.min(metrics.reviewHeight, Screen.desktopAvailableHeight - metrics.screenVerticalMargin);
        backend.layoutUi.restoreWindow(reviewWindow, "MetadataReviewWindow");
        const widths = backend.layoutUi.columnWidths(
            "MainWindow/diffTableView", reviewTable.scaledWidths(metrics.reviewColumns));
        const hidden = backend.layoutUi.hiddenColumns(
            "MainWindow/diffTableView", metrics.hiddenReviewColumns).filter(function(column) {
                return column !== 0;
            });
        reviewTable.resetColumns(widths, hidden);
        layoutReady = true;
        retainedWidth = width;
        retainedHeight = height;
    }

    function captureLayout() {
        backend.layoutUi.captureWindow(reviewWindow, "MetadataReviewWindow");
        backend.layoutUi.saveColumns("MainWindow/diffTableView", reviewTable.storedWidths(), reviewTable.hiddenColumns);
    }

    onWidthChanged: {
        if (layoutReady && visible) {
            retainedWidth = width;
        }
    }

    onHeightChanged: {
        if (layoutReady && visible) {
            retainedHeight = height;
        }
    }

    onClosing: {
        retainedWidth = width;
        retainedHeight = height;
        captureLayout();
        backend.closeReview();
    }
    onVisibleChanged: {
        if (visible) {
            width = retainedWidth;
            height = retainedHeight;
            raise();
            requestActivate();
        } else if (layoutReady) {
            captureLayout();
        }
    }

    function resetLayout() {
        visibility = visible ? Window.Windowed : Window.Hidden;
        width = Math.min(metrics.reviewWidth, Screen.desktopAvailableWidth - metrics.screenHorizontalMargin);
        height = Math.min(metrics.reviewHeight, Screen.desktopAvailableHeight - metrics.screenVerticalMargin);
        retainedWidth = width;
        retainedHeight = height;
        reviewTable.resetColumns(reviewTable.scaledWidths(metrics.reviewColumns), metrics.hiddenReviewColumns);
    }

    function openDetails(value) {
        fullValueText.text = value;
        fullValueDialog.open();
    }

    Connections {
        target: backend

        function onScopeFileIdsChanged() {
            // The backend already compares stable IDs. Do not serialise the
            // whole Qt list on every field, highlight or inclusion change.
            reviewWindow.filenameContext = "";
        }

        function onChanged() {
            // Filename validation checks reservations across the library.
            // Defer that work until a review is actually requested.
            if (!backend.reviewVisible) return;

            // Reset disclosures when their subject changes, while retaining a
            // user's expansion choice during ordinary edits of the same file.
            const filenames = JSON.stringify([backend.hasFilenameSuggestion, backend.filenameNeedsAttention,
                                              backend.filenameNeedsAttention ? backend.renameValidation : ""]);

            if (filenames !== reviewWindow.filenameContext) {
                reviewWindow.filenameContext = filenames;
                filenameToggle.checked = backend.hasFilenameSuggestion || backend.filenameNeedsAttention;
            }
        }
    }

    Shortcut {
        sequence: "Escape"
        enabled: reviewWindow.ownsShortcuts && !backend.editing && !fullValueDialog.visible
        onActivated: backend.closeReview()
    }

    Shortcut {
        sequence: "F1"
        enabled: reviewWindow.ownsShortcuts && !backend.editing
        onActivated: reviewWindow.helpRequested()
    }

    Shortcut {
        sequences: [StandardKey.Undo]
        enabled: reviewWindow.ownsShortcuts && reviewWindow.interactionEnabled && backend.canUndo
        onActivated: backend.undo()
    }

    Shortcut {
        sequences: ["Ctrl+Return", "Ctrl+Enter"]
        enabled: reviewWindow.ownsShortcuts && reviewWindow.interactionEnabled && backend.applyUi.canApply
        onActivated: backend.applyUi.beginApply()
    }

    Shortcut {
        sequence: "Alt+Left"
        enabled: reviewWindow.ownsShortcuts && reviewWindow.interactionEnabled && backend.canNavigate
        onActivated: backend.moveFile(-1)
    }

    Shortcut {
        sequence: "Alt+Right"
        enabled: reviewWindow.ownsShortcuts && reviewWindow.interactionEnabled && backend.canNavigate
        onActivated: backend.moveFile(1)
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        AppBar {
            Layout.fillWidth: true
            visible: reviewWindow.height >= 620
            path: backend.libraryLoaded ? backend.rootPath : ""
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: reviewWindow.inset
            Layout.rightMargin: reviewWindow.inset
            Layout.minimumHeight: reviewWindow.height < 560 ? 60 : 76
            spacing: metrics.controlSpacing

            ActionButton {
                objectName: "returnToLibraryButton"
                visible: reviewWindow.width >= 760
                text: "Library"
                glyph: AppIcon.Back
                flat: true
                enabled: reviewWindow.interactionEnabled
                ToolTip.visible: hovered
                ToolTip.text: "Return to the library and keep review decisions (Escape)."
                onClicked: backend.closeReview()
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 3
                Label {
                    Layout.fillWidth: true
                    text: "Metadata review"
                    font.pixelSize: reviewWindow.font.pixelSize + 6
                    font.weight: Font.DemiBold
                    color: theme.ink
                    elide: Text.ElideRight
                }
                Label {
                    objectName: "reviewTargetLabel"
                    Layout.fillWidth: true
                    text: backend.reviewTargetLabel || "Select files to review their metadata."
                    textFormat: Text.PlainText
                    color: theme.secondary
                    elide: Text.ElideMiddle
                    ToolTip.visible: targetHover.hovered
                    ToolTip.text: text + "\n" + backend.reviewScopeLabel
                    HoverHandler { id: targetHover }
                }
            }

            ToolbarSelector {
                id: scopeSelector
                objectName: "reviewScopeCombo"
                Layout.minimumWidth: implicitWidth
                model: ["Selected files", "Current group", "Included files", "All library files"]
                property var keys: ["selected", "group", "included", "library"]
                currentIndex: keys.indexOf(backend.reviewScope)
                enabled: reviewWindow.interactionEnabled
                Accessible.name: "Files to review"
                onActivated: backend.setReviewScope(keys[currentIndex])
            }

            RowLayout {
                spacing: metrics.controlSpacing
                Layout.leftMargin: metrics.spacingSmall
                visible: reviewWindow.singleFile && backend.reviewScope === "selected"

                FileStepButton {
                    objectName: "previousReviewFileButton"
                    forward: false
                }
                Label {
                    objectName: "reviewFileProgress"
                    text: backend.fileProgress
                    Accessible.name: "File position: " + text
                }
                FileStepButton {
                    objectName: "nextReviewFileButton"
                    forward: true
                }
            }
        }

        AppScrollView {
            id: reviewScroll
            objectName: "reviewScrollArea"
            property bool revealDiagnostics: false
            // The footer can expand diagnostics while the viewport is still
            // showing its first row. Scroll after the layout has grown.
            onContentHeightChanged: {
                if (revealDiagnostics) {
                    revealDiagnostics = false;
                    contentItem.contentY = Math.max(0, contentHeight - availableHeight);
                }
            }
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: reviewTable.minimumTableHeight
            clip: true
            // Only the field table scrolls horizontally. Allowing the outer
            // scroll view to add its own horizontal gutter makes the Windows
            // style recalculate both scrollbar visibilities in a loop.
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            bottomPadding: 0
            rightPadding: ScrollBar.vertical.size < 1 ? effectiveScrollBarWidth : 0
            contentWidth: availableWidth

            ColumnLayout {
                width: reviewScroll.availableWidth
                // The table takes spare height. Only genuinely small windows or
                // expanded details need to scroll the surrounding review content.
                height: Math.max(reviewScroll.availableHeight, implicitHeight)
                spacing: 0

                // The scope and its exclusions matter when operating on a batch.
                // For a single local file the title already identifies the target.
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: reviewWindow.inset
                    Layout.rightMargin: reviewWindow.inset
                    Layout.bottomMargin: metrics.spacing
                    visible: reviewWindow.hasProposals || backend.reviewScope !== "selected"
                             || backend.scopeFileIds.length > 1 || reviewTable.compactColumns
                    Label {
                        Layout.fillWidth: true
                        text: backend.reviewScopeLabel + (reviewTable.compactColumns ? " · Final values first" : "")
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        color: theme.secondary
                    }
                    ActionButton {
                        objectName: "acceptSafeAdditionsButton"
                        text: "Accept safe suggestions"
                        visible: reviewWindow.hasProposals
                        enabled: reviewWindow.interactionEnabled && backend.canAcceptSafe
                        ToolTip.visible: hovered
                        ToolTip.text: "Fill only missing values with confident, non-conflicting suggestions."
                        onClicked: backend.reviewAction("accept_safe_additions")
                    }
                }

                DataTable {
                    id: reviewTable
                    objectName: "reviewTable"
                    presentation: DataTable.Review
                    // Preserve readable value widths. On a narrow viewport,
                    // bring the write result and its status next to the field;
                    // Existing and Proposed remain reachable by scrolling.
                    readonly property bool compactColumns: width < preferredVisibleColumnsWidth + 2
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 195
                    Layout.preferredHeight: 195
                    // A hidden TableView keeps its delegates and still reads
                    // each role on dataChanged. Detach it until review opens,
                    // retaining the column definitions for layout persistence.
                    model: reviewWindow.visible ? backend.review : null
                    columnTitles: backend.review.columnTitles
                    enabled: reviewWindow.interactionEnabled
                    currentRow: backend.currentFieldRow
                    columnWidths: scaledWidths(metrics.reviewColumns)
                    columnOrder: compactColumns ? [0, 4, 1, 2, 3, 5] : [0, 2, 3, 4, 1, 5]
                    inactiveColumns: reviewWindow.hasProposals ? [] : [3]
                    leadingColumns: compactColumns ? [0, 4, 1] : []
                    leadingValueColumn: 4
                    stretchColumns: columnWidths[4] > scaledWidths(metrics.reviewColumns)[4] ? [2, 3]
                        : compactColumns || reviewWindow.hasProposals ? [2, 3, 4] : [0, 2, 4, 1]
                    hiddenColumns: metrics.hiddenReviewColumns
                    protectedColumn: 0
                    emptyText: "Select one or more files to inspect their metadata."

                    onRowSelected: function(stableId, toggle, extend) {
                        backend.selectFieldExtended(stableId, toggle, extend);
                    }

                    onCellActivated: function(stableId, value, column) {
                        // A double-click can arrive before the corresponding
                        // selection. Never fall back to editing a previous row.
                        if (backend.selectedFields.indexOf(stableId) < 0) {
                            backend.selectField(stableId);
                        }
                        if (backend.selectedFields.indexOf(stableId) < 0) {
                            return;
                        }

                        if (column === 4) {
                            backend.beginEdit();
                        } else {
                            reviewWindow.openDetails(backend.fieldDetails);
                        }
                    }

                    onContextRequested: function(stableId, highlighted, x, y) {
                        if (!highlighted) {
                            backend.selectFieldExtended(stableId, false, false);
                        }

                        fieldMenu.popup(reviewTable, x, y);
                    }

                    onMoveExtendedRequested: function(delta, extend, additive) {
                        backend.moveFieldExtended(delta, extend, additive);
                    }

                    onSelectAllRequested: backend.selectAllFields()
                    onClearSelectionRequested: backend.clearFieldSelection()
                    onEditRequested: backend.beginEdit()
                    onActivateRequested: {
                        if (backend.selectedFields.length > 0) {
                            reviewWindow.openDetails(backend.fieldDetails);
                        }
                    }
                    onValueRequested: function(value) { reviewWindow.openDetails(value); }
                }

                AppComboBox {
                    objectName: "proposalCombo"
                    Layout.fillWidth: true
                    Layout.topMargin: metrics.controlSpacing
                    Layout.leftMargin: reviewWindow.inset
                    Layout.rightMargin: reviewWindow.inset
                    model: backend.proposalOptions
                    textRole: "label"
                    valueRole: "key"
                    // A single suggestion is already visible in the table.
                    visible: !reviewWindow.multiple && count > 1
                    enabled: reviewWindow.interactionEnabled && backend.canUseCandidate
                    currentIndex: indexOfValue(backend.proposalKey)
                    Accessible.name: "Proposed value to use"
                    onActivated: backend.setProposal(currentValue)
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: reviewWindow.inset
                    Layout.rightMargin: reviewWindow.inset
                    Layout.topMargin: metrics.controlSpacing
                    Layout.bottomMargin: metrics.controlSpacing
                    spacing: metrics.controlSpacing

                    Flow {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: metrics.controlSpacing
                        ActionButton {
                            objectName: "keepExistingButton"
                            text: "Keep existing"
                            enabled: reviewWindow.interactionEnabled && backend.canEdit
                            onClicked: backend.reviewAction("keep_existing")
                        }
                        ActionButton {
                            objectName: "useProposedButton"
                            text: "Use proposed"
                            visible: reviewWindow.hasProposals
                            highlighted: true
                            enabled: reviewWindow.interactionEnabled && backend.canUseCandidate
                            ToolTip.visible: hovered
                            ToolTip.text: "Use each selected field's proposed value for the files being reviewed."
                            onClicked: backend.reviewAction("use_candidate")
                        }
                        ActionButton {
                            objectName: "manualValueButton"
                            glyph: reviewWindow.width >= 850 ? AppIcon.Edit : -1
                            text: backend.selectedFieldLabel ? "Edit " + backend.selectedFieldLabel + "…" : "Edit…"
                            enabled: reviewWindow.interactionEnabled && backend.canEdit
                            ToolTip.visible: hovered
                            ToolTip.text: reviewWindow.multiple ? "Set a common value for the selected fields and files."
                                                              : "Edit the Final value (F2)."
                            onClicked: backend.beginEdit()
                        }
                        ActionButton {
                            objectName: "moreFieldActionsButton"
                            text: "More…"
                            flat: true
                            enabled: reviewWindow.interactionEnabled && backend.canEdit
                            onClicked: fieldMenu.popup()
                        }
                        ActionButton {
                            objectName: "undoReviewButton"
                            glyph: reviewWindow.width >= 850 ? AppIcon.Undo : -1
                            text: "Undo"
                            ToolTip.visible: hovered
                            ToolTip.text: "Undo review (Ctrl+Z)"
                            flat: true
                            enabled: reviewWindow.interactionEnabled && backend.canUndo
                            onClicked: backend.undo()
                        }
                        ActionButton {
                            id: detailsButton
                            objectName: "fieldDetailsButton"
                            text: checked ? "Hide full values" : "Full values"
                            flat: true
                            checkable: true
                            enabled: backend.selectedFields.length > 0
                        }
                    }

                    // Only one explicitly selected file has an unambiguous
                    // removal action. Wider scopes retain their additive button.
                    ReviewCheckBox {
                        objectName: visible ? "includeReviewScopeButton" : ""
                        visible: reviewWindow.individualInclusion
                        text: "Include this file"
                        readonly property string fileId: backend.scopeFileIds[0] || ""
                        checked: backend.includedFileIds.includes(fileId)
                        enabled: reviewWindow.interactionEnabled && (checked || backend.canAddReviewScope)
                        onClicked: backend.setIncluded(fileId, !checked)
                    }
                }

                AppScrollView {
                    objectName: "fieldDetailsScroll"
                    implicitHeight: metrics.diagnosticHeight
                    height: metrics.diagnosticHeight
                    Layout.fillWidth: true
                    Layout.preferredHeight: metrics.diagnosticHeight
                    Layout.minimumHeight: metrics.diagnosticHeight
                    Layout.maximumHeight: metrics.diagnosticHeight
                    visible: detailsButton.checked && fieldDetails.text.length > 0
                    clip: true
                    contentWidth: availableWidth
                    TextArea {
                        id: fieldDetails
                        objectName: "fieldDetails"
                        text: reviewWindow.visible && detailsButton.checked ? backend.fieldDetails : ""
                        textFormat: TextEdit.PlainText
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.WrapAnywhere
                        Accessible.name: "Full metadata values and review details"
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 1
                    color: theme.divider
                }

                GridLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: reviewWindow.inset
                    Layout.rightMargin: reviewWindow.inset
                    Layout.topMargin: metrics.spacingSmall
                    Layout.bottomMargin: metrics.controlSpacing
                    columns: width >= filenameActions.implicitWidth + 230 ? 2 : 1
                    columnSpacing: metrics.controlSpacing
                    rowSpacing: metrics.spacingSmall

                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 0
                        RowLayout {
                            Layout.fillWidth: true
                            ActionButton {
                                id: filenameToggle
                                objectName: "filenameSectionButton"
                                text: "Filename"
                                leftPadding: 26
                                font.weight: Font.DemiBold
                                flat: true
                                checkable: true
                                checked: backend.reviewVisible && (backend.hasFilenameSuggestion || backend.filenameNeedsAttention)
                                Accessible.name: (checked ? "Collapse" : "Expand") + " filename review"
                                background: Rectangle {
                                    color: theme.highContrast && filenameToggle.selected ? theme.selection
                                        : filenameToggle.hovered ? theme.surface : "transparent"
                                    radius: 5
                                    border.color: filenameToggle.visualFocus ? theme.focusColour(filenameToggle.selected) : "transparent"
                                    border.width: 2
                                    AppIcon {
                                        anchors.left: parent.left
                                        anchors.leftMargin: 8
                                        anchors.verticalCenter: parent.verticalCenter
                                        glyph: AppIcon.SmallChevron
                                        color: theme.highContrast && filenameToggle.selected ? theme.selectedText : theme.secondary
                                        rotation: filenameToggle.checked ? 90 : 0
                                    }
                                }
                            }
                            Label {
                                Layout.fillWidth: true
                                visible: !filenameToggle.checked || (reviewWindow.visible && reviewWindow.singleFile && backend.filenameNeedsAttention)
                                text: reviewWindow.visible ? backend.filenameSummary : ""
                                color: theme.secondary
                                elide: Text.ElideRight
                                textFormat: Text.PlainText
                            }
                        }
                        Label {
                            objectName: "filenameDetails"
                            Layout.fillWidth: true
                            Layout.leftMargin: 26
                            visible: filenameToggle.checked
                            text: !reviewWindow.visible ? "" : reviewWindow.singleFile
                                ? backend.currentFilename + " → " + backend.proposedFilename : backend.filenameSummary
                            textFormat: Text.PlainText
                            color: theme.secondary
                            elide: Text.ElideMiddle
                            ToolTip.visible: filenameHover.hovered
                            ToolTip.text: text
                            HoverHandler { id: filenameHover }
                        }
                    }

                    RowLayout {
                        id: filenameActions
                        visible: filenameToggle.checked
                        spacing: metrics.controlSpacing
                        ActionButton {
                            id: templateToggle
                            text: "Details"
                            Accessible.name: "Filename details"
                            flat: true
                            checkable: true
                        }
                        ActionButton {
                            objectName: "renamePreviewsButton"
                            text: "Previews…"
                            Accessible.name: "Filename previews"
                            flat: true
                            enabled: reviewWindow.interactionEnabled && backend.scopeFileIds.length > 0
                            onClicked: backend.applyUi.showPreviews()
                        }
                        ReviewCheckBox {
                            objectName: "applyRenameButton"
                            visible: reviewWindow.singleFile
                            text: "Use proposed filename"
                            checked: reviewWindow.visible && backend.renameRequested
                            enabled: reviewWindow.interactionEnabled && (checked ? backend.canKeepFilename : backend.canRename)
                            onClicked: backend.renameAction(!checked)
                        }
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: reviewWindow.inset
                    Layout.rightMargin: reviewWindow.inset
                    visible: filenameToggle.checked
                    spacing: metrics.spacingSmall

                    Flow {
                        Layout.fillWidth: true
                        visible: !reviewWindow.singleFile
                        spacing: metrics.controlSpacing
                        ActionButton {
                            objectName: "keepFilenameButton"
                            text: "Keep filename"
                            enabled: reviewWindow.interactionEnabled && backend.canKeepFilename
                            onClicked: backend.renameAction(false)
                        }
                        ActionButton {
                            objectName: "useBatchRenameButton"
                            text: "Use proposed filenames"
                            enabled: reviewWindow.interactionEnabled && backend.canRename
                            onClicked: backend.renameAction(true)
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        text: "Template: " + backend.renameTemplate
                        visible: templateToggle.checked
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                    }
                    Label {
                        Layout.fillWidth: true
                        Layout.bottomMargin: metrics.controlSpacing
                        text: reviewWindow.visible ? backend.renameValidation : ""
                        visible: text.length > 0 && (templateToggle.checked || !reviewWindow.singleFile
                                 || (reviewWindow.visible && backend.renameHasIssues))
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                    }
                }

                Label {
                    Layout.fillWidth: true
                    Layout.leftMargin: reviewWindow.inset
                    Layout.rightMargin: reviewWindow.inset
                    text: reviewWindow.scanFailed ? "Scan failed"
                          : (backend.scanHasWarnings ? "Warning · " : "") + backend.scanSummary
                    visible: diagnosticsToggle.checked || reviewWindow.scanFailed || backend.scanHasWarnings
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    ToolTip.visible: scanHover.hovered
                    ToolTip.text: text
                    HoverHandler { id: scanHover }
                }
                AppScrollView {
                    objectName: "reviewDiagnostics"
                    implicitHeight: metrics.diagnosticHeight
                    height: metrics.diagnosticHeight
                    Layout.fillWidth: true
                    Layout.preferredHeight: metrics.diagnosticHeight
                    Layout.minimumHeight: metrics.diagnosticHeight
                    Layout.maximumHeight: metrics.diagnosticHeight
                    visible: diagnosticsToggle.checked
                    clip: true
                    contentWidth: availableWidth
                    TextArea {
                        objectName: "reviewMessageLabel"
                        text: backend.scanDetails + (backend.status.length ? "\n" + backend.status : "")
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.WrapAnywhere
                        Accessible.name: "Scan and review diagnostics"
                    }
                }
            }
        }

        // Keep the final action outside the scrolling body at every size.
        Rectangle {
            objectName: "reviewFooter"
            Layout.fillWidth: true
            implicitHeight: Math.max(62, footerActions.implicitHeight + 2 * metrics.controlSpacing)
            color: theme.surface

            Rectangle {
                width: parent.width
                height: 1
                color: theme.divider
            }

            RowLayout {
                id: footerActions
                anchors.fill: parent
                anchors.leftMargin: reviewWindow.inset
                anchors.rightMargin: reviewWindow.inset
                spacing: metrics.controlSpacing

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    spacing: 2
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: metrics.controlSpacing
                        Label {
                            text: backend.includedFileIds.length + " included"
                            font.weight: Font.DemiBold
                            color: theme.ink
                            visible: reviewWindow.width >= 760
                        }
                        Label {
                            Layout.fillWidth: true
                            text: backend.changesToApplySummary
                            textFormat: Text.PlainText
                            color: theme.secondary
                            elide: Text.ElideRight
                            ToolTip.visible: applySummaryHover.hovered
                            ToolTip.text: text + "\nReview decisions stay in memory until final confirmation."
                            HoverHandler { id: applySummaryHover }
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        text: backend.reviewMessage
                        visible: text.length > 0
                        textFormat: Text.PlainText
                        color: theme.secondary
                        elide: Text.ElideRight
                        maximumLineCount: 1
                        ToolTip.visible: statusHover.hovered
                        ToolTip.text: text
                        HoverHandler { id: statusHover }
                    }
                }

                ActionButton {
                    id: diagnosticsToggle
                    flat: true
                    objectName: "scanDetailsButton"
                    text: reviewWindow.width < 760 ? "Details" : "Scan details"
                    checkable: true
                    checked: backend.scanHasWarnings || reviewWindow.scanFailed
                    Accessible.name: (checked ? "Hide" : "View") + " scan details"
                    ToolTip.visible: hovered
                    ToolTip.text: backend.scanSummary
                    onToggled: reviewScroll.revealDiagnostics = checked
                }
                ActionButton {
                    objectName: visible ? "includeReviewScopeButton" : ""
                    visible: !reviewWindow.individualInclusion
                    text: backend.reviewScope === "selected" ? "Add selected files" : "Add reviewed files"
                    enabled: reviewWindow.interactionEnabled && backend.canAddReviewScope
                    ToolTip.visible: hovered
                    ToolTip.text: backend.reviewScope === "selected"
                        ? "Add highlighted files to Changes to apply. Files that need a rescan are skipped."
                        : "Add files with a current review to Changes to apply."
                    onClicked: backend.includeScope()
                }
                ActionButton {
                    objectName: "reviewApplyButton"
                    glyph: AppIcon.Forward
                    trailingIcon: true
                    text: "Review && Apply…"
                    Layout.minimumWidth: 156
                    Accessible.name: "Review & Apply"
                    highlighted: true
                    enabled: reviewWindow.interactionEnabled && backend.applyUi.canApply
                    ToolTip.visible: hovered
                    ToolTip.text: "Inspect the changes before the final write confirmation (Ctrl+Enter)."
                    onClicked: backend.applyUi.beginApply()
                }
            }
        }
    }

    Menu {
        id: fieldMenu
        property int snapshotRevision: backend.revision
        onAboutToShow: snapshotRevision = backend.revision
        enabled: snapshotRevision === backend.revision && reviewWindow.interactionEnabled

        MenuItem {
            text: backend.selectedFields.length + " fields · " + backend.scopeFileIds.length + " files"
            enabled: false
        }

        MenuSeparator { }
        MenuItem {
            text: "Edit…\tF2"
            enabled: backend.canEdit
            onTriggered: backend.beginEdit()
        }
        MenuItem {
            text: "Keep existing"
            enabled: backend.canEdit
            onTriggered: backend.reviewAction("keep_existing")
        }

        MenuItem {
            objectName: "useCandidateContextAction"
            text: "Use proposed"
            enabled: backend.canUseCandidate
            onTriggered: backend.reviewAction("use_candidate")
        }
        MenuSeparator { }
        MenuItem {
            objectName: "clearValueButton"
            text: "Clear selected fields"
            enabled: backend.canEdit
            onTriggered: backend.reviewAction("clear")
        }

        MenuItem {
            text: "Undo review\tCtrl+Z"
            enabled: backend.canUndo
            onTriggered: backend.undo()
        }
    }

    ManualEditWindow {
        backend: reviewWindow.backend
        transientParent: reviewWindow
    }

    Dialog {
        id: fullValueDialog
        parent: Overlay.overlay
        x: (parent.width - width) / 2
        y: (parent.height - height) / 2
        width: Math.min(800, reviewWindow.width - 48)
        height: Math.min(520, reviewWindow.height - 48)
        modal: true
        focus: true
        title: "Full value and details"
        standardButtons: Dialog.Close
        onOpened: fullValueText.forceActiveFocus()
        onClosed: reviewTable.takeFocus(Qt.TabFocusReason)
        contentItem: AppScrollView {
            clip: true
            contentWidth: availableWidth
            TextArea {
                id: fullValueText
                objectName: "fullReviewValue"
                readOnly: true
                selectByMouse: true
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.WrapAnywhere
            }
        }
    }
}
