import QtQuick
import QtQuick.Controls
import QtQuick.Window

ApplicationWindow {
    id: frame
    // Extend the toolbar under the caption buttons but keep the native resize
    // frame. Windows uses that frame to draw its rounded outline and shadow.
    readonly property bool integratedTitleBar: Qt.platform.pluginName === "windows"
        && Qt.styleHints.accessibility.contrastPreference !== Qt.HighContrast
    property AppBar appBar: null
    // The Windows backend measures the buttons independently of Qt's scale.
    property size captionButtons: Qt.size(0, 0)
    readonly property int captionInset: integratedTitleBar ? Math.max(160, Math.ceil(captionButtons.width)) : 0
    flags: integratedTitleBar
        ? Qt.Window | Qt.ExpandedClientAreaHint | Qt.NoTitleBarBackgroundHint | Qt.CustomizeWindowHint
            | Qt.WindowSystemMenuHint | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint
        : Qt.Window
    topPadding: compactCaption.visible ? compactCaption.implicitHeight : 0
    AppTheme { id: frameTheme; target: frame }

    // Let Windows own dragging, double-clicking and snapping. Only the
    // application knows which parts of the extended title bar are controls.
    readonly property real captionHeight: !integratedTitleBar ? 0
        : appBar && appBar.visible ? appBar.height : compactCaption.height
    function isCaptionAt(x: real, y: real): bool {
        if (x >= width - captionButtons.width && y < captionButtons.height)
            return false;
        return compactCaption.visible || (appBar !== null && appBar.isCaptionAt(x, y));
    }

    // Short review windows replace the library bar with a compact drag area.
    header: Rectangle {
        id: compactCaption
        visible: frame.integratedTitleBar && (!frame.appBar || !frame.appBar.visible)
        implicitHeight: Math.max(34, Math.ceil(frame.captionButtons.height), caption.implicitHeight + 12)
        color: frameTheme.bar
        Label {
            id: caption
            anchors.fill: parent
            anchors.leftMargin: 16
            anchors.rightMargin: frame.captionInset
            verticalAlignment: Text.AlignVCenter
            text: frame.title
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.weight: Font.DemiBold
            color: frameTheme.ink
        }
    }
}
