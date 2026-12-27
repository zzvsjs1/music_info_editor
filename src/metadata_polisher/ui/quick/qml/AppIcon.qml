import QtQuick
import QtQuick.Shapes

// Stroke icons share a 16 px canvas independently of text metrics and hit area.
// Rotation mirrors the same chevron for navigation and disclosure controls.
Item {
    id: icon
    enum Glyph { Chevron, SmallChevron, Back, Forward, Folder, Search, Review, Edit, Undo, MusicFile, Ready, Pending }

    required property int glyph
    required property color color
    implicitWidth: 16
    implicitHeight: 16
    Accessible.ignored: true

    Shape {
        anchors.centerIn: parent
        width: 16
        height: 16
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: icon.color
            strokeWidth: icon.glyph === AppIcon.Chevron ? 2 : 1.5
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg {
                path: {
                    switch (icon.glyph) {
                    case AppIcon.Chevron: return "M5 2 L11 8 L5 14";
                    case AppIcon.SmallChevron: return "M5.5 3.5 L10 8 L5.5 12.5";
                    case AppIcon.Back: return "M14 8 H2 M7 3 L2 8 L7 13";
                    case AppIcon.Forward: return "M2 8 H14 M9 3 L14 8 L9 13";
                    case AppIcon.Folder: return "M1.5 12.5 V3 Q1.5 2 2.5 2 H6 L8 4 H13 Q14 4 14 5 V6.5 M1.5 13 L3.5 6.5 H15 L13 13 Z";
                    case AppIcon.Search: return "M11.5 6.5 A5 5 0 1 1 1.5 6.5 A5 5 0 1 1 11.5 6.5 M10 10 L14.5 14.5";
                    case AppIcon.Review: return "M1.5 3 H8 M1.5 7 H6.5 M1.5 11 H4 M11 12 V3 L14.5 2 M11 12 A2 2 0 1 1 7 12 A2 2 0 1 1 11 12";
                    case AppIcon.Edit: return "M2 14 L2.7 10.5 L11 2.2 Q12 1.2 13 2.2 L13.8 3 Q14.8 4 13.8 5 L5.5 13.3 Z M9.5 3.7 L12.3 6.5";
                    case AppIcon.Undo: return "M6 2.5 L2 6.5 L6 10.5 M2 6.5 H10 A4 4 0 0 1 10 14.5 H8";
                    case AppIcon.MusicFile: return "M5 14 H3 V2 H9 L13 6 V8 M9 2 V6 H13 M11 12.5 V9 L14 8 M11 12.5 A2 2 0 1 1 7 12.5 A2 2 0 1 1 11 12.5";
                    case AppIcon.Ready: return "M14 8 A6 6 0 1 1 2 8 A6 6 0 1 1 14 8 M5.2 8 L7.3 10.1 L11 6.2";
                    case AppIcon.Pending: return "M13 8 A5 5 0 1 1 3 8 A5 5 0 1 1 13 8";
                    default: return "";
                    }
                }
            }
        }
    }
}
