import QtQuick
import DailyTodo.Style

// The holiday look's decorations, for the whole window: a string of lights in the strip of air
// under the header, fir trees on a snowy hill along the bottom, and a short snowfall when the look
// comes on (at startup, or in the settings). It lies behind the pages and takes no mouse events.
//
// Kept cheap: everything is painted once per window size. The lights change with a short fade every
// few seconds, the snow falls once and is then unloaded, and both hold still while the window is
// not the active one. With the look off nothing here exists.
Item {
    id: decor

    required property var controller
    // may anything move right now?
    readonly property bool live: Holiday.on && visible && Window.active
                                 && Window.visibility !== Window.Hidden && Window.visibility !== Window.Minimized
    readonly property bool snowing: snowfall.active

    Binding { target: Holiday; property: "on"; value: decor.controller ? decor.controller.holidayLook : false }

    Loader {
        anchors.fill: parent
        active: Holiday.on
        sourceComponent: Item {
            // a red glow at the top, and the trees and the snow at the bottom
            Canvas {
                id: scenery
                anchors.fill: parent
                onWidthChanged: requestPaint()
                onHeightChanged: requestPaint()

                function hill(ctx, base, rise, phase, alpha) {
                    ctx.fillStyle = Qt.alpha(Holiday.snow, alpha)
                    ctx.beginPath()
                    ctx.moveTo(0, height)
                    for (let x = 0; x <= width + 20; x += 20)
                        ctx.lineTo(x, height - base - rise * Math.sin(phase + x / 310) - rise * 0.4 * Math.sin(x / 127))
                    ctx.lineTo(width + 20, height)
                    ctx.fill()
                }
                function tree(ctx, x, foot, h) {
                    ctx.beginPath()
                    for (let i = 0; i < 3; i++) {
                        const top = foot - h + i * h * 0.24
                        const w = h * (0.17 + i * 0.075)
                        ctx.moveTo(x, top)
                        ctx.lineTo(x + w, top + h * 0.46)
                        ctx.lineTo(x - w, top + h * 0.46)
                        ctx.closePath()
                    }
                    ctx.fill()
                }
                onPaint: {
                    const ctx = getContext("2d")
                    ctx.reset()
                    const g = ctx.createRadialGradient(width * 0.4, -40, 0, width * 0.4, -40, width * 0.4)
                    g.addColorStop(0, Qt.alpha(Holiday.glow, 0.13))
                    g.addColorStop(1, Qt.alpha(Holiday.glow, 0))
                    ctx.fillStyle = g
                    ctx.fillRect(0, 0, width, height)

                    hill(ctx, 46, 14, 0.6, 0.035)
                    ctx.fillStyle = Qt.alpha(Holiday.tree, 0.75)
                    // [place across the window, height]
                    for (const t of [[0.03, 92], [0.065, 66], [0.105, 78], [0.70, 50],
                                     [0.80, 74], [0.845, 104], [0.885, 70], [0.935, 118], [0.975, 82]])
                        tree(ctx, t[0] * width, height - 24, t[1])
                    hill(ctx, 24, 9, 2.4, 0.07)
                }
            }

            // the string of lights: a wire that sags between its hooks, with the bulbs of each
            // colour in a layer of their own, so that a colour dims as one item
            Item {
                id: garland
                width: parent.width
                height: 10
                readonly property real span: 168           // hook to hook
                readonly property int perSpan: 6
                property int dimmed: 0

                function sag(x) {
                    const t = (x % span) / span
                    return 1 + 4 * 4 * t * (1 - t) * 0.8
                }

                Canvas {
                    anchors.fill: parent
                    onWidthChanged: requestPaint()
                    onPaint: {
                        const ctx = getContext("2d")
                        ctx.reset()
                        ctx.strokeStyle = Holiday.wire
                        ctx.lineWidth = 1
                        ctx.beginPath()
                        ctx.moveTo(0, garland.sag(0))
                        for (let x = 4; x <= width + 4; x += 4) ctx.lineTo(x, garland.sag(x))
                        ctx.stroke()
                    }
                }
                Repeater {
                    model: Holiday.lights
                    Canvas {
                        id: bulbs
                        required property int index
                        required property color modelData
                        anchors.fill: parent
                        opacity: garland.dimmed === index ? 0.45 : 1
                        Behavior on opacity { NumberAnimation { duration: 500 } }
                        onWidthChanged: requestPaint()
                        onPaint: {
                            const ctx = getContext("2d")
                            ctx.reset()
                            const step = garland.span / garland.perSpan
                            for (let i = index; (i + 0.5) * step < width; i += 3) {
                                const x = (i + 0.5) * step
                                const y = garland.sag(x) + 2
                                const g = ctx.createRadialGradient(x, y, 0, x, y, 8)
                                g.addColorStop(0, Qt.alpha(modelData, 0.5))
                                g.addColorStop(1, Qt.alpha(modelData, 0))
                                ctx.fillStyle = g
                                ctx.fillRect(x - 8, 0, 16, height)
                                ctx.fillStyle = modelData
                                ctx.beginPath()
                                ctx.ellipse(x - 2, y - 2, 4, 5)
                                ctx.fill()
                            }
                        }
                    }
                }
                Timer {
                    interval: 4000
                    repeat: true
                    running: decor.live
                    onTriggered: garland.dimmed = (garland.dimmed + 1) % Holiday.lights.length
                }
            }
        }
    }

    // ---- the snowfall: three sheets of flakes, the nearer the bigger and faster ----
    Connections {
        target: Holiday
        function onOnChanged() { snowfall.active = Holiday.on }
    }
    Loader {
        id: snowfall
        anchors.fill: parent
        active: false
        sourceComponent: Item {
            id: sky
            property real progress: 0
            // scattered (0..1), but the same every time
            function scatter(n) { const v = Math.sin(n * 12.9898 + 4.1) * 43758.5453; return v - Math.floor(v) }
            clip: true
            opacity: Math.min(1, progress * 8, (1 - progress) * 5)

            NumberAnimation on progress {
                from: 0
                to: 1
                duration: 24000
                paused: running && !decor.live
                onFinished: snowfall.active = false
            }

            Repeater {
                model: 3
                Item {
                    id: sheet
                    required property int index
                    readonly property real size: 2 + index
                    width: sky.width
                    height: sky.height
                    // it falls a whole number of windows; the second copy above it closes the gap
                    y: (sky.progress * (index + 2) % 1) * height
                    Repeater {
                        model: 36                          // 18 flakes, twice
                        Rectangle {
                            required property int index
                            readonly property int flake: index % 18 + sheet.index * 18
                            x: sky.scatter(flake) * sheet.width
                            y: (sky.scatter(flake + 100) - (index < 18 ? 0 : 1)) * sheet.height
                            width: sheet.size
                            height: sheet.size
                            radius: sheet.size / 2
                            color: Qt.alpha(Holiday.snow, 0.16 + sheet.index * 0.08)
                        }
                    }
                }
            }
        }
    }
}
