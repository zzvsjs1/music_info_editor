import QtQuick

// Pick the accent from the actual surface, including an explicitly overridden
// desktop palette. Windows contrast themes supply their own matched colour pair.
QtObject {
    // Bind through the owning control so a runtime palette change invalidates
    // each colour. Holding just the Palette object misses that notification.
    required property QtObject target
    readonly property color base: target.palette.base
    readonly property color ink: target.palette.text

    readonly property bool highContrast: Qt.styleHints.accessibility.contrastPreference === Qt.HighContrast
    readonly property bool dark: base.hslLightness < 0.5
    readonly property color accent: highContrast ? target.palette.highlight : dark ? "#65b5ff" : "#0067c0"
    readonly property color accentText: highContrast ? target.palette.highlightedText : dark ? "#16191e" : "#ffffff"
    readonly property color selection: highContrast ? accent : blend(base, accent, 0.12)
    readonly property color selectedText: highContrast ? accentText : ink
    readonly property color surface: highContrast ? base : blend(base, ink, 0.035)
    readonly property color divider: highContrast ? ink : blend(base, ink, 0.13)
    readonly property color secondary: highContrast ? ink : blend(base, ink, 0.68)

    function blend(base, ink, amount) {
        return Qt.tint(base, Qt.rgba(ink.r, ink.g, ink.b, amount));
    }
}
