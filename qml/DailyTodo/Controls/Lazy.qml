import QtQuick
import QtQuick.Controls

// Something that is only made the first time it is needed: a menu, a calendar, an editor. In a list
// that matters: what a row makes while it scrolls into view is what makes the scrolling stutter.
//
//   Lazy { id: menu; sourceComponent: AppMenu { ... } }
//   ... menu.get().popup()
//
// It takes no room in a layout. Until it is made, `item` is null; `open` says whether the popup or
// menu in it is showing, and toggle() opens or closes that.
Loader {
    id: lazy

    readonly property bool open: item !== null && item.visible === true

    active: false
    visible: false

    function get() {
        active = true
        return item
    }
    function toggle() {
        if (open) item.close()
        else get().open()
    }

    // A popup belongs to the item this is in (it is placed by it, and a press on it is not a press
    // outside), not to this loader. A dialog finds its own place.
    onLoaded: if (item instanceof Popup && !item.modal && item.parent === lazy) item.parent = lazy.parent
}
