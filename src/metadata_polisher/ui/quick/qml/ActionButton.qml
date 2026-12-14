import QtQuick
import QtQuick.Templates as T

// A template gives primary actions the same contrast on Windows and Fusion
// without replacing the platform style or customising a native background.
T.Button {
    id: control
    AppTheme { id: theme; target: control }
    readonly property bool primary: enabled && highlighted
    hoverEnabled: true
    font.weight: highlighted ? Font.DemiBold : Font.Medium
    UiMetrics {
        id: metrics
    }

    leftPadding: metrics.buttonHorizontalPadding
    rightPadding: metrics.buttonHorizontalPadding
    topPadding: metrics.buttonVerticalPadding
    bottomPadding: metrics.buttonVerticalPadding

    // Content can grow with larger desktop fonts or translated labels. The
    // minimum keeps short actions aligned with their neighbours.
    implicitWidth: Math.max(metrics.buttonMinimumWidth,
        implicitBackgroundWidth + leftInset + rightInset,
        implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: Math.max(metrics.buttonMinimumHeight,
        implicitBackgroundHeight + topInset + bottomInset,
        implicitContentHeight + topPadding + bottomPadding)

    contentItem: Text {
        text: control.text.replace(/&&/g, "&")
        textFormat: Text.PlainText
        font: control.font
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        color: !control.enabled ? control.palette.buttonText
            : control.primary ? theme.accentText : control.checked ? theme.selectedText : theme.ink
    }

    background: Rectangle {
        radius: 6
        color: control.primary
            ? theme.blend(theme.accent, theme.accentText, control.down ? 0.16 : control.hovered ? 0.08 : 0)
            : control.down || control.checked ? theme.selection : control.hovered ? theme.bar
            : control.flat ? "transparent" : control.palette.base
        border.color: control.visualFocus ? control.palette.text
            : control.primary || control.flat ? "transparent" : theme.divider
        border.width: control.visualFocus ? 2 : 1
    }
}
