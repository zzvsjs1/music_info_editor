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

    ApplicationWindow {
        id: summaryWindow
        objectName: "applySummaryWindow"
        title: "Review changes before writing"
        width: Math.min(900, Screen.desktopAvailableWidth - metrics.screenHorizontalMargin)
        height: Math.min(620, Screen.desktopAvailableHeight - metrics.screenVerticalMargin)
        minimumWidth: 600
        minimumHeight: 420
        modality: Qt.ApplicationModal
        visible: owner.apply.summaryVisible
        onClosing: owner.apply.cancelApply()

        WindowPreferences {
            layout: backend.layoutUi
            window: summaryWindow
            key: "ApplySummaryDialog"
        }

        onVisibleChanged: {
            if (visible) {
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
            anchors.margins: metrics.windowMargin
            spacing: metrics.spacing

            SummaryText {
                text: owner.apply.summaryText
                fitContent: true
            }

            RowTable {
                objectName: "applySummaryFilesTable"
                onRowsChanged: {
                    if (!rows.some(row => String(row.id) === currentId))
                        currentId = rows.length ? String(rows[0].id) : "";
                }
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: metrics.diagnosticHeight * 2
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

            ErrorPanel { text: owner.apply.summaryError }

            Label {
                Layout.fillWidth: true
                text: "Select a file to inspect its tag changes. Apply changes writes the listed changes to disk."
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.alignment: Qt.AlignRight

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

    ApplicationWindow {
        id: resultsWindow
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
                    {key: "included", label: "Rename", width: 65, checkable: true},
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
