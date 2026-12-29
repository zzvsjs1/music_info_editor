import QtQuick
import QtQuick.Templates as T

T.ProgressBar {
    id: control
    AppTheme { id: theme; target: control }
    implicitWidth: 180
    implicitHeight: 6

    background: Rectangle {
        radius: height / 2
        color: theme.divider
        border.width: theme.highContrast ? 1 : 0
        border.color: theme.ink
    }

    contentItem: Item {
        Rectangle {
            height: parent.height
            radius: height / 2
            color: theme.accent
            width: parent.width * (control.indeterminate ? 0.28 : control.position)
            // Later stages can retain a file count without a known fraction.
            x: (parent.width - width) * (control.indeterminate ? pulse : control.mirrored ? 1 : 0)
            property real pulse: 0
            SequentialAnimation on pulse {
                running: control.visible && control.indeterminate && control.Window.window?.visible === true
                loops: Animation.Infinite
                NumberAnimation { to: 1; duration: 850; easing.type: Easing.InOutSine }
                NumberAnimation { to: 0; duration: 850; easing.type: Easing.InOutSine }
            }
        }
    }
}
