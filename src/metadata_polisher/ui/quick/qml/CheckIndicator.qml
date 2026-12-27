import QtQuick
import QtQuick.Shapes
import QtQuick.Templates as T
import QtQuick.Window

// The native Windows check mark is a small bitmap. At fractional display
// scales its border can break. Align the vector square to whole device pixels.
Rectangle {
    id: box

    required property T.CheckBox control
    property bool selected: false
    readonly property real deviceScale: Screen.devicePixelRatio || 1
    AppTheme { id: theme; target: box.control }

    function devicePixelLength(logicalLength) {
        return Math.round(logicalLength * deviceScale) / deviceScale;
    }

    implicitWidth: devicePixelLength(18)
    implicitHeight: implicitWidth
    x: devicePixelLength((control.width - width) / 2)
    y: devicePixelLength((control.height - height) / 2)
    radius: devicePixelLength(4)
    color: control.checked ? theme.accent : theme.base
    border.width: theme.highContrast ? devicePixelLength(2) : devicePixelLength(1)
    border.color: selected && theme.highContrast ? theme.accentText
        : control.checked || control.hovered ? theme.accent : theme.secondary
    opacity: control.enabled ? 1 : 0.55

    Shape {
        id: tick
        anchors.fill: parent
        visible: box.control.checked
        ShapePath {
            strokeColor: theme.accentText
            strokeWidth: box.devicePixelLength(2)
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            startX: tick.width * 0.23
            startY: tick.height * 0.51
            PathLine { x: tick.width * 0.42; y: tick.height * 0.70 }
            PathLine { x: tick.width * 0.78; y: tick.height * 0.30 }
        }
    }
}
