import QtQuick

// A keyboard cue stays in view even when the table is empty or the current
// row is scrolled away. Contrast themes keep a full outline in system colours.
Rectangle {
    required property AppTheme colours
    required property bool keyboardFocus
    required property real headerBottom

    visible: keyboardFocus || colours.highContrast
    width: parent.width
    height: colours.highContrast ? parent.height : 2
    y: colours.highContrast ? 0 : headerBottom - height
    color: colours.highContrast ? "transparent" : colours.accent
    border.color: keyboardFocus ? colours.accent : colours.ink
    border.width: colours.highContrast ? (keyboardFocus ? 2 : 1) : 0
}
