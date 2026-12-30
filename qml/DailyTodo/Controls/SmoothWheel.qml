import QtQuick

// The mouse wheel in a list: Qt's own distance (~68 px per notch with the usual 3 lines per notch)
// times `speed`, but eased instead of jumping. A touchpad already sends smooth pixels, which are
// used as they are. `scrolled` fires first, to stop whatever else was moving the list.
WheelHandler {
    id: wheel

    required property Flickable list
    property real speed: 1

    signal scrolled()

    readonly property NumberAnimation ease: NumberAnimation {
        target: wheel.list
        property: "contentY"
        duration: 160
        easing.type: Easing.OutCubic
        onFinished: wheel.list.returnToBounds()
    }

    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
    onWheel: (event) => {
        const minY = list.originY - list.topMargin
        const maxY = Math.max(minY, list.originY + list.contentHeight - list.height + list.bottomMargin)
        const within = y => Math.max(minY, Math.min(maxY, y))
        const from = ease.running ? ease.to : list.contentY
        scrolled()
        list.cancelFlick()
        ease.stop()
        if (event.pixelDelta.y !== 0) {
            list.contentY = within(list.contentY - event.pixelDelta.y * speed)
            list.returnToBounds()              // (the height of a list is an estimate until its rows exist)
            return
        }
        ease.to = within(from - event.angleDelta.y / 120 * Qt.styleHints.wheelScrollLines * (68 / 3) * speed)
        ease.start()
    }
}
