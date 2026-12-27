import QtQuick

// Native Windows text editors can drop an edge at fractional DPI. Keep the
// editor, its selection, context menu and input handling, and paint one frame.
Rectangle {
    id: frame

    required property Item editor
    property bool focused: editor.activeFocus
    property bool invalid: false
    readonly property color errorColour: theme.highContrast ? theme.ink : theme.dark ? "#ff8078" : "#c32f25"

    AppTheme { id: theme; target: frame.editor }

    anchors.fill: parent
    radius: 5
    color: theme.base
    border.color: invalid ? errorColour : focused ? theme.accent : theme.highContrast ? theme.ink
        : theme.blend(theme.base, theme.ink, theme.dark ? 0.32 : 0.19)
    border.width: focused || invalid ? 2 : 1

    Binding {
        target: frame.editor.background
        property: "visible"
        value: false
    }
}
