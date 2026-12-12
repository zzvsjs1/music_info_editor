import QtQuick

// Both table implementations use a horizontally synchronised header. Keep
// wheel deltas and keyboard scrolling in the same viewport coordinate system.
WheelHandler {
    required property Flickable viewport
    required property real rowHeight
    orientation: Qt.Horizontal
    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
    target: null

    onWheel: function(event) { scrollWheel(event); }

    function scrollWheel(event) {
        const x = event.pixelDelta.x || event.angleDelta.x / 120 * rowHeight * 3;
        const y = event.pixelDelta.y || event.angleDelta.y / 120 * rowHeight * 3;
        scroll(-x, -y);
    }

    function scroll(dx, dy = 0) {
        // A previous flick can otherwise swallow a change of axis. An accepted
        // diagonal touchpad gesture must also retain its vertical distance.
        viewport.cancelFlick();
        const left = viewport.originX;
        const right = left + Math.max(0, viewport.contentWidth - viewport.width);
        viewport.contentX = Math.max(left, Math.min(right, viewport.contentX + dx));

        if (dy) {
            const top = viewport.originY;
            const bottom = top + Math.max(0, viewport.contentHeight - viewport.height);
            viewport.contentY = Math.max(top, Math.min(bottom, viewport.contentY + dy));
        }
    }

    function openColumnMenu(menu, owner) {
        // The fixed header remains reachable when every column is hidden.
        menu.popup(owner, 0, owner.headerHeight);
        for (let i = 0; i < menu.count; ++i) {
            const item = menu.itemAt(i);
            if (item && item.visible && item.enabled) {
                menu.currentIndex = i;
                item.forceActiveFocus();
                return;
            }
        }
    }
}
