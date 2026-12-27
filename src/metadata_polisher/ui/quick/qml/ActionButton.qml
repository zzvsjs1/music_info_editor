import QtQuick
import QtQuick.Templates as T

// A template gives primary actions the same contrast on Windows and Fusion
// without replacing the platform style or customising a native background.
T.Button {
    id: control
    AppTheme { id: theme; target: control }
    readonly property bool primary: enabled && highlighted
    property int glyph: -1
    property bool trailingIcon: false
    readonly property bool selected: enabled && (down || checked || (hovered && theme.highContrast))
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
        id: label
        text: control.text.replace(/&&/g, "&")
        textFormat: Text.PlainText
        font: control.font
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        color: !control.enabled ? control.palette.buttonText
            : control.primary ? theme.accentText : control.selected ? theme.selectedText : theme.ink
        leftPadding: control.glyph >= 0 && !control.trailingIcon ? 22 : 0
        rightPadding: control.glyph >= 0 && control.trailingIcon ? 22 : 0

        Loader {
            active: control.glyph >= 0
            anchors.verticalCenter: parent.verticalCenter
            x: control.trailingIcon ? parent.width - width : 0
            sourceComponent: AppIcon {
                glyph: control.glyph
                color: label.color
            }
        }
    }

    background: Rectangle {
        radius: 6
        color: control.primary
            ? theme.blend(theme.accent, theme.accentText, theme.highContrast ? 0 : control.down ? 0.16 : control.hovered ? 0.08 : 0)
            : control.selected ? theme.selection : control.enabled && control.hovered ? theme.hover
            : control.flat ? "transparent" : control.highlighted && !theme.highContrast ? theme.selection
            : control.enabled ? theme.controlFill : theme.surface
        border.color: !control.visualFocus || (control.primary && !theme.highContrast)
            ? theme.ink : theme.focusColour(control.primary || control.selected)
        border.width: control.visualFocus ? 2 : theme.highContrast && !control.flat ? 1 : 0
    }
}
