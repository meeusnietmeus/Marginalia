import QtQuick
import DailyTodo.Style

// The startup animation: a spark in the dark, tree rings that grow out of it while the name is written
// in the middle, and then the rings burst open and the app shows through the hole, bent by its edge.
//
// It is one shader (shaders/growthrings.frag), and its three numbers are driven by UniformAnimators:
// those run on the render thread, so it stays smooth while the app is still busy starting behind it.
// Any key, click or turn of the wheel skips to the app; what was pressed still counts there once it
// shows. `page` and `header` are the two parts of the window it covers. It lies over both.
FocusScope {
    id: intro

    required property Item page
    required property Item header
    property bool ready: true                    // the app can be shown (it waits for that)
    property int growTime: 1500
    property int openTime: 1000

    signal finished()

    property bool grown: false                   // grown, or skipped
    readonly property bool opening: grown && ready
    onOpeningChanged: if (opening) {
        pageShot.scheduleUpdate()
        headerShot.scheduleUpdate()
        burst.start()
    }

    // Straight on to the app; when that shows already, it is over.
    function skip() {
        if (opening) { finish(); return }
        burst.duration = openTime * 0.6
        growth.stop()
        grown = true
    }

    property bool over: false
    function finish() {
        if (over) return
        over = true
        finished()
    }

    focus: true
    Component.onCompleted: {
        forceActiveFocus()
        // without a graphics card there are no shaders, so there would be nothing to see
        if (GraphicsInfo.api === GraphicsInfo.Software) Qt.callLater(finish)
    }
    onActiveFocusChanged: if (!activeFocus && Window.active) skip()       // the search was opened, say
    Keys.onPressed: (event) => { skip(); event.accepted = false }
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        hoverEnabled: true                       // (nothing lights up below what can't be seen yet)
        onPressed: (mouse) => { mouse.accepted = !intro.opening; intro.skip() }
        onWheel: (wheel) => { wheel.accepted = !intro.opening; intro.skip() }
    }

    // Growing starts when the window is really on the screen.
    FrameAnimation {
        running: !growth.running && !intro.grown
        onTriggered: if (currentFrame > 1) growth.start()
    }

    Text {
        id: name
        readonly property int letters: Math.round(Math.min(intro.height * 0.115, intro.width * 0.13))
        visible: false                           // (the shader writes it)
        text: "Marginalia"
        font.family: Theme.serifFont
        font.pixelSize: letters
        font.letterSpacing: letters * 0.02
        leftPadding: letters * 0.3
        rightPadding: leftPadding
        color: "white"
    }
    ShaderEffectSource {
        id: nameShot
        sourceItem: name
        visible: false
        smooth: true
        live: false
        textureSize: Qt.size(name.width * 2, name.height * 2)       // it comes closer in the end
    }
    // The app, as it was when the rings opened: what their edge bends.
    ShaderEffectSource { id: pageShot; sourceItem: intro.opening ? intro.page : null; visible: false; live: false }
    ShaderEffectSource { id: headerShot; sourceItem: intro.opening ? intro.header : null; visible: false; live: false }

    ShaderEffect {
        id: rings
        anchors.fill: parent

        property real grow: 0
        property real open: 0
        property real clock: 0
        readonly property real headerPart: intro.height > 0 ? intro.header.height / intro.height : 0
        readonly property size size: Qt.size(width, height)
        readonly property size wordSize: Qt.size(name.width, name.height)
        readonly property color bark: Theme.window
        readonly property color warm: Theme.ambientWarm
        readonly property color cool: Holiday.on ? Holiday.glow : Theme.ringDone
        readonly property color paper: Theme.text
        readonly property var word: nameShot
        readonly property var page: pageShot
        readonly property var header: headerShot
        fragmentShader: "shaders/growthrings.frag.qsb"

        UniformAnimator {
            target: rings; uniform: "clock"
            from: 0; to: 600; duration: 600000
            running: true
        }
        UniformAnimator {
            id: growth
            target: rings; uniform: "grow"
            from: 0; to: 1; duration: intro.growTime
            onFinished: intro.grown = true       // (also when it is stopped)
        }
        UniformAnimator {
            id: burst
            target: rings; uniform: "open"
            from: 0; to: 1; duration: intro.openTime
            onFinished: intro.finish()
        }
    }
}
