import QtQuick

// Pick the accent from the actual surface, including an explicitly overridden
// desktop palette. Windows contrast themes supply their own matched colour pair.
QtObject {
    // Bind through the owning control so a runtime palette change invalidates
    // each colour. Holding just the Palette object misses that notification.
    required property QtObject target
    readonly property color base: target.palette.base
    readonly property color ink: highContrast ? target.palette.text : dark ? "#ecf1f5" : "#182432"

    readonly property bool highContrast: Qt.styleHints.accessibility.contrastPreference === Qt.HighContrast
    readonly property bool dark: base.hslLightness < 0.5
    readonly property color accent: highContrast ? target.palette.highlight : dark ? "#65b5ff" : "#0067c0"
    readonly property color accentText: highContrast ? target.palette.highlightedText : dark ? "#16191e" : "#ffffff"
    readonly property color selection: highContrast ? accent : blend(base, accent, dark ? 0.22 : 0.10)
    readonly property color selectedText: highContrast ? accentText : ink
    readonly property color surface: highContrast ? base : dark ? "#20252a" : "#f5f7f9"
    readonly property color bar: highContrast ? base : dark ? "#252b31" : "#eef2f5"
    readonly property color divider: highContrast ? ink : dark ? "#37414a" : "#dce3e8"
    readonly property color secondary: highContrast ? ink : dark ? "#b4c0cb" : "#596775"
    readonly property color controlFill: highContrast ? base : blend(base, ink, dark ? 0.11 : 0.065)
    readonly property color hover: highContrast ? accent : blend(base, accent, dark ? 0.16 : 0.085)
    readonly property color rowHover: highContrast ? accent : blend(base, accent, dark ? 0.10 : 0.045)
    readonly property color rowDivider: highContrast ? ink : blend(base, ink, dark ? 0.12 : 0.075)

    // A contrast theme uses the solid highlight for both hover and selection.
    // Draw focus on those fills with the matching highlighted text colour.
    function focusColour(onHighlight) {
        return highContrast && onHighlight ? accentText : accent;
    }

    function blend(base, ink, amount) {
        return Qt.tint(base, Qt.rgba(ink.r, ink.g, ink.b, amount));
    }
}
