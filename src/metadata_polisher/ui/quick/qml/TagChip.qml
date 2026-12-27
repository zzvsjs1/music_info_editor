import QtQuick
import QtQuick.Templates as T

// One chip is exactly one tag value. Never split the displayed string on
// punctuation: literal separators are part of the value in multi-value tags.
T.Label {
    id: chip
    property bool highlighted: false
    property bool onSelection: false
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
    font.weight: highlighted ? Font.DemiBold : Font.Normal
    color: highlighted ? (theme.highContrast ? theme.selectedText : theme.accent) : theme.ink
    background: Rectangle {
        radius: 5
        // The edited-value fill is also the table's selection colour. Give
        // each value its own surface when that field is selected.
        color: chip.onSelection && !theme.highContrast ? theme.base
            : chip.highlighted ? theme.selection : theme.controlFill
        border.color: chip.color
        border.width: theme.highContrast ? 1 : 0
    }
}
