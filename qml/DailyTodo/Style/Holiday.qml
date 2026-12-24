pragma Singleton
import QtQuick

// The holiday look: its switch and its colours. Theme takes these instead of its own while `on`;
// the decorations are in Views/HolidayDecor.qml, which also sets the switch from the settings.
QtObject {
    property bool on: false

    // ---- in place of the Theme colours of the same name ----
    readonly property color toolbar: "#3f231d"          // mulled wine
    readonly property color accent: "#43a37c"           // fir instead of forest green
    readonly property color accentHover: "#54b68d"
    readonly property color accentPressed: "#2f7a5b"
    readonly property color accentTop: "#45a17b"
    readonly property color accentBottom: "#2b7456"
    readonly property color hairline: Qt.rgba(1.0, 0.82, 0.52, 0.11)        // candlelight on the edges
    readonly property color hairlineStrong: Qt.rgba(1.0, 0.82, 0.52, 0.24)

    // ---- the decorations ----
    readonly property var lights: ["#e2574c", "#f0bd5a", "#5cb88a"]         // cranberry, gold, fir
    readonly property color wire: "#6d5a3c"
    readonly property color glow: "#c8433a"
    readonly property color snow: "#fff6ea"
    readonly property color tree: "#16281f"
}
