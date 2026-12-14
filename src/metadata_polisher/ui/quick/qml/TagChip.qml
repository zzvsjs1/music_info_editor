import QtQuick
import QtQuick.Templates as T

// One chip is exactly one tag value. Never split the displayed string on
// punctuation: literal separators are part of the value in multi-value tags.
T.Label {
    id: chip
    property bool highlighted: false
    AppTheme { id: theme; target: chip }

    textFormat: Text.PlainText
    wrapMode: maximumLineCount === 1 ? Text.NoWrap : Text.WrapAnywhere
    elide: maximumLineCount === 1 ? Text.ElideRight : Text.ElideNone
    horizontalAlignment: Text.AlignLeft
    verticalAlignment: Text.AlignVCenter
    leftPadding: 7
    rightPadding: 7
    topPadding: 4
    bottomPadding: 4
    color: highlighted ? (theme.highContrast ? theme.selectedText : theme.accent) : theme.ink
    background: Rectangle {
        radius: 4
        color: chip.highlighted ? theme.selection : theme.surface
        border.color: chip.highlighted ? theme.blend(theme.base, theme.accent, 0.4) : theme.divider
    }
}
