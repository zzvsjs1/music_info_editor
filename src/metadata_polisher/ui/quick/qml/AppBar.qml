import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Templates as T

// Secondary windows always identify the loaded library. Only the main window
// can edit the folder draft, which may differ from that loaded path.
Control {
    id: bar
    property alias path: field.text
    property alias actions: commands.data
    property bool editable: false
    property bool pathEnabled: true
    signal accepted()

    AppTheme { id: theme; target: bar }
    verticalPadding: 8
    horizontalPadding: 16
    implicitHeight: Math.max(52, implicitContentHeight + verticalPadding * 2)
    background: Rectangle {
        color: theme.bar
        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: theme.divider
        }
    }

    contentItem: RowLayout {
        spacing: 8
        Rectangle {
            implicitWidth: 26
            implicitHeight: 26
            radius: 7
            color: theme.accent
            Row {
                anchors.centerIn: parent
                spacing: 2
                Repeater {
                    model: [6, 12, 18, 10, 6]
                    Rectangle {
                        required property int modelData
                        width: 2
                        height: modelData
                        anchors.verticalCenter: parent.verticalCenter
                        radius: 1
                        color: theme.accentText
                    }
                }
            }
        }
        Label {
            text: "Metadata Polisher"
            font.pixelSize: Math.max(14, bar.font.pixelSize + 1)
            font.weight: Font.DemiBold
            color: theme.ink
        }
        Rectangle {
            Layout.leftMargin: 9
            Layout.preferredWidth: 1
            Layout.preferredHeight: 18
            color: theme.divider
        }
        T.TextField {
            id: field
            objectName: bar.editable ? "folderPath" : ""
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            implicitHeight: Math.max(36, contentHeight + 12)
            leftPadding: 10
            rightPadding: 10
            verticalAlignment: TextInput.AlignVCenter
            readOnly: !bar.editable
            enabled: bar.pathEnabled
            hoverEnabled: true
            selectByMouse: true
            clip: true
            color: activeFocus ? theme.ink : theme.secondary
            selectionColor: theme.accent
            selectedTextColor: theme.accentText
            Accessible.name: bar.editable ? "Music folder" : "Loaded library"
            onAccepted: bar.accepted()
            ToolTip.visible: hovered && text.length > 0
            ToolTip.text: text
            background: Rectangle {
                visible: bar.editable && (field.activeFocus || field.hovered || !field.text.length)
                radius: 6
                color: theme.base
                border.color: field.activeFocus ? theme.accent : theme.divider
                border.width: field.activeFocus ? 2 : 1
            }
            Label {
                anchors.fill: parent
                anchors.leftMargin: field.leftPadding
                anchors.rightMargin: field.rightPadding
                visible: !field.text.length && !field.preeditText.length && bar.editable
                text: "Choose a music library folder"
                color: theme.secondary
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
        }
        RowLayout {
            id: commands
            spacing: 8
        }
    }
}
