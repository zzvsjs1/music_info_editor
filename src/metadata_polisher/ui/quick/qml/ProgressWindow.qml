import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Templates as T
import QtQuick.Window

AppWindow {
    id: progressWindow
    required property QtObject backend
    property bool wasBusy: false
    property bool wasProgressVisible: false
    property double startedAt: 0
    property int elapsedSeconds: 0
    objectName: "operationProgressWindow"
    title: backend.progressTitle
    width: Math.min(540, Screen.desktopAvailableWidth - 32)
    height: Math.min(Math.max(280, minimumHeight), Screen.desktopAvailableHeight - 64)
    minimumWidth: 460
    minimumHeight: Math.max(250, Math.ceil(topPadding + panel.implicitHeight + 2 * panel.anchors.margins))
    modality: Qt.NonModal
    visible: backend.progressVisible
    color: theme.base
    AppTheme { id: theme; target: progressWindow }

    UiMetrics {
        id: metrics
    }

    WindowPreferences {
        layout: backend.layoutUi
        window: progressWindow
        key: "OperationProgressDialog"
    }

    // A failed or cancelled operation keeps its complete diagnostics visible.
    onClosing: function(event) {
        if (backend.busy && backend.progressKind === "apply") {
            event.accepted = false;
            backend.cancelScan();
        } else {
            backend.hideProgress();
        }
    }

    Connections {
        target: backend
        function onProgressChanged() {
            if (backend.busy && !progressWindow.wasBusy) {
                progressWindow.startedAt = Date.now();
                progressWindow.elapsedSeconds = 0;
                detailsScroll.followTail = true;
                detailsScroll.readPosition = 0;
            }

            if (backend.progressVisible) {
                // Only defer live updates. Opening the window, starting a new
                // operation and displaying a terminal result need fresh text now.
                if (backend.busy && progressWindow.wasBusy && progressWindow.wasProgressVisible) {
                    Qt.callLater(detailsScroll.updateLog);
                } else {
                    detailsScroll.updateLog();
                }

                if (!backend.busy && progressWindow.wasBusy && progressWindow.visibility === Window.Minimized) {
                    progressWindow.showNormal();
                }
            }

            progressWindow.wasBusy = backend.busy;
            progressWindow.wasProgressVisible = backend.progressVisible;
        }
    }

    Timer {
        interval: 1000
        repeat: true
        running: backend.busy
        onTriggered: progressWindow.elapsedSeconds = Math.floor((Date.now() - progressWindow.startedAt) / 1000)
    }

    Shortcut {
        sequence: "Escape"
        enabled: progressWindow.visible && progressWindow.active
        onActivated: backend.hideProgress()
    }

    ColumnLayout {
        id: panel
        anchors.fill: parent
        anchors.margins: 16
        spacing: metrics.controlSpacing
        Label {
            objectName: "progressStage"
            Layout.fillWidth: true
            text: backend.cancelling ? "Cancelling…" : backend.progressStage
            textFormat: Text.PlainText
            color: theme.ink
            font.weight: Font.DemiBold
            font.pixelSize: progressWindow.font.pixelSize + 2
            elide: Text.ElideRight
        }

        Label {
            objectName: "progressContext"
            Layout.fillWidth: true
            text: backend.progressContext
            textFormat: Text.PlainText
            color: theme.secondary
            // The tooltip retains the complete context. Keep the current item
            // to one line so a long filename cannot push Cancel out of view.
            elide: Text.ElideMiddle
            ToolTip.visible: contextHover.hovered
            ToolTip.text: text
            HoverHandler {
                id: contextHover
            }
            visible: text.length > 0
        }

        AppProgressBar {
            objectName: "detailsProgress"
            Layout.fillWidth: true
            Accessible.name: backend.progressStage
            visible: backend.busy && backend.progressVisible && progressWindow.visibility !== Window.Minimized
            indeterminate: backend.busy && backend.progress < 0
            value: Math.max(0, backend.progress)
        }

        RowLayout {
            Layout.fillWidth: true
            Label {
                objectName: "progressCount"
                text: backend.progressCount
                color: theme.secondary
                visible: text.length > 0
            }
            Item { Layout.fillWidth: true }
            Label {
                color: theme.secondary
                text: "Elapsed " + Math.floor(progressWindow.elapsedSeconds / 60) + ":"
                      + String(progressWindow.elapsedSeconds % 60).padStart(2, "0")
            }
        }
        AppScrollView {
            id: detailsScroll
            objectName: "progressDetailsScroll"
            property bool followTail: true
            property bool updatingLog: false
            property real readPosition: 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            // Reserve two readable lines even when the context and the
            // Windows caption are both present at a large system font.
            Layout.preferredHeight: 2 * Math.ceil(logMetrics.height) + progressLog.topPadding + progressLog.bottomPadding
            clip: true
            contentWidth: availableWidth
            FontMetrics {
                id: logMetrics
                font: progressLog.font
            }
            background: Rectangle {
                color: theme.surface
                radius: 6
            }

            function settleLogScroll() {
                const view = contentItem;
                const bottom = Math.max(0, view.contentHeight - view.height);
                view.contentY = followTail ? bottom : Math.min(readPosition, bottom);
                updatingLog = false;
            }

            function updateLog() {
                // A queued refresh can outlive the visible operation. Always
                // read the current document rather than capturing an event.
                if (!backend.progressVisible) {
                    return;
                }

                const latest = backend.progressLog;
                if (progressLog.text === latest) {
                    return;
                }

                // Replacing a TextArea document can move its cursor/viewport.
                // Capture the user's reading position before publishing text,
                // then restore it once Qt has measured the updated document.
                updatingLog = true;
                progressLog.text = latest;
                Qt.callLater(settleLogScroll);
            }

            onVisibleChanged: {
                if (visible) {
                    Qt.callLater(settleLogScroll);
                }
            }

            Connections {
                target: detailsScroll.contentItem

                function onHeightChanged() {
                    // Opening details or switching to a terminal stage also
                    // resizes the viewport after the text has been measured.
                    Qt.callLater(detailsScroll.settleLogScroll);
                }

                function onContentYChanged() {
                    if (!detailsScroll.updatingLog) {
                        const view = detailsScroll.contentItem;
                        const bottom = Math.max(0, view.contentHeight - view.height);
                        detailsScroll.followTail = view.contentY >= bottom - 2;
                        detailsScroll.readPosition = Math.max(0, view.contentY);
                    }
                }
            }

            // Keep scrolling under the view's control. A TextArea attached
            // directly to a Flickable scrolls back to its cursor on resize.
            Item {
                width: detailsScroll.availableWidth
                implicitHeight: progressLog.contentHeight + progressLog.topPadding + progressLog.bottomPadding
                T.TextArea {
                    id: progressLog
                    objectName: "progressLog"
                    anchors.fill: parent
                    color: theme.ink
                    selectionColor: theme.accent
                    selectedTextColor: theme.accentText
                    padding: 10
                    rightPadding: 18
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.WrapAnywhere
                    textFormat: TextEdit.PlainText
                    Accessible.name: "Operation details"
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            ActionButton {
                objectName: "progressCopyButton"
                text: "Copy details"
                flat: true
                enabled: progressLog.text.length > 0
                onClicked: {
                    detailsScroll.updateLog();
                    progressLog.selectAll();
                    progressLog.copy();
                    progressLog.deselect();
                }
            }

            Item {
                Layout.fillWidth: true
            }
            ActionButton {
                objectName: "progressCancelButton"
                text: backend.cancelling ? "Cancelling…" : "Cancel"
                enabled: backend.busy && !backend.cancelling
                visible: backend.busy
                ToolTip.visible: hovered
                ToolTip.text: backend.progressKind === "apply" ? "Stop at the next safe point."
                                                              : "Cancel this operation."
                onClicked: backend.cancelScan()
            }
            ActionButton {
                text: backend.busy ? "Hide" : "Close"
                visible: !backend.busy || backend.progressKind !== "apply"
                onClicked: backend.hideProgress()
            }
        }
    }
}
