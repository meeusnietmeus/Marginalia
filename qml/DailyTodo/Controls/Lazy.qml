import QtQuick

// Something that is only made the first time it is needed: a menu, a calendar, an editor. In a list
// that matters: what a row makes while it scrolls into view is what makes the scrolling stutter.
//
//   Lazy { id: menu; sourceComponent: AppMenu { ... } }
//   ... menu.get().popup()
//
// It takes no room in a layout. Until it is made, `item` is null.
Loader {
    active: false
    visible: false

    function get() {
        active = true
        return item
    }
}
