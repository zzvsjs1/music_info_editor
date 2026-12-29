import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

Item {
    id: owner
    required property QtObject backend
    readonly property QtObject apply: backend.applyUi

    UiMetrics { id: metrics }

    // Long summaries scroll within their own document. The layout reserves
    // space for the file table and keeps confirmation actions outside it.
    component SummaryText: AppScrollView {
        id: summaryText
        property string text: ""
        property bool fitContent: false
        readonly property real fittedHeight: Math.min(metrics.diagnosticHeight * 2,
            Math.max(metrics.diagnosticHeight / 2,
                     summaryArea.contentHeight + summaryArea.topPadding + summaryArea.bottomPadding))
        Layout.fillWidth: true
        Layout.fillHeight: !fitContent
        Layout.minimumHeight: metrics.diagnosticHeight / 2
        Layout.preferredHeight: fitContent ? fittedHeight : metrics.diagnosticHeight
        Layout.maximumHeight: metrics.diagnosticHeight * 2
        clip: true
        contentWidth: availableWidth

        TextArea {
            id: summaryArea
            text: summaryText.text
            readOnly: true
            selectByMouse: true
            wrapMode: TextEdit.WrapAnywhere
            textFormat: TextEdit.PlainText
        }
    }

    AppWindow {
        id: summaryWindow
        appBar: summaryBar
        objectName: "applySummaryWindow"
        title: "Review changes before writing"
        width: Math.min(1024, Screen.desktopAvailableWidth - metrics.screenHorizontalMargin)
        height: Math.min(720, Screen.desktopAvailableHeight - metrics.screenVerticalMargin)
        minimumWidth: 600
        minimumHeight: 420
        modality: Qt.ApplicationModal
        visible: owner.apply.summaryVisible
        onClosing: owner.apply.cancelApply()
        color: summaryTheme.base
        property bool tableMode: false
        AppTheme { id: summaryTheme; target: summaryWindow }

        WindowPreferences {
            layout: backend.layoutUi
            window: summaryWindow
            key: "ApplySummaryDialog"
        }

        onVisibleChanged: {
            if (visible) {
                tableMode = false;
                comparisonList.positionViewAtBeginning();
                requestActivate();
                cancelApplyButton.forceActiveFocus();
            }
        }

        Shortcut {
            sequence: "Escape"
            // A hidden transient window can retain its active flag while the
            // next operation takes focus. It must release Escape immediately
            // so cancellation reaches the visible writing progress window.
            enabled: summaryWindow.visible && summaryWindow.active
            onActivated: owner.apply.cancelApply()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            AppBar {
                id: summaryBar
                Layout.fillWidth: true
                visible: summaryWindow.height >= 600
                captionInset: summaryWindow.captionInset
                path: backend.rootPath
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: 18
                Layout.rightMargin: 18
                Layout.minimumHeight: summaryWindow.height >= 600 ? 76 : 62
                spacing: metrics.controlSpacing

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 3
                    Label {
                        Layout.fillWidth: true
                        text: summaryWindow.title
                        color: summaryTheme.ink
                        font.pixelSize: summaryWindow.font.pixelSize + 6
                        font.weight: Font.DemiBold
                        wrapMode: Text.WordWrap
                    }

                    Label {
                        Layout.fillWidth: true
                        text: owner.apply.summaryCounts
                        color: summaryTheme.secondary
                        wrapMode: Text.WordWrap
                    }
                }

                ActionButton {
                    objectName: "summaryViewButton"
                    text: summaryWindow.tableMode ? "By file" : "Table view"
                    onClicked: {
                        if (summaryWindow.tableMode) {
                            summaryWindow.tableMode = false;
                            comparisonList.currentIndex = summaryTable.currentIndex;
                            comparisonList.positionViewAtIndex(comparisonList.currentIndex, ListView.Contain);
                            comparisonList.forceActiveFocus();
                        } else if (comparisonList.currentItem) {
                            comparisonList.detailsRequested(comparisonList.currentItem.modelData.id,
                                visualFocus ? Qt.TabFocusReason : Qt.MouseFocusReason);
                        }
                    }
                }
            }

            SummaryText {
                Layout.leftMargin: 18
                Layout.rightMargin: 18
                Layout.maximumHeight: Math.max(60, Math.min(192, summaryWindow.height - 420))
                visible: summaryWindow.tableMode || !owner.apply.summaryCanApply
                text: owner.apply.summaryText
                fitContent: true
            }

            ApplySummaryList {
                id: comparisonList
                objectName: "summaryComparisons"
                theme: summaryTheme
                Layout.fillWidth: true
                Layout.leftMargin: 18
                Layout.rightMargin: 18
                Layout.fillHeight: true
                visible: !summaryWindow.tableMode
                model: summaryTable.displayRows
                onDetailsRequested: function(fileId, reason) {
                    summaryTable.currentId = fileId;
                    summaryWindow.tableMode = true;
                    summaryTable.forceActiveFocus(reason);
                    Qt.callLater(summaryTable.positionCurrentRow);
                }
            }

            RowTable {
                id: summaryTable
                objectName: "applySummaryFilesTable"
                visible: summaryWindow.tableMode
                onRowsChanged: {
                    if (!rows.some(row => String(row.id) === currentId))
                        currentId = rows.length ? String(rows[0].id) : "";
                }
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.leftMargin: 18
                Layout.rightMargin: 18
                Layout.topMargin: 6
                Layout.bottomMargin: 6
                Layout.minimumHeight: 144
                rows: owner.apply.summaryRows
                layout: backend.layoutUi
                preferenceKey: "ApplySummaryDialog/applySummaryFilesTable"
                gridLines: true
                columns: [
                    {key: "file", label: "File", width: 190},
                    {key: "fieldDetails", label: "Tag changes", width: 300},
                    {key: "decision", label: "Filename decision", width: 130},
                    {key: "final", label: "Final filename", width: 230}
                ]
            }

            Label {
                Layout.fillWidth: true
                Layout.leftMargin: 18
                Layout.rightMargin: 18
                Layout.topMargin: 10
                Layout.bottomMargin: 14
                visible: !summaryWindow.tableMode && owner.apply.summaryCanApply
                text: owner.apply.summaryOptions
                color: summaryTheme.secondary
                wrapMode: Text.WordWrap
            }

            ErrorPanel {
                Layout.leftMargin: 18
                Layout.rightMargin: 18
                text: owner.apply.summaryError
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: Math.max(62, summaryActions.implicitHeight + 16)
                color: summaryTheme.surface
                Rectangle {
                    width: parent.width
                    height: 1
                    color: summaryTheme.divider
                }

                RowLayout {
                    id: summaryActions
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.margins: 18
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: metrics.controlSpacing

                    Label {
                        Layout.fillWidth: true
                        text: owner.apply.summaryCanApply ? "Apply changes writes the listed changes to disk."
                                                        : "Resolve the issues above before applying."
                        color: summaryTheme.secondary
                        wrapMode: Text.WordWrap
                    }

                    ActionButton {
                        id: cancelApplyButton
                        objectName: "cancelApplyButton"
                        text: "Cancel"
                        onClicked: owner.apply.cancelApply()
                    }

                    ActionButton {
                        objectName: "confirmApplyButton"
                        highlighted: true
                        text: "Apply changes"
                        enabled: owner.apply.summaryCanApply
                        onClicked: owner.apply.confirmApply()
                    }
                }
            }
        }
    }

    ApplicationWindow {
        id: resultsWindow
        color: palette.base
        objectName: "applyResultsWindow"
        title: "Apply results"
        width: Math.min(1080, Screen.desktopAvailableWidth - metrics.screenHorizontalMargin)
        height: Math.min(560, Screen.desktopAvailableHeight - metrics.screenVerticalMargin)
        minimumWidth: 600
        minimumHeight: 420
        visible: owner.apply.resultsVisible
        onClosing: owner.apply.closeResults()

        WindowPreferences {
            layout: backend.layoutUi
            window: resultsWindow
            // The original results window was a generic QDialog.
            key: "QDialog"
        }

        Shortcut {
            sequence: "Escape"
            enabled: resultsWindow.visible && resultsWindow.active
            onActivated: owner.apply.closeResults()
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: metrics.windowMargin
            spacing: metrics.spacing

            SummaryText {
                text: owner.apply.resultsText
                fitContent: true
            }

            RowTable {
                objectName: "applyResultsTable"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: metrics.diagnosticHeight * 2
                rows: owner.apply.resultsRows
                layout: backend.layoutUi
                preferenceKey: "QDialog/applyResultsTable"
                stretchLastColumn: false
                scaleColumnWidths: true
                columns: [
                    {key: "file", label: "File", width: 230},
                    {key: "statusLabel", label: "Result", width: 140},
                    {key: "final", label: "Final path", width: 300},
                    {key: "details", label: "Details", width: 400}
                ]
            }

            ActionButton {
                Layout.alignment: Qt.AlignRight
                text: "Close"
                onClicked: owner.apply.closeResults()
            }
        }
    }

    ApplicationWindow {
        id: renameWindow
        color: palette.base
        objectName: "renameFilesWindow"
        title: "Rename files"
        width: Math.min(1050, Screen.desktopAvailableWidth - metrics.screenHorizontalMargin)
        height: Math.min(600, Screen.desktopAvailableHeight - metrics.screenVerticalMargin)
        minimumWidth: 600
        minimumHeight: 420
        modality: Qt.ApplicationModal
        visible: owner.apply.renameVisible
        onClosing: owner.apply.cancelRename()

        WindowPreferences {
            layout: backend.layoutUi
            window: renameWindow
            key: "RenameFilesDialog"
        }

        Shortcut {
            sequence: "Escape"
            enabled: renameWindow.visible && renameWindow.active
            onActivated: owner.apply.cancelRename()
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: metrics.windowMargin
            spacing: metrics.spacing

            Label {
                Layout.fillWidth: true
                font.weight: Font.DemiBold
                text: owner.apply.renameRemovesOnly ? "The files will keep their current names."
                                                  : "Tick the files to rename. The next step shows all included files and tag changes."
                wrapMode: Text.WordWrap
            }

            SummaryText {
                objectName: "renameSummaryText"
                text: owner.apply.renameSummary
                // A short status should occupy only its text height. Longer
                // diagnostics retain the shared capped, scrollable area.
                fitContent: true
            }

            RowTable {
                objectName: "renameFilesTable"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: metrics.diagnosticHeight * 2
                rows: owner.apply.renameRows
                layout: backend.layoutUi
                preferenceKey: "RenameFilesDialog/renameFilesTable"
                gridLines: true
                columns: [
                    {key: "included", label: "Rename", width: 96, checkable: true},
                    {key: "current", label: "Current file", width: 230},
                    {key: "preview", label: "Preview", width: 290},
                    {key: "validation", label: "Validation", width: 300}
                ]
                onChosen: function(id, included) { owner.apply.setRenameIncluded(id, included); }
            }

            ErrorPanel { text: owner.apply.renameError }

            RowLayout {
                Layout.alignment: Qt.AlignRight

                ActionButton {
                    text: "Cancel"
                    onClicked: owner.apply.cancelRename()
                }

                ActionButton {
                    objectName: "acceptRenameButton"
                    highlighted: true
                    text: owner.apply.renameRemovesOnly ? "Remove rename choices" : "Include chosen files and review changes…"
                    enabled: owner.apply.renameCanAccept
                    onClicked: owner.apply.acceptRename()
                }
            }
        }
    }

    ApplicationWindow {
        id: previewsWindow
        color: palette.base
        objectName: "renamePreviewsWindow"
        title: "Filename previews"
        width: Math.min(1000, Screen.desktopAvailableWidth - metrics.screenHorizontalMargin)
        height: Math.min(600, Screen.desktopAvailableHeight - metrics.screenVerticalMargin)
        minimumWidth: 600
        minimumHeight: 400
        visible: owner.apply.previewsVisible
        onClosing: owner.apply.closePreviews()

        WindowPreferences {
            layout: backend.layoutUi
            window: previewsWindow
            key: "RenamePreviewDialog"
        }

        Shortcut {
            sequence: "Escape"
            enabled: previewsWindow.visible && previewsWindow.active
            onActivated: owner.apply.closePreviews()
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: metrics.windowMargin
            spacing: metrics.spacing

            Label {
                Layout.fillWidth: true
                text: owner.apply.previewRows.length === 1 ? "1 file in review"
                                                          : owner.apply.previewRows.length + " files in review"
                wrapMode: Text.WordWrap
            }

            RowTable {
                objectName: "renamePreviewTable"
                Layout.fillWidth: true
                Layout.fillHeight: true
                rows: owner.apply.previewRows
                layout: backend.layoutUi
                preferenceKey: "RenamePreviewDialog/renamePreviewTable"
                columns: [
                    {key: "current", label: "Current file", width: 240},
                    {key: "preview", label: "Proposed filename", width: 300},
                    {key: "decision", label: "Decision", width: 130},
                    {key: "validation", label: "Validation", width: 300}
                ]
            }

            ActionButton {
                Layout.alignment: Qt.AlignRight
                text: "Close"
                onClicked: owner.apply.closePreviews()
            }
        }
    }
}
