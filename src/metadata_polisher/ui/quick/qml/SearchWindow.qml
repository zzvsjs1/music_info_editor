import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window

    required property QtObject lookup

    objectName: "quickSearchWindow"
    title: "Edit search terms"
    width: 600
    height: 310
    minimumWidth: 440
    minimumHeight: 230
    modality: Qt.WindowModal
    color: theme.surface
    AppTheme { id: theme; target: window }
    visible: lookup.searchVisible
    onClosing: lookup.cancelSearch()
    onVisibleChanged: {
        if (visible) {
            album.text = lookup.searchAlbum
            artists.text = lookup.searchArtists
            year.value = lookup.searchYear
            album.forceActiveFocus()
        }
    }

    UiMetrics {
        id: metrics
    }

    WindowPreferences {
        layout: lookup.layoutUi
        window: window
        key: "SearchTermsDialog"
    }

    // Enter and the standard acceptance button publish the same captured draft.
    // The facade rejects stale session state and keeps any error visible here.
    function acceptDraft() {
        lookup.commitSearch(album.text, artists.text, year.value)
    }

    Shortcut {
        sequence: "Escape"
        enabled: window.visible && window.active
        onActivated: lookup.cancelSearch()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: metrics.windowMargin
        spacing: metrics.controlSpacing

        // Keep the error and acceptance actions visible while short windows
        // scroll the form. Larger controls must not push the footer off screen.
        AppScrollView {
            id: searchBody
            objectName: "quickSearchBody"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            contentWidth: availableWidth
            rightPadding: effectiveScrollBarWidth
            clip: true

            GridLayout {
                width: searchBody.availableWidth
                columns: 2
                columnSpacing: metrics.spacingLarge
                rowSpacing: metrics.formRowSpacing

                Label {
                    text: "Album"
                }

                AppTextField {
                    id: album
                    objectName: "quickSearchAlbum"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0

                    onAccepted: window.acceptDraft()
                }

                Label {
                    text: "Artists"
                }

                AppTextField {
                    id: artists
                    objectName: "quickSearchArtists"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Accessible.name: "Search artists"

                    onAccepted: window.acceptDraft()
                }

                Label {
                    Layout.columnSpan: 2
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: 'Separate artists with semicolons. Use double quotes for names such as "A;B".'
                }

                Label {
                    text: "Year"
                }

                AppSpinBox {
                    id: year
                    objectName: "quickSearchYear"
                    to: 9999
                    editable: true
                    textFromValue: function(value) {
                        return value === 0 ? "Any year" : String(value)
                    }

                    valueFromText: function(text) {
                        return text === "Any year" ? 0 : Number(text)
                    }

                    // Commit the editable text before accepting. The number may
                    // otherwise still contain its previous value while it has focus.
                    Keys.onReturnPressed: {
                        value = valueFromText(contentItem.text)
                        window.acceptDraft()
                    }

                    Keys.onEnterPressed: {
                        value = valueFromText(contentItem.text)
                        window.acceptDraft()
                    }
                }

                Label {
                    Layout.columnSpan: 2
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: "Changing search terms clears the selected release, track mapping and approvals based on them."
                }
            }
        }

        ErrorPanel {
            text: lookup.searchError
        }

        RowLayout {
            Layout.alignment: Qt.AlignRight
            spacing: metrics.controlSpacing

            ActionButton {
                objectName: "quickSearchAccept"
                text: "OK"
                highlighted: true
                onClicked: window.acceptDraft()
            }

            ActionButton {
                text: "Cancel"
                onClicked: lookup.cancelSearch()
            }
        }
    }
}
