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
    property int captionInset: 0
    signal accepted()

    AppTheme { id: theme; target: bar }
    verticalPadding: 8
    horizontalPadding: 16
    rightPadding: horizontalPadding + captionInset
    implicitHeight: Math.max(52, implicitContentHeight + verticalPadding * 2)
    background: Rectangle { color: theme.bar }

    function isCaptionAt(x: real, y: real): bool {
        if (!bar.contains(bar.mapFromItem(null, x, y)))
            return false;
        if ((editable || field.text.length) && field.contains(field.mapFromItem(null, x, y)))
            return false;
        const point = commands.mapFromItem(null, x, y);
        return !commands.childAt(point.x, point.y);
    }

    contentItem: RowLayout {
        spacing: 8
        Image {
            objectName: "appLogo"
            source: "MetadataPolisher.svg"
            sourceSize: Qt.size(30, 30)
            Accessible.ignored: true
        }
        Label {
            id: brand
            visible: !bar.captionInset || bar.availableWidth >= implicitWidth + commands.implicitWidth + 280
            text: "Metadata Polisher"
            font.pixelSize: Math.max(14, bar.font.pixelSize + 1)
            font.weight: Font.DemiBold
            color: theme.ink
        }
        Rectangle {
            // Retain a drag target beside the logo when the title collapses.
            Layout.leftMargin: brand.visible ? 9 : 42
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
            leftPadding: 34
            rightPadding: 10
            verticalAlignment: TextInput.AlignVCenter
            readOnly: !bar.editable
            enabled: bar.pathEnabled
            hoverEnabled: true
            selectByMouse: true
            clip: true
            // The editor scrolls to the caret. When idle show both the root
            // and the final folder, even if the full path does not fit.
            color: activeFocus ? theme.ink : "transparent"
            selectionColor: theme.accent
            selectedTextColor: theme.accentText
            Accessible.name: bar.editable ? "Music folder" : "Loaded library"
            onAccepted: bar.accepted()
            ToolTip.visible: hovered && text.length > 0
            ToolTip.text: text
            background: Rectangle {
                visible: bar.editable && (bar.captionInset > 0 || field.activeFocus || field.hovered || !field.text.length)
                radius: 6
                color: field.activeFocus || field.hovered ? theme.base : theme.surface
                border.color: field.activeFocus ? theme.accent : theme.ink
                border.width: field.activeFocus ? 2 : theme.highContrast ? 1 : 0
            }
            AppIcon {
                anchors.left: parent.left
                anchors.leftMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                glyph: AppIcon.Folder
                color: field.activeFocus ? theme.accent : theme.secondary
            }
            Label {
                anchors.fill: parent
                anchors.leftMargin: field.leftPadding
                anchors.rightMargin: field.rightPadding
                visible: !field.preeditText.length && (field.text.length ? !field.activeFocus : bar.editable)
                text: field.text || "Choose a music library folder"
                textFormat: Text.PlainText
                Accessible.ignored: true
                color: theme.secondary
                verticalAlignment: Text.AlignVCenter
                elide: field.text.length ? Text.ElideMiddle : Text.ElideRight
            }
        }
        RowLayout {
            id: commands
            spacing: 8
        }
    }
}
