"""Route preview navigation through Nemo's active file view."""

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
gi.require_version("Atk", "1.0")
from gi.repository import Atk, Gdk, GdkX11, Gio, GLib, GObject, Gtk

BUS_NAME = "org.nemo.Preview.Navigation"
BUS_PATH = "/org/nemo/Preview/Navigation"
BUS_XML = """
<node>
  <interface name="org.nemo.Preview.Navigation">
    <method name="Navigate">
      <arg type="i" direction="in" name="keyval" />
      <arg type="s" direction="in" name="currentUri" />
      <arg type="i" direction="in" name="sourceXid" />
    </method>
    <method name="Activate">
      <arg type="i" direction="in" name="sourceXid" />
    </method>
  </interface>
</node>
"""


class PreviewNavigationService:
    def __init__(self):
        self.last_window = None
        self.connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.owner_id = Gio.bus_own_name(
            Gio.BusType.SESSION,
            BUS_NAME,
            Gio.BusNameOwnerFlags.NONE,
            self.on_bus_acquired,
            None,
            self.on_name_lost,
        )

    def on_bus_acquired(self, connection, name):
        node = Gio.DBusNodeInfo.new_for_xml(BUS_XML)
        connection.register_object(BUS_PATH, node.interfaces[0], self.on_method_call, None, None)

    def on_name_lost(self, connection, name):
        print(f"Nemo quick preview: bus name unavailable: {name}")

    def on_method_call(self, connection, sender, path, interface, method, parameters, invocation):
        try:
            if method == "Navigate":
                keyval, current_uri, source_xid = parameters.unpack()
                self.navigate(keyval, current_uri, source_xid)
            elif method == "Activate":
                self.remember_active_window(parameters.unpack()[0])
            invocation.return_value(None)
        except Exception as error:
            invocation.return_error_literal(Gio.dbus_error_quark(), Gio.DBusError.FAILED, str(error))

    def nemo_windows(self):
        return [
            window
            for window in Gtk.Window.list_toplevels()
            if GObject.type_name(window) in ("NemoWindow", "NemoDesktopWindow")
        ]

    def remember_active_window(self, source_xid):
        windows = self.nemo_windows()
        if source_xid:
            source_xid &= 0xFFFFFFFF
            self.last_window = next(
                (
                    window
                    for window in windows
                    if window.get_window() is not None
                    and GdkX11.X11Window.get_xid(window.get_window()) == source_xid
                ),
                None,
            )
            return
        active = next((window for window in windows if window.is_active()), None)
        if active is not None:
            self.last_window = active
        elif self.last_window not in windows:
            self.last_window = next((window for window in windows if window.get_mapped()), None)

    def widgets(self, widget):
        yield widget
        if isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                yield from self.widgets(child)

    def file_widget(self, window):
        widgets = [widget for widget in self.widgets(window) if widget.get_mapped()]
        for widget in widgets:
            if GObject.type_name(widget) == "NemoListView":
                tree = next(
                    (child for child in self.widgets(widget) if isinstance(child, Gtk.TreeView)),
                    None,
                )
                if tree is not None:
                    return tree
        for widget in widgets:
            if GObject.type_name(widget) in (
                "NemoIconContainer",
                "NemoIconViewContainer",
                "NemoIconViewGridContainer",
            ):
                return widget
        return None

    def destination_path(self, tree, direction):
        model = tree.get_model()
        path = tree.get_cursor()[0]
        if path is None:
            selected = tree.get_selection().get_selected_rows()[1]
            if not selected:
                return None
            path = selected[0]

        iterator = model.get_iter(path)
        if direction > 0:
            if tree.row_expanded(path):
                child = model.iter_children(iterator)
                if child is not None:
                    return model.get_path(child)

            current = iterator
            while True:
                sibling = model.iter_next(current)
                if sibling is not None:
                    return model.get_path(sibling)
                parent = model.iter_parent(current)
                if parent is None:
                    return None
                current = parent

        previous = model.iter_previous(iterator)
        if previous is not None:
            path = model.get_path(previous)
            while tree.row_expanded(path):
                count = model.iter_n_children(model.get_iter(path))
                if count == 0:
                    break
                path.append(count - 1)
            return path

        parent = model.iter_parent(iterator)
        return model.get_path(parent) if parent is not None else None

    def navigate_list(self, tree, direction):
        path = self.destination_path(tree, direction)
        if path is None:
            return None
        tree.set_cursor(path, None, False)
        tree.scroll_to_cell(path, None, False, 0.0, 0.0)
        model = tree.get_model()
        return model.get_value(model.get_iter(path), 0).get_uri()

    def show_uri(self, uri):
        self.connection.call(
            "org.nemo.Preview",
            "/org/nemo/Preview",
            "org.nemo.Preview",
            "ShowFile",
            GLib.Variant("(sib)", (uri, 0, False)),
            None,
            Gio.DBusCallFlags.NONE,
            -1,
            None,
            None,
        )

    def icon_labels(self, current_file):
        parent = current_file.get_parent()
        if parent is None:
            return {}

        labels = {}
        enumerator = parent.enumerate_children(
            "standard::name,standard::display-name", Gio.FileQueryInfoFlags.NONE, None
        )
        try:
            while True:
                info = enumerator.next_file(None)
                if info is None:
                    break
                file = parent.get_child(info.get_name())
                label = info.get_display_name()
                if label:
                    labels.setdefault(label, []).append(file.get_uri())
        finally:
            enumerator.close(None)
        return {label: uris[0] for label, uris in labels.items() if len(uris) == 1}

    def selected_icon_uri(self, container, labels):
        accessible = container.get_accessible()
        if Atk.Selection.get_selection_count(accessible) == 0:
            return None
        child = Atk.Selection.ref_selection(accessible, 0)
        return labels.get(Atk.Object.get_name(child))

    def send_key(self, widget, keyval):
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.window = widget.get_bin_window() if isinstance(widget, Gtk.TreeView) else widget.get_window()
        event.set_device(Gdk.Display.get_default().get_default_seat().get_keyboard())
        event.keyval = keyval
        event.state = Gdk.ModifierType(0)
        event.time = Gtk.get_current_event_time()
        widget.emit("key-press-event", event)

    def navigate_icon(self, container, keyval, current_uri):
        current_file = Gio.File.new_for_uri(current_uri)
        labels = self.icon_labels(current_file)
        self.send_key(container, keyval)
        uri = self.selected_icon_uri(container, labels)
        if uri is None or Gio.File.new_for_uri(uri).equal(current_file):
            return None
        return uri

    def navigate(self, keyval, current_uri, source_xid):
        self.remember_active_window(source_xid)
        if self.last_window is None:
            raise RuntimeError("Окно Nemo не найдено")
        widget = self.file_widget(self.last_window)
        if widget is None:
            raise RuntimeError("Активный список файлов Nemo не найден")

        uri = None
        if isinstance(widget, Gtk.TreeView):
            if keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
                uri = self.navigate_list(widget, -1 if keyval == Gdk.KEY_Up else 1)
            else:
                self.send_key(widget, keyval)
        else:
            uri = self.navigate_icon(widget, keyval, current_uri)
        if uri is not None:
            self.show_uri(uri)


_navigation_service = PreviewNavigationService()
