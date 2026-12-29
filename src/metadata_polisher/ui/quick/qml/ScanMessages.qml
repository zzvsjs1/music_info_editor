import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Keep the full document out of hidden windows and collapsed panels. The
// preview and the clipboard use the same redacted source as the full view.
RowLayout {
    id: panel
    required property QtObject backend
    required property string textName
    required property string message
    required property string accessibleName
    property int lines: 2

    UiMetrics { id: metrics }
    spacing: metrics.controlSpacing

    onVisibleChanged: if (!visible) showAll.checked = false
    Connections {
        target: panel.backend
        function onScanDetailsChanged() { showAll.checked = false; }
    }

    AppScrollView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumWidth: 0
        implicitHeight: Math.ceil(textMetrics.height) * panel.lines + body.topPadding + body.bottomPadding + 2
        contentWidth: availableWidth
        clip: true

        FontMetrics { id: textMetrics; font: body.font }
        TextArea {
            id: body
            objectName: panel.textName
            text: {
                if (!panel.visible)
                    return "";
                const details = showAll.checked ? panel.backend.scanDetails : panel.backend.scanPreview;
                // Progress has its own live label. Keep a long, expanded
                // document stable while worker events arrive.
                if (panel.backend.busy || (panel.backend.progressKind === "scan" && panel.backend.progressFailed))
                    return details;
                return panel.message && details ? panel.message + "\n" + details : panel.message || details;
            }
            textFormat: TextEdit.PlainText
            readOnly: true
            selectByMouse: true
            wrapMode: TextEdit.WrapAnywhere
            Accessible.name: panel.accessibleName
        }
    }

    ActionButton {
        id: showAll
        objectName: panel.textName + "ShowAll"
        visible: panel.visible && panel.backend.scanPreviewTruncated
        checkable: true
        text: checked ? "Show fewer" : "Show all"
        Accessible.name: checked ? "Show fewer scan details" : "Show all scan details"
    }
    ActionButton {
        objectName: panel.textName + "CopyAll"
        visible: showAll.visible
        text: "Copy all"
        Accessible.name: "Copy all scan details"
        onClicked: panel.backend.copyScanDetails()
    }
}
