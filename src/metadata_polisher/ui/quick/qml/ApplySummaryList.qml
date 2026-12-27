import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Only visible files incur the cost of laying out the individual tag values.
// The table view uses the same rows and provides copyable full details.
ListView {
    id: list
    required property QtObject theme
    signal detailsRequested(string fileId, int reason)

    clip: true
    activeFocusOnTab: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: AppScrollBar { }
    Accessible.name: "Changes by file"
    Keys.onReturnPressed: if (currentItem) detailsRequested(currentItem.modelData.id, Qt.TabFocusReason)
    Keys.onEnterPressed: if (currentItem) detailsRequested(currentItem.modelData.id, Qt.TabFocusReason)
    // A single file can be taller than the viewport when a field is long.
    Keys.onPressed: function(event) {
        if (event.key === Qt.Key_Home || event.key === Qt.Key_End) {
            currentIndex = event.key === Qt.Key_Home ? 0 : count - 1;
            if (event.key === Qt.Key_Home)
                positionViewAtBeginning();
            else
                positionViewAtEnd();
            event.accepted = true;
        } else if (event.key === Qt.Key_PageUp || event.key === Qt.Key_PageDown) {
            const step = height * (event.key === Qt.Key_PageUp ? -0.9 : 0.9);
            contentY = Math.max(originY, Math.min(originY + contentHeight - height, contentY + step));
            event.accepted = true;
        }
    }

    component ComparisonValue: Column {
        id: cell
        required property var value
        property bool finalValue: false
        readonly property bool multiple: value != null && typeof value !== "string"
        readonly property bool empty: value == null || !value.length
        spacing: 4

        Label {
            width: parent.width
            visible: cell.empty || !cell.multiple
            text: cell.empty ? "Empty" : cell.multiple ? "" : cell.value
            textFormat: Text.PlainText
            wrapMode: Text.WrapAnywhere
            font.italic: cell.empty
            font.weight: cell.finalValue && !cell.empty ? Font.DemiBold : Font.Normal
            color: cell.empty ? list.theme.secondary : cell.finalValue ? list.theme.accent : list.theme.ink
        }

        Flow {
            width: parent.width
            visible: cell.multiple && !cell.empty
            spacing: 5
            Repeater {
                model: cell.multiple ? cell.value : []
                TagChip {
                    required property string modelData
                    text: modelData
                    width: Math.min(implicitWidth, cell.width)
                    highlighted: cell.finalValue
                }
            }
        }

        Label {
            visible: cell.multiple
            text: cell.multiple ? cell.value.length + (cell.value.length === 1 ? " value" : " values") : ""
            color: list.theme.secondary
        }
    }

    delegate: Column {
        id: file
        required property var modelData
        required property int index
        width: list.width - (list.ScrollBar.vertical.size < 1 ? list.ScrollBar.vertical.width : 0)
        readonly property real nameWidth: Math.round(width * 0.24)
        readonly property real valueWidth: Math.floor((width - nameWidth) / 2)

        RowLayout {
            width: parent.width
            height: Math.max(56, implicitHeight + 12)
            spacing: 8
            AppIcon {
                Layout.leftMargin: 12
                glyph: AppIcon.MusicFile
                color: list.theme.secondary
            }
            Label {
                Layout.fillWidth: true
                text: file.modelData.file
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
                font.weight: Font.DemiBold
                color: list.activeFocus && file.ListView.isCurrentItem ? list.theme.accent : list.theme.ink
            }

            Label {
                text: "No changes"
                visible: !file.modelData.changes.length
                color: list.theme.secondary
            }

            ActionButton {
                flat: true
                text: "Details"
                Accessible.name: "Show full details for " + file.modelData.file
                onClicked: list.detailsRequested(file.modelData.id, visualFocus ? Qt.TabFocusReason : Qt.MouseFocusReason)
            }
        }

        Rectangle {
            visible: file.modelData.changes.length > 0
            width: parent.width
            height: Math.max(34, headings.implicitHeight + 12)
            color: list.theme.surface
            border.width: list.theme.highContrast ? 1 : 0
            border.color: list.theme.ink
            Row {
                id: headings
                anchors.verticalCenter: parent.verticalCenter
                Repeater {
                    model: ["Field", "Existing", "Final"]
                    Label {
                        required property string modelData
                        required property int index
                        width: index === 0 ? file.nameWidth : file.valueWidth
                        leftPadding: 12
                        text: modelData
                        font.weight: Font.Medium
                        color: list.theme.secondary
                    }
                }
            }
        }

        Repeater {
            model: file.modelData.changes
            Item {
                id: change
                required property var modelData
                width: file.width
                height: Math.max(48, comparison.implicitHeight + 24)
                Rectangle {
                    anchors.bottom: parent.bottom
                    width: parent.width
                    height: 1 / Screen.devicePixelRatio
                    color: list.theme.rowDivider
                }
                Row {
                    id: comparison
                    anchors.verticalCenter: parent.verticalCenter
                    x: 12
                    spacing: 24
                    Label {
                        width: file.nameWidth - 24
                        anchors.verticalCenter: parent.verticalCenter
                        text: change.modelData.field
                        wrapMode: Text.WordWrap
                        font.weight: Font.DemiBold
                        color: list.theme.ink
                    }

                    ComparisonValue {
                        width: file.valueWidth - 24
                        anchors.verticalCenter: parent.verticalCenter
                        value: change.modelData.existing
                    }

                    ComparisonValue {
                        width: file.valueWidth - 24
                        anchors.verticalCenter: parent.verticalCenter
                        value: change.modelData.final
                        finalValue: true
                    }
                }
            }
        }
    }
}
