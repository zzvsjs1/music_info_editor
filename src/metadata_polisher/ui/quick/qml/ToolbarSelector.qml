import QtQuick
import QtQuick.Controls.Basic as Basic

// Keep Qt's keyboard navigation, popup and item selection. Only the closed
// selector is drawn like the other actions in the library and review headers.
Basic.ComboBox {
    id: selector
    AppTheme { id: theme; target: selector }
    UiMetrics { id: metrics }
    FontMetrics { id: textMetrics; font: selector.font }
    implicitContentWidthPolicy: Basic.ComboBox.WidestText
    implicitHeight: Math.max(metrics.controlMinimumHeight, Math.ceil(textMetrics.height) + 2 * metrics.controlVerticalPadding)
    leftPadding: 9
    rightPadding: 23
    topPadding: metrics.controlVerticalPadding
    bottomPadding: metrics.controlVerticalPadding
    hoverEnabled: true
    contentItem: TextInput {
        text: selector.displayText
        verticalAlignment: Text.AlignVCenter
        readOnly: true
        enabled: false
        clip: true
        autoScroll: false
        font: selector.font
        color: selector.enabled ? theme.ink : theme.secondary
    }
    indicator: Text {
        anchors.right: parent.right
        anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        text: "›"
        rotation: selector.popup.visible ? -90 : 90
        color: theme.secondary
        font.pixelSize: selector.font.pixelSize + 4
    }
    background: Rectangle {
        radius: 6
        color: selector.hovered ? theme.bar : theme.base
        border.color: selector.visualFocus ? theme.accent : theme.divider
        border.width: selector.visualFocus ? 2 : 1
    }
}
