import QtQuick
import DailyTodo.Style

// A piece of a ruler: a hairline with a tick every few pixels, every fifth one longer. Upright (the
// line at the left) or lying down (the line along the bottom). The ticks follow `offset`, so that
// pieces next to each other run on evenly. Drawn by a shader: a long one has a hundred ticks.
ShaderEffect {
    property bool vertical: false
    property real interval: 8
    property real offset: 0                      // where on the whole ruler this piece starts
    property real shortTick: 4
    property real longTick: 9
    property real fadeFrom: vertical ? height : width     // it fades out from here to its end

    readonly property real upright: vertical ? 1 : 0
    readonly property size size: Qt.size(width, height)
    readonly property color lineColor: Theme.hairlineStrong
    readonly property color tickColor: Theme.hairline
    fragmentShader: "shaders/ruler.frag.qsb"
}
