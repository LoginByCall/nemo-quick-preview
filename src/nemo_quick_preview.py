#!/usr/bin/python3
"""D-Bus quick previewer for common file formats in Nemo."""

import bisect
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
import cairo

# X11 (XWayland under Wayland) is the only backend where a window can read and set its own
# place on the screen, so that is where the remembered position works. Wayland, used when
# there is no X server, only keeps the size. Gdk picks its backend as it is imported, so this
# has to come first.
os.environ.setdefault("GDK_BACKEND", "x11,wayland")

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gst", "1.0")
gi.require_version("GstPbutils", "1.0")
gi.require_version("GtkSource", "4")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, GdkX11, Gio, GLib, Gst, GstPbutils, Gtk, GtkSource, Pango

from nemo_quick_preview_formats import (
    MAX_TEXT_BYTES,
    MAX_TEXT_LINE_CHARS,
    open_document_renderer,
    archive_format,
    cancel_conversions,
    SheetRenderer,
    ConversionStopped,
    convert_sheet_pages,
    convert_sheet,
    convert_to_pdf,
    frozen_panes,
    frozen_sizes,
    sheet_info,
    convert_ai_to_pdf,
    convert_onenote_to_pdf,
    format_kind,
    list_archive,
    is_number,
    is_spreadsheet,
    open_workbook,
    prepare_font,
    read_text,
    read_table,
    register_font,
    render_html_to_pdf,
    render_markdown_to_pdf,
    render_dwg_preview,
    render_image_preview,
    render_huge_image_preview,
    render_model_preview,
    render_raw_preview,
    spreadsheet_page_limit,
    table_clipboard_text,
)


CONFIG_PATH = Path(GLib.get_user_config_dir()) / "nemo-quick-preview" / "geometry.json"
BUS_NAME = "org.nemo.Preview"
BUS_PATH = "/org/nemo/Preview"
NAVIGATION_NAME = "org.nemo.Preview.Navigation"
NAVIGATION_PATH = "/org/nemo/Preview/Navigation"
BUS_XML = """
<node>
  <interface name="org.nemo.Preview">
    <method name="ShowFile">
      <arg type="s" direction="in" name="uri" />
      <arg type="i" direction="in" name="xid" />
      <arg type="b" direction="in" name="closeIfAlreadyShown" />
    </method>
    <method name="Close" />
  </interface>
</node>
"""

CONTINUOUS_MARGIN = 2
PAGE_CACHE_MARGIN = 16
ROWS_PER_SLICE = 2000


class SheetDocument:
    """The PDF made of a spreadsheet sheet, and what the sheet holds; None when it was made as
    print pages."""

    def __init__(self, pdf, info=None):
        self.pdf = pdf
        self.info = info


class SheetView:
    """A spreadsheet sheet shown as one continuous table.

    The sheet is the single page of a PDF LibreOffice made of it. Only what is visible is
    rendered from the page's display list, in tiles wider than the viewport so that scrolling
    mostly just moves them; the frozen rows and columns stay at the top and at the left.
    """

    MARGIN = 240  # device pixels rendered beyond the viewport
    PARTS = ("body", "head", "side", "corner")

    def __init__(self, renderer, frozen_width, frozen_height):
        self.renderer = renderer
        self.frozen = (frozen_width, frozen_height)  # points
        self.offset = [frozen_width, frozen_height]  # the sheet point, in points, at the top left of the scrolling part
        self.zoom = 1.0
        self.tiles = {}
        self.pixels_per_point = 0.0
        self.view = (0, 0)
        self.size = (0, 0)        # the sheet in device pixels
        self.frozen_px = (0, 0)   # the frozen columns and rows in device pixels

    def natural_size(self):
        """The sheet in screen pixels at its zoom: what the window is sized to."""
        factor = self.zoom * 96 / 72
        return math.ceil(self.renderer.width * factor), math.ceil(self.renderer.height * factor)

    def configure(self, width, height, scale_factor):
        """Fit to a viewport of width × height device pixels on a window of scale_factor."""
        pixels_per_point = self.zoom * 96 / 72 * scale_factor
        if pixels_per_point != self.pixels_per_point:
            self.pixels_per_point = pixels_per_point
            self.tiles.clear()
        self.view = (width, height)
        self.size = (
            math.ceil(self.renderer.width * pixels_per_point),
            math.ceil(self.renderer.height * pixels_per_point),
        )
        # Keep half of the viewport to the scrolling part even when the frozen area is large.
        frozen_x = min(round(self.frozen[0] * pixels_per_point), width // 2)
        frozen_y = min(round(self.frozen[1] * pixels_per_point), height // 2)
        self.frozen_px = (frozen_x, frozen_y)
        # The scrolling part starts right under the frozen rows and right of the frozen columns.
        limit_x = max(self.frozen[0], self.renderer.width - (width - frozen_x) / pixels_per_point)
        limit_y = max(self.frozen[1], self.renderer.height - (height - frozen_y) / pixels_per_point)
        self.offset[0] = min(max(self.frozen[0], self.offset[0]), limit_x)
        self.offset[1] = min(max(self.frozen[1], self.offset[1]), limit_y)

    def regions(self):
        """The parts of the canvas as (x, y, width, height, sheet x, sheet y) in device pixels:
        the scrolling part, the frozen rows, the frozen columns and their corner.

        The sheet point shown at the top left of a part is sheet x, sheet y.
        """
        width, height = self.view
        frozen_x, frozen_y = self.frozen_px
        origin_x, origin_y = (round(value * self.pixels_per_point) for value in self.offset)
        return (
            (frozen_x, frozen_y, width - frozen_x, height - frozen_y, origin_x, origin_y),
            (frozen_x, 0, width - frozen_x, frozen_y, origin_x, 0),
            (0, frozen_y, frozen_x, height - frozen_y, 0, origin_y),
            (0, 0, frozen_x, frozen_y, 0, 0),
        )

    def tile(self, name, x0, y0, x1, y1):
        """The tile holding the part (x0, y0)–(x1, y1) of the sheet: its top left on the sheet
        and its pixels. A tile is rendered with a margin, so that scrolling mostly just moves it."""
        tile = self.tiles.get(name)
        if tile is None or not (tile[0] <= x0 and tile[1] <= y0 and tile[2] >= x1 and tile[3] >= y1):
            left, top = max(0, x0 - self.MARGIN), max(0, y0 - self.MARGIN)
            right, bottom = min(self.size[0], x1 + self.MARGIN), min(self.size[1], y1 + self.MARGIN)
            ppp = self.pixels_per_point
            # A third of a pixel inside the tile: the pixels rendered are exactly those of the tile.
            samples, width, height = self.renderer.render(
                (left + 0.3) / ppp, (top + 0.3) / ppp, (right - 0.3) / ppp, (bottom - 0.3) / ppp, ppp
            )
            pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(
                GLib.Bytes.new(samples), GdkPixbuf.Colorspace.RGB, False, 8, width, height, width * 3
            )
            tile = self.tiles[name] = (left, top, right, bottom, pixbuf)
        return tile[0], tile[1], tile[4]

    def draw(self, context, width, height, scale_factor, highlighted=()):
        """Paint the sheet into the context, which is width × height device pixels, with the
        highlighted words (their boxes in points) over it."""
        self.configure(width, height, scale_factor)
        context.save()
        # From here on everything is in device pixels: a unit of the context would be a logical
        # pixel, which is scale_factor of them wide. The window's own place is kept.
        matrix = context.get_matrix()
        context.set_matrix(cairo.Matrix(1 / scale_factor, 0, 0, 1 / scale_factor, matrix.x0, matrix.y0))
        boxes = {}
        for name, region in zip(self.PARTS, self.regions()):
            canvas_x, canvas_y, view_w, view_h, x, y = region
            need_w, need_h = min(view_w, self.size[0] - x), min(view_h, self.size[1] - y)
            if need_w > 0 and need_h > 0:
                tile_x, tile_y, pixbuf = self.tile(name, x, y, x + need_w, y + need_h)
                context.save()
                context.rectangle(canvas_x, canvas_y, view_w, view_h)
                context.clip()
                Gdk.cairo_set_source_pixbuf(context, pixbuf, canvas_x + tile_x - x, canvas_y + tile_y - y)
                context.paint()
                context.restore()
            boxes[name] = (region, [])
        for word in highlighted:
            name, box = self.place(word[0], word[1], word[2], word[3])
            if name is not None:
                boxes[name][1].append(box)
        context.set_source_rgba(0.2, 0.4, 0.95, 0.35)
        for region, rects in boxes.values():
            if rects:
                context.save()
                context.rectangle(*region[:4])
                context.clip()
                for rect in rects:
                    context.rectangle(*rect)
                context.fill()
                context.restore()
        context.restore()

    def place(self, x0, y0, x1, y1):
        """The part of the canvas that shows a box of the sheet (points), and the box on the
        canvas in device pixels; None for a box beyond the sheet."""
        ppp = self.pixels_per_point
        if y1 > self.renderer.height + 0.5 or x1 > self.renderer.width + 0.5:
            return None, None
        if y1 <= self.frozen[1] + 0.5:
            name = "corner" if x1 <= self.frozen[0] + 0.5 else "head"
        elif x1 <= self.frozen[0] + 0.5:
            name = "side"
        else:
            name = "body"
        canvas_x, canvas_y, _, _, sheet_x, sheet_y = self.regions()[self.PARTS.index(name)]
        box = (
            canvas_x + x0 * ppp - sheet_x, canvas_y + y0 * ppp - sheet_y,
            (x1 - x0) * ppp, (y1 - y0) * ppp,
        )
        return name, box

    def sheet_rects(self, left, top, right, bottom):
        """The parts of the sheet, in points, shown inside a rectangle of the canvas (device pixels)."""
        ppp = self.pixels_per_point
        rects = []
        for canvas_x, canvas_y, view_w, view_h, sheet_x, sheet_y in self.regions():
            x0, y0 = max(left, canvas_x), max(top, canvas_y)
            x1, y1 = min(right, canvas_x + view_w), min(bottom, canvas_y + view_h)
            if x1 > x0 and y1 > y0:
                rects.append((
                    max(0.0, (sheet_x + x0 - canvas_x) / ppp),
                    max(0.0, (sheet_y + y0 - canvas_y) / ppp),
                    min(float(self.renderer.width), (sheet_x + x1 - canvas_x) / ppp),
                    min(float(self.renderer.height), (sheet_y + y1 - canvas_y) / ppp),
                ))
        return rects

    def words_inside(self, rects):
        """The words of the sheet inside any of the rectangles (points), in reading order."""
        if not rects:
            return []
        words, tops = self.renderer.words, self.renderer.tops
        # The words are in reading order: only those lying in the rows of the rectangle are looked at.
        low = bisect.bisect_left(tops, min(rect[1] for rect in rects) - 100)
        high = bisect.bisect_right(tops, max(rect[3] for rect in rects))
        return [
            word for word in words[low:high]
            if any(word[0] < rect[2] and word[2] > rect[0] and word[1] < rect[3] and word[3] > rect[1]
                   for rect in rects)
        ]

    @staticmethod
    def text_of(words):
        """The words as text: a line for every row of the sheet, the cells separated by tabs."""
        lines = []
        previous = None
        for word in words:
            if previous is None or abs(word[1] - previous[1]) > 3:
                lines.append([word[4]])
            else:
                lines[-1].append((" " if word[5:7] == previous[5:7] else "\t") + word[4])
            previous = word
        return "\n".join("".join(parts) for parts in lines)

    def scroll(self, dx, dy, width, height, scale_factor):
        """Move the sheet by dx, dy device pixels; whether it moved."""
        before = tuple(self.offset)
        ppp = self.zoom * 96 / 72 * scale_factor
        # Whole pixels only, so that the text is drawn the same way wherever the sheet is.
        if dx:
            self.offset[0] = (round(self.offset[0] * ppp) + dx) / ppp
        if dy:
            self.offset[1] = (round(self.offset[1] * ppp) + dy) / ppp
        self.configure(width, height, scale_factor)
        return tuple(self.offset) != before

    def zoom_to(self, zoom, width, height, scale_factor):
        """Set the zoom, keeping the sheet point under the centre of the scrolling part where it is."""
        self.configure(width, height, scale_factor)
        frozen_x, frozen_y = self.frozen_px
        centre = (
            self.offset[0] + (width - frozen_x) / self.pixels_per_point / 2,
            self.offset[1] + (height - frozen_y) / self.pixels_per_point / 2,
        )
        self.zoom = zoom
        self.configure(width, height, scale_factor)
        frozen_x, frozen_y = self.frozen_px
        self.offset = [
            centre[0] - (width - frozen_x) / self.pixels_per_point / 2,
            centre[1] - (height - frozen_y) / self.pixels_per_point / 2,
        ]
        self.configure(width, height, scale_factor)


class Workbook:
    """The sheets of an open spreadsheet and the PDFs the viewed ones were converted to."""

    def __init__(self, path, source, names, directory):
        self.path = path            # the file the user chose: settings and page limits are keyed to it
        self.source = source        # the file its sheets are exported from
        self.names = names          # the sheets that are not hidden
        self.directory = directory  # TemporaryDirectory for the converted sheets and their pages
        self.pdfs = {}              # sheet index -> SheetDocument
        self.pages = {}             # sheet index -> where the viewer left the sheet: a page or a scroll position
        self.active = 0
        self.pending = None         # the sheet being converted for the viewer, if any
        self.request = 0            # the sheet conversion asked for last
        self.switched = False       # whether the viewer moved to another sheet
        self.sidecar_path = None    # where the settings of the workbook are saved, with its content hash
        self.content_hash = None
        self.data = {}
        self.panes = {}             # sheet name -> (frozen columns, frozen rows)
        self.frozen = {}            # sheet name -> (width, height) of those in points, once measured
        self.measuring = None       # the thread having LibreOffice measure them

    @property
    def has_tabs(self):
        return len(self.names) > 1

    @property
    def current(self):
        """The sheet the viewer is on: the one it is switching to, while it is being converted."""
        return self.active if self.pending is None else self.pending

    def measure(self, path, source, directory):
        """Have the frozen rows and columns of the sheets measured in the background."""
        try:
            self.panes = frozen_panes(path)  # the user's file: LibreOffice loses the panes when it converts it
        except (LookupError, OSError, RuntimeError) as error:
            print(f"Не удалось найти закреплённые области: {error}", file=sys.stderr)
            return
        if self.panes:
            self.measuring = threading.Thread(
                target=self.finish_measuring, args=(path, source, directory), daemon=True
            )
            self.measuring.start()

    def finish_measuring(self, path, source, directory):
        try:
            self.frozen = frozen_sizes(path, source, directory, self.panes)
        except ConversionStopped:
            pass  # the workbook was closed meanwhile
        except Exception as error:
            print(f"Не удалось измерить закреплённые области: {error}", file=sys.stderr)

    def frozen_size(self, name):
        """The (width, height) in points of the frozen columns and rows of a sheet."""
        if self.measuring is not None:
            self.measuring.join()
        return self.frozen.get(name, (0.0, 0.0))


class PreviewWindow(Gtk.Window):
    def __init__(self, navigate_callback=None):
        super().__init__(title="Nemo Preview")
        self.navigate_callback = navigate_callback
        self.current_uri = None
        self.preview_generation = 0
        self.playbin = None
        self.bus_watch_id = None
        self.audio_scale = None
        self.audio_play_button = None
        self.audio_time_label = None
        self.audio_position_timeout_id = 0
        self.audio_duration = Gst.CLOCK_TIME_NONE
        self.audio_ended = False
        self.media_sidecar_path = None
        self.media_content_hash = None
        self.media_position = 0.0
        self.media_user_interacted = False
        self.media_metadata_reset = False
        self.media_restore_attempts = 0
        self.media_last_save_time = 0.0
        self.media_seek_timeout_id = 0
        self.media_seek_stop_timeout_id = 0
        self.media_seek_direction = 0
        self.media_seek_step = 1.0
        self.image_pixbuf = None
        self.pdf_path = None
        self.pdf_page_count = 0
        self.pdf_page_index = 0
        self.pdf_sidecar_path = None
        self.pdf_content_hash = None
        self.pdf_temp_dir = None
        self.workbook = None
        self.sheet_tabs = []
        self.table_tree = None
        self.table_anchor = None
        self.font_temp_dir = None
        self.pdf_drawing_area = None
        self.sheet = None
        self.sheet_position_timeout_id = 0
        self.pdf_reflowable = False
        self.pdf_render_lock = threading.RLock()
        self.pdf_text_document = None
        self.pdf_text_document_key = None
        self.pdf_page_in_flight = False
        self.pdf_page_words = {}
        self.pdf_page_lines = {}
        self.pdf_selection = None
        self.pdf_selection_text = ""
        self.pdf_selecting = False
        self.pdf_select_origin = None
        self.pdf_select_current = None
        self.x11_clip_owner = None
        self.image_drawing_area = None
        self.font_targets = []
        self.zoom = 1.0
        self.zoom_sidecar_path = None
        self.zoom_content_hash = None
        self.zoom_user_interacted = False
        self.image_pan_x = 0.0
        self.image_pan_y = 0.0
        self.drag_origin = None
        self.continuous = False
        self.continuous_page_sizes = None
        self.continuous_layout = []
        self.continuous_layout_width = 0
        self.continuous_total_height = 0.0
        self.continuous_offset_x = 0.0
        self.continuous_offset_y = 0.0
        self.continuous_pixbufs = {}
        self.continuous_keep = ()
        self.continuous_prefetching = set()
        self.continuous_page_timeout_id = 0
        self.file_title = "Nemo Preview"
        self.title_timeout_id = 0
        self.focus_source_id = 0
        self.geometry_restore_source_id = 0
        self.control_key_pressed = False
        self.remember_geometry = False
        self.saved_geometry = None
        self.load_geometry()

        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_keep_above(True)
        self.set_resizable(True)
        self.set_size_request(240, 160)
        self.set_default_size(800, 600)

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.sheet_bar = Gtk.Box(spacing=2)
        self.sheet_scroller = Gtk.ScrolledWindow()
        self.sheet_scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        self.sheet_scroller.add(self.sheet_bar)
        self.sheet_scroller.set_no_show_all(True)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.pack_start(self.content, True, True, 0)
        root.pack_end(self.sheet_scroller, False, False, 0)
        self.add(root)
        self.connect("key-press-event", self.on_key_press)
        self.connect("key-release-event", self.on_key_release)
        self.connect("focus-out-event", self.on_focus_out)
        self.connect("delete-event", self.on_delete)
        self.connect("map-event", self.on_map_event)
        self.connect("window-state-event", self.on_window_state_event)
        self.connect("configure-event", self.on_configure_event)

        style = Gtk.CssProvider()
        style.load_from_data(
            b"window { background: #111; }"
            b" .preview-label { color: #eee; }"
            b" .preview-message { color: #eee; padding: 24px; }"
            b" .preview-status { color: #eee; padding: 6px 12px; }"
        )
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def local_path(self, file):
        path = file.get_path()
        if path is None:
            raise RuntimeError("Этот тип предпросмотра доступен только для локальных файлов")
        return path

    def monitor_size(self):
        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        if monitor is None:
            return 1280, 720
        geometry = monitor.get_geometry()
        return geometry.width, geometry.height

    def load_geometry(self):
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            geometry = tuple(int(data[key]) for key in ("x", "y", "width", "height"))
            if geometry[2] < 240 or geometry[3] < 160:
                raise ValueError("Некорректный размер окна")
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
            print(f"Не удалось загрузить геометрию: {error}", file=sys.stderr)
            return
        self.saved_geometry = geometry
        self.remember_geometry = True

    def save_geometry(self):
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        x, y, width, height = self.saved_geometry
        temporary = CONFIG_PATH.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({"x": x, "y": y, "width": width, "height": height}),
            encoding="utf-8",
        )
        temporary.replace(CONFIG_PATH)

    def update_title(self):
        title = self.file_title
        if self.workbook is not None and self.workbook.has_tabs:
            title += f" — {self.workbook.names[self.workbook.active]}"
        if self.pdf_path is not None and self.pdf_page_count:
            title += f" — {self.pdf_page_index + 1}/{self.pdf_page_count}"
        self.set_title(title)

    def restore_title(self):
        self.title_timeout_id = 0
        self.update_title()
        return False

    def show_status(self, text):
        if self.title_timeout_id:
            GLib.Source.remove(self.title_timeout_id)
        self.set_title(text)
        self.title_timeout_id = GLib.timeout_add(1500, self.restore_title)

    def current_geometry(self):
        gdk_window = self.get_window()
        if gdk_window is None:
            x, y = self.get_position()
        else:
            frame = gdk_window.get_frame_extents()
            x, y = frame.x, frame.y
        width, height = self.get_size()
        return x, y, width, height

    def update_saved_geometry(self):
        if (
            not self.remember_geometry
            or self.geometry_restore_source_id
            or not self.get_visible()
        ):
            return False
        geometry = self.current_geometry()
        if geometry != self.saved_geometry:
            self.saved_geometry = geometry
            try:
                self.save_geometry()
            except OSError as error:
                self.show_status(f"Nemo Preview — ошибка: {error}")
        return False

    def on_configure_event(self, widget, event):
        self.update_saved_geometry()
        return False

    def toggle_geometry(self):
        if self.remember_geometry:
            self.remember_geometry = False
            self.saved_geometry = None
            try:
                CONFIG_PATH.unlink(missing_ok=True)
            except OSError as error:
                self.show_status(f"Nemo Preview — ошибка: {error}")
                return
            self.show_status("Nemo Preview — запоминание геометрии отключено")
            return

        self.saved_geometry = self.current_geometry()
        try:
            self.save_geometry()
        except OSError as error:
            self.saved_geometry = None
            self.show_status(f"Nemo Preview — ошибка: {error}")
            return
        self.remember_geometry = True
        self.show_status("Nemo Preview — геометрия запомнена")

    def present_preview(self, default_width, default_height):
        if self.geometry_restore_source_id:
            GLib.Source.remove(self.geometry_restore_source_id)
        self.geometry_restore_source_id = GLib.idle_add(self.finish_geometry_restore)
        self.set_default_size(default_width, default_height)
        self.show_all()
        if self.remember_geometry and self.saved_geometry is not None:
            x, y, width, height = self.saved_geometry
            self.resize(width, height)
            self.move(x, y)
        else:
            self.resize(default_width, default_height)
        self.deiconify()
        self.present()
        self.schedule_focus()

    def finish_geometry_restore(self):
        self.geometry_restore_source_id = 0
        return False

    def schedule_focus(self):
        if not self.focus_source_id:
            self.focus_source_id = GLib.idle_add(self.focus_preview)

    def focus_preview(self):
        self.focus_source_id = 0
        if not self.get_visible():
            return False
        gdk_window = self.get_window()
        if gdk_window is not None and gdk_window.is_viewable():
            if isinstance(gdk_window, GdkX11.X11Window):
                gdk_window.set_events(
                    gdk_window.get_events() | Gdk.EventMask.PROPERTY_CHANGE_MASK
                )
                timestamp = GdkX11.x11_get_server_time(gdk_window)
            else:
                timestamp = Gtk.get_current_event_time()
            gdk_window.raise_()
            gdk_window.focus(timestamp)
        return False

    def on_map_event(self, widget, event):
        self.schedule_focus()
        return False

    def on_window_state_event(self, widget, event):
        iconic = Gdk.WindowState.ICONIFIED
        if event.changed_mask & iconic and not event.new_window_state & iconic:
            self.schedule_focus()
        tiled = (
            Gdk.WindowState.TILED
            | Gdk.WindowState.TOP_TILED
            | Gdk.WindowState.BOTTOM_TILED
            | Gdk.WindowState.LEFT_TILED
            | Gdk.WindowState.RIGHT_TILED
        )
        if event.changed_mask & tiled:
            GLib.idle_add(self.update_saved_geometry)
        return False

    def stop_playback(self):
        self.stop_media_seek()
        try:
            self.save_media_position()
        except OSError as error:
            print(f"Не удалось сохранить позицию медиа: {error}", file=sys.stderr)
        if self.playbin is not None:
            self.playbin.set_state(Gst.State.NULL)
            self.playbin = None
        if self.bus_watch_id is not None:
            GLib.Source.remove(self.bus_watch_id)
            self.bus_watch_id = None
        if self.audio_position_timeout_id:
            GLib.Source.remove(self.audio_position_timeout_id)
            self.audio_position_timeout_id = 0
        self.audio_scale = None
        self.audio_play_button = None
        self.audio_time_label = None
        self.audio_duration = Gst.CLOCK_TIME_NONE
        self.audio_ended = False
        self.media_sidecar_path = None
        self.media_content_hash = None
        self.media_position = 0.0
        self.media_user_interacted = False
        self.media_metadata_reset = False
        self.media_restore_attempts = 0
        self.media_last_save_time = 0.0
        self.media_seek_direction = 0
        self.media_seek_step = 1.0

    def close_pdf_document(self):
        if self.pdf_text_document is not None:
            try:
                self.pdf_text_document.close()
            except Exception:
                pass
        self.pdf_text_document = None
        self.pdf_text_document_key = None

    def clear_pdf(self):
        with self.pdf_render_lock:
            self.close_pdf_document()
        if self.continuous_page_timeout_id:
            GLib.Source.remove(self.continuous_page_timeout_id)
            self.continuous_page_timeout_id = 0
        if self.sheet_position_timeout_id:
            GLib.Source.remove(self.sheet_position_timeout_id)
            self.sheet_position_timeout_id = 0
        self.pdf_path = None
        self.pdf_page_count = 0
        self.pdf_page_index = 0
        self.pdf_sidecar_path = None
        self.pdf_content_hash = None
        self.pdf_drawing_area = None
        self.pdf_reflowable = False
        self.continuous = False
        self.continuous_page_sizes = None
        self.continuous_layout = []
        self.continuous_layout_width = 0
        self.continuous_pixbufs = {}
        self.continuous_keep = ()
        self.continuous_prefetching = set()
        if self.pdf_temp_dir is not None:
            self.pdf_temp_dir.cleanup()
            self.pdf_temp_dir = None
        self.pdf_page_in_flight = False
        self.pdf_page_words = {}
        self.pdf_page_lines = {}
        self.pdf_selection = None
        self.pdf_selection_text = ""
        self.pdf_selecting = False
        self.pdf_select_origin = None
        self.pdf_select_current = None

    def clear_font(self):
        if self.font_temp_dir is not None:
            self.font_temp_dir.cleanup()
            self.font_temp_dir = None

    def reset_zoom(self):
        self.zoom = 1.0
        self.zoom_sidecar_path = None
        self.zoom_content_hash = None
        self.zoom_user_interacted = False

    def swap_content(self, widget):
        for child in self.content.get_children():
            self.content.remove(child)
        self.content.pack_start(widget, True, True, 0)

    def replace_content(self, widget):
        self.stop_playback()
        self.save_sheet_position()
        self.close_sheet()
        self.clear_pdf()
        self.clear_font()
        self.image_pixbuf = None
        self.image_drawing_area = None
        self.font_targets = []
        self.table_tree = None
        self.table_anchor = None
        self.image_pan_x = 0.0
        self.image_pan_y = 0.0
        self.drag_origin = None
        self.swap_content(widget)

    def show_message(self, text):
        label = Gtk.Label(label=text, wrap=True, justify=Gtk.Justification.CENTER)
        label.get_style_context().add_class("preview-message")
        self.replace_content(label)
        self.update_title()
        self.present_preview(480, 180)

    def create_image_canvas(self):
        image = Gtk.DrawingArea()
        image.set_size_request(1, 1)
        image.set_can_focus(False)
        image.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.SCROLL_MASK
            | Gdk.EventMask.SMOOTH_SCROLL_MASK
        )
        image.connect("draw", self.draw_image)
        image.connect("scroll-event", self.on_canvas_scroll)
        image.connect("button-press-event", self.on_canvas_button_press)
        image.connect("button-release-event", self.on_canvas_button_release)
        image.connect("motion-notify-event", self.on_canvas_motion)
        return image

    def scroll_deltas(self, event):
        if event.direction == Gdk.ScrollDirection.SMOOTH:
            return event.delta_x * 60, event.delta_y * 60
        dx = 60 if event.direction == Gdk.ScrollDirection.RIGHT else 0
        dy = 60 if event.direction == Gdk.ScrollDirection.DOWN else 0
        if event.direction == Gdk.ScrollDirection.LEFT:
            dx = -60
        elif event.direction == Gdk.ScrollDirection.UP:
            dy = -60
        return dx, dy

    def clamp_image_pan(self, widget):
        if self.image_pixbuf is None:
            return
        allocation = widget.get_allocation()
        width = self.image_pixbuf.get_width()
        height = self.image_pixbuf.get_height()
        scale = min(allocation.width / width, allocation.height / height) * self.zoom
        max_x = max(0.0, (width * scale - allocation.width) / 2)
        max_y = max(0.0, (height * scale - allocation.height) / 2)
        self.image_pan_x = max(-max_x, min(max_x, self.image_pan_x))
        self.image_pan_y = max(-max_y, min(max_y, self.image_pan_y))

    def on_canvas_scroll(self, widget, event):
        dx, dy = self.scroll_deltas(event)
        if dx == 0 and dy == 0:
            return True
        if self.sheet is not None:
            factor = widget.get_scale_factor()
            self.scroll_sheet(widget, dx * factor, dy * factor)
            return True
        if self.continuous:
            self.scroll_continuous(dx, dy)
        elif self.pdf_path is not None:
            self.scroll_pdf_page(widget, dx, dy)
        else:
            self.image_pan_x -= dx
            self.image_pan_y -= dy
            self.clamp_image_pan(widget)
            widget.queue_draw()
        return True

    def scroll_pdf_page(self, widget, dx, dy):
        allocation = widget.get_allocation()
        width = self.image_pixbuf.get_width()
        height = self.image_pixbuf.get_height()
        scale = min(allocation.width / width, allocation.height / height) * self.zoom
        max_x = max(0.0, (width * scale - allocation.width) / 2)
        max_y = max(0.0, (height * scale - allocation.height) / 2)
        target_x = max(-max_x, min(max_x, self.image_pan_x - dx))
        target_y = max(-max_y, min(max_y, self.image_pan_y - dy))
        moved_x = target_x != self.image_pan_x
        moved_y = target_y != self.image_pan_y
        if moved_x or moved_y:
            self.image_pan_x = target_x
            self.image_pan_y = target_y
            widget.queue_draw()
        if dy and not moved_y:
            self.change_pdf_page(1 if dy > 0 else -1)
        elif dx and not moved_x:
            self.change_pdf_page(1 if dx > 0 else -1)

    @staticmethod
    def event_button_number(event):
        button = event.button
        if isinstance(button, int):
            return button
        return getattr(button, "button", 0)

    def on_canvas_button_press(self, widget, event):
        if self.event_button_number(event) == 1:
            if self.pdf_path is not None or self.sheet is not None:
                self.pdf_selecting = True
                self.pdf_select_origin = (event.x, event.y)
                self.pdf_select_current = (event.x, event.y)
                self.pdf_selection = None
                self.pdf_selection_text = ""
                widget.queue_draw()
            else:
                self.drag_origin = (event.x, event.y)
            return True
        return False

    def on_canvas_button_release(self, widget, event):
        if self.event_button_number(event) == 1:
            if self.pdf_selecting:
                self.pdf_selecting = False
                self.finish_pdf_selection(widget, event)
            else:
                self.drag_origin = None
            if self.continuous:
                self.schedule_continuous_page()
            return True
        return False

    def on_canvas_motion(self, widget, event):
        if self.pdf_selecting and event.state & Gdk.ModifierType.BUTTON1_MASK:
            self.pdf_select_current = (event.x, event.y)
            origin = self.pdf_select_origin
            if origin is not None:
                self.pdf_selection = self.pdf_selection_from_canvas(
                    widget, origin[0], origin[1], event.x, event.y
                )
                widget.queue_draw()
            return True
        if self.drag_origin is None or not event.state & Gdk.ModifierType.BUTTON1_MASK:
            return False
        x, y = event.x, event.y
        dx = x - self.drag_origin[0]
        dy = y - self.drag_origin[1]
        self.drag_origin = (x, y)
        if self.continuous:
            self.scroll_continuous(-dx, -dy, save=False)
        else:
            self.image_pan_x += dx
            self.image_pan_y += dy
            self.clamp_image_pan(widget)
            widget.queue_draw()
        return True

    def draw_image(self, widget, cairo_context):
        if self.sheet is not None:
            return self.draw_sheet(widget, cairo_context)
        if self.continuous:
            return self.draw_continuous(widget, cairo_context)
        if self.image_pixbuf is None:
            return False
        allocation = widget.get_allocation()
        width = self.image_pixbuf.get_width()
        height = self.image_pixbuf.get_height()
        scale = min(allocation.width / width, allocation.height / height) * self.zoom
        if scale <= 0:
            return False
        self.clamp_image_pan(widget)
        cairo_context.translate(
            (allocation.width - width * scale) / 2 + self.image_pan_x,
            (allocation.height - height * scale) / 2 + self.image_pan_y,
        )
        cairo_context.scale(scale, scale)
        Gdk.cairo_set_source_pixbuf(cairo_context, self.image_pixbuf, 0, 0)
        cairo_context.paint()
        if self.pdf_path is not None and self.pdf_selection:
            rect = self.pdf_selection.get(self.pdf_page_index)
            if rect is not None:
                self.draw_selection_rects(
                    cairo_context, self.pdf_page_index, rect, self.image_pixbuf,
                )
        return False

    def display_image(self, pixbuf):
        image = self.create_image_canvas()
        self.replace_content(image)
        self.image_pixbuf = pixbuf
        self.image_drawing_area = image

        screen_width, screen_height = self.monitor_size()
        scale = min(
            int(screen_width * 0.8) / pixbuf.get_width(),
            int(screen_height * 0.8) / pixbuf.get_height(),
            1.0,
        )
        self.present_preview(
            max(240, int(pixbuf.get_width() * scale)),
            max(160, int(pixbuf.get_height() * scale)),
        )

    def apply_font_zoom(self):
        for target, description, base_size in self.font_targets:
            scaled = description.copy()
            scaled.set_size(max(1, round(base_size * self.zoom * Pango.SCALE)))
            if isinstance(target, Gtk.CellRendererText):
                target.set_property("font", scaled.to_string())
            else:
                target.override_font(scaled)

    def apply_zoom(self):
        if self.image_drawing_area is not None:
            self.image_drawing_area.queue_draw()
        self.apply_font_zoom()

    def change_zoom(self, direction):
        if self.image_drawing_area is None and not self.font_targets:
            return False
        zoom = max(0.25, min(8.0, self.zoom * (1.25 if direction > 0 else 0.8)))
        if zoom == self.zoom:
            return True
        if self.sheet is not None:
            return self.change_sheet_zoom(zoom)
        source_path = (
            Gio.File.new_for_uri(self.current_uri).get_path()
            if self.current_uri is not None
            else None
        )
        if (
            self.pdf_path is not None
            and source_path is not None
            and format_kind(source_path, "") == "markdown"
        ):
            return self.change_markdown_zoom(zoom)
        if self.pdf_path is not None and self.pdf_reflowable:
            return self.change_ebook_zoom(zoom)
        self.zoom = zoom
        self.image_pan_x = 0.0
        self.image_pan_y = 0.0
        if self.continuous:
            self.continuous_layout_width = 0
            self.continuous_offset_x = 0.0
        self.zoom_user_interacted = True
        self.apply_zoom()
        try:
            self.save_zoom()
        except OSError as error:
            self.show_status(f"Nemo Preview — ошибка сохранения масштаба: {error}")
        else:
            self.show_status(f"Nemo Preview — масштаб: {round(self.zoom * 100)}%")
        return True

    def load_pdf_page_worker(self, page_index, generation):
        try:
            output = self.cache_pdf_page(
                generation, self.pdf_path, Path(self.pdf_temp_dir.name), page_index
            )
        except Exception as error:
            GLib.idle_add(self.finish_pdf_page_load, generation, page_index, str(error), None)
        else:
            GLib.idle_add(self.finish_pdf_page_load, generation, page_index, None, output)

    def finish_pdf_page_load(self, generation, page_index, error_message, output):
        self.pdf_page_in_flight = False
        if self.preview_is_stale(generation) or self.pdf_path is None:
            return False
        if error_message is not None:
            self.show_status(f"Nemo Preview — ошибка открытия страницы: {error_message}")
            return False
        self.pdf_page_index = page_index
        self.image_pan_x = 0.0
        self.image_pan_y = 0.0
        self.update_title()
        try:
            self.save_pdf_position()
        except OSError as error:
            self.show_status(f"Nemo Preview — ошибка сохранения страницы: {error}")
        try:
            self.image_pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(output))
        except Exception as error:
            self.show_status(f"Nemo Preview — ошибка открытия страницы: {error}")
            return False
        self.pdf_drawing_area.queue_draw()
        return False

    def image_box(self):
        # Four screen sizes cover the zoom range for ordinary photos, while a full decode of a
        # gigapixel image would need gigabytes or fail outright.
        width, height = self.monitor_size()
        return width * 4, height * 4

    def show_image(self, file, uri):
        stream = file.read(None)
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_stream_at_scale(
                stream, *self.image_box(), True, None
            )
        except TypeError:
            # GdkPixbuf gives up on images of hundreds of megapixels.
            self.show_rendered_image(
                file, partial(render_huge_image_preview, box=self.image_box()),
                "Загрузка изображения…",
            )
            return
        finally:
            stream.close(None)
        self.display_image(pixbuf)

    def show_rendered_image(self, file, renderer, loading_message):
        path = self.local_path(file)
        temp_dir = tempfile.TemporaryDirectory(prefix="nemo-quick-preview-image-")
        generation = self.preview_generation
        self.show_message(loading_message)
        try:
            threading.Thread(
                target=self.render_image_worker,
                args=(path, temp_dir, generation, renderer),
                daemon=True,
            ).start()
        except Exception:
            temp_dir.cleanup()
            raise

    def render_image_worker(self, path, temp_dir, generation, renderer):
        try:
            image_path = renderer(path, temp_dir.name)
        except Exception as error:
            GLib.idle_add(self.finish_rendered_image, temp_dir, generation, None, str(error))
        else:
            GLib.idle_add(self.finish_rendered_image, temp_dir, generation, image_path, None)

    def finish_rendered_image(self, temp_dir, generation, image_path, error_message):
        try:
            if self.preview_is_stale(generation):
                return False
            if error_message is not None:
                self.show_message(f"Не удалось открыть изображение:\n{error_message}")
                return False
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file(image_path)
            except Exception as error:
                self.show_message(f"Не удалось открыть изображение:\n{error}")
            else:
                self.display_image(pixbuf)
        finally:
            temp_dir.cleanup()
        return False

    def show_raw(self, file):
        self.show_rendered_image(file, render_raw_preview, "Загрузка RAW…")

    def show_rendered_file(self, file):
        self.show_rendered_image(file, render_image_preview, "Загрузка изображения…")

    def show_model(self, file):
        self.show_rendered_image(file, render_model_preview, "Загрузка 3D-модели…")

    def show_dwg(self, file):
        self.show_rendered_image(file, render_dwg_preview, "Загрузка DWG…")

    def show_font(self, file):
        path = self.local_path(file)
        self.show_message("Загрузка шрифта…")
        temp_dir = tempfile.TemporaryDirectory(prefix="nemo-quick-preview-font-")
        try:
            font = prepare_font(path, temp_dir.name)
            register_font(font.path)
        except Exception as error:
            temp_dir.cleanup()
            self.show_message(f"Не удалось открыть шрифт:\n{error}")
            return

        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=24, spacing=18)
        title = Gtk.Label(label=f"{font.full_name}\n{font.family} — {font.style}", xalign=0)
        title.set_selectable(True)
        container.pack_start(title, False, False, 0)
        font_targets = [(title, Pango.FontDescription("Sans"), 12)]
        samples = (
            (
                "Съешь ещё этих мягких французских булок, да выпей чаю.\n"
                "The quick brown fox jumps over the lazy dog.",
                26,
            ),
            (
                "Аа Бб Вв Гг Дд Ее Ёё Жж Зз Ии Йй Кк Лл Мм\n"
                "Aa Bb Cc Dd Ee Ff Gg Hh Ii Jj Kk Ll Mm\n"
                "0123456789 !?.,:;()[]{} +-–—=*/\\@#$%&",
                18,
            ),
        )
        for text, size in samples:
            label = Gtk.Label(label=text, wrap=True, xalign=0)
            label.set_selectable(True)
            description = Pango.FontDescription.from_string(f"{font.family} {font.style}")
            font_targets.append((label, description, size))
            container.pack_start(label, False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.add(container)
        self.replace_content(scrolled)
        self.font_targets = font_targets
        self.apply_font_zoom()
        self.font_temp_dir = temp_dir
        self.present_preview(800, 600)

    def show_text(self, file, mime_type):
        path = self.local_path(file)
        data = read_text(path)
        buffer = GtkSource.Buffer()
        buffer.set_text(data.text)
        language = GtkSource.LanguageManager.get_default().guess_language(
            file.get_basename(), mime_type
        )
        if language is not None and data.highlight:
            buffer.set_language(language)
            buffer.set_highlight_syntax(True)
        scheme = GtkSource.StyleSchemeManager.get_default().get_scheme("oblivion")
        if scheme is not None:
            buffer.set_style_scheme(scheme)

        view = GtkSource.View.new_with_buffer(buffer)
        view.set_editable(False)
        view.set_monospace(True)
        view.set_can_focus(False)
        view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.add(view)

        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        container.pack_start(scrolled, True, True, 0)
        notes = []
        if data.truncated:
            notes.append(
                f"Показан только первый 1 МиБ ({MAX_TEXT_BYTES} байт); остаток файла не загружен"
            )
        if data.lines_cut:
            notes.append(f"Строки длиннее {MAX_TEXT_LINE_CHARS} символов обрезаны")
        if notes:
            status = Gtk.Label(label="\n".join(notes), xalign=0)
            status.get_style_context().add_class("preview-status")
            container.pack_start(status, False, False, 0)
        self.replace_content(container)
        self.font_targets = [(view, Pango.FontDescription("Monospace"), 12)]
        self.apply_font_zoom()
        self.update_title()
        self.present_preview(900, 700)

    @staticmethod
    def format_size(size):
        if size is None:
            return ""
        value = float(size)
        for unit in ("Б", "КиБ", "МиБ", "ГиБ", "ТиБ"):
            if value < 1024 or unit == "ТиБ":
                return f"{int(value)} {unit}" if unit == "Б" else f"{value:.1f} {unit}"
            value /= 1024
        return ""

    def show_archive(self, file):
        path = self.local_path(file)
        generation = self.preview_generation
        self.show_message("Чтение архива…")
        threading.Thread(
            target=self.load_archive_worker, args=(path, generation), daemon=True
        ).start()

    def load_archive_worker(self, path, generation):
        try:
            entries = list_archive(path)
        except Exception as error:
            GLib.idle_add(self.finish_archive_error, generation, str(error))
        else:
            GLib.idle_add(self.display_archive, generation, entries)

    def finish_archive_error(self, generation, message):
        if not self.preview_is_stale(generation):
            self.show_message(f"Не удалось открыть предпросмотр:\n{message}")
        return False

    def display_archive(self, generation, entries):
        if self.preview_is_stale(generation):
            return False
        self.fill_in_slices(
            generation, Gtk.ListStore(str, str, str), entries,
            partial(self.archive_row, entries), self.show_archive_tree,
        )
        return False

    def archive_row(self, entries, index):
        entry = entries[index]
        size = "Папка" if entry.is_directory else self.format_size(entry.size)
        return (entry.name, size, entry.modified)

    def show_archive_tree(self, model):
        tree = Gtk.TreeView(model=model)
        tree.set_can_focus(False)
        font_targets = []
        for title, column, expand in (("Имя", 0, True), ("Размер", 1, False), ("Изменён", 2, False)):
            renderer = Gtk.CellRendererText()
            font_targets.append((renderer, Pango.FontDescription("Sans"), 12))
            column_widget = Gtk.TreeViewColumn(title, renderer, text=column)
            column_widget.set_resizable(True)
            column_widget.set_expand(expand)
            if column == 1:
                renderer.set_property("xalign", 1.0)
            tree.append_column(column_widget)
        self.show_tree(
            tree, font_targets, f"Элементов: {len(model)}. Архив не распаковывается.", (850, 600)
        )

    def show_table(self, file):
        data = read_table(self.local_path(file))
        width = max((len(row) for row in data.rows), default=0)
        # A row number, then the text and the alignment of every cell.
        model = Gtk.ListStore(*([str] + [str, float] * width))
        longest = self.longest_cells(data.rows, width)
        self.fill_in_slices(
            self.preview_generation, model, data.rows,
            partial(self.table_row, data.rows, width),
            partial(self.show_table_tree, width=width, longest=longest, truncated=data.truncated, rows=data.rows),
        )

    def table_row(self, rows, width, index):
        row = rows[index] + [""] * (width - len(rows[index]))
        values = [str(index + 1)]
        for cell in row:
            values += [cell, 1.0 if is_number(cell) else 0.0]
        return values

    @staticmethod
    def column_letter(index):
        """Spreadsheet column name: 0 → A, 25 → Z, 26 → AA."""
        letter = ""
        index += 1
        while index:
            index, digit = divmod(index - 1, 26)
            letter = chr(65 + digit) + letter
        return letter

    @staticmethod
    def longest_cells(rows, width):
        """The longest cell of every column: a column is sized to fit it."""
        return [
            max((row[column] for row in rows if len(row) > column), key=len, default="")
            for column in range(width)
        ]

    def show_table_tree(self, model, width, longest, truncated, rows):
        tree = Gtk.TreeView(model=model)
        tree.set_can_focus(False)
        tree.set_rules_hint(True)
        tree.set_grid_lines(Gtk.TreeViewGridLines.VERTICAL)
        # Rows are picked with the mouse only: Ctrl+click, Shift+click or a rubber band.
        tree.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        tree.set_rubber_banding(True)
        tree.connect("button-press-event", self.on_table_button_press)
        numbers = Gtk.CellRendererText(xalign=1.0)
        tree.append_column(Gtk.TreeViewColumn("#", numbers, text=0))
        font_targets = [(numbers, Pango.FontDescription("Sans"), 12)]
        for column in range(width):
            renderer = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END)
            font_targets.append((renderer, Pango.FontDescription("Sans"), 12))
            widget = Gtk.TreeViewColumn(
                self.column_letter(column), renderer, text=1 + 2 * column, xalign=2 + 2 * column
            )
            widget.set_resizable(True)
            tree.append_column(widget)
        self.fit_table_columns(tree, longest)
        shown = len(model)
        note = f"Строк: {shown}"
        if truncated:
            note = f"Показаны строки 1–{shown} (первый 1 МиБ); остаток файла не загружен"
        self.show_tree(tree, font_targets, note, (900, 700))
        self.table_tree, self.table_rows = tree, rows

    def on_table_button_press(self, tree, event):
        """Ctrl+click toggles a row, Shift+click takes the range from the row clicked last.

        GTK does this itself only for a tree view that has the keyboard focus, and this one
        never takes it: the keys belong to the preview window.
        """
        if event.button != 1:
            return False
        hit = tree.get_path_at_pos(int(event.x), int(event.y))
        if hit is None:
            return False
        path = hit[0]
        selection = tree.get_selection()
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            if selection.path_is_selected(path):
                selection.unselect_path(path)
            else:
                selection.select_path(path)
        elif event.state & Gdk.ModifierType.SHIFT_MASK and self.table_anchor is not None:
            selection.unselect_all()
            for row in range(min(self.table_anchor, path[0]), max(self.table_anchor, path[0]) + 1):
                selection.select_path(row)
        else:
            self.table_anchor = path[0]
            return False
        return True

    def fit_table_columns(self, tree, longest):
        """Size columns to their widest cell: GTK alone keeps them as narrow as their titles."""
        layout = tree.create_pango_layout("")
        font = Pango.FontDescription("Sans")
        font.set_size(round(12 * self.zoom * Pango.SCALE))
        layout.set_font_description(font)
        number_column, *cell_columns = tree.get_columns()
        layout.set_text(str(len(tree.get_model())))
        number_column.set_min_width(layout.get_pixel_size()[0] + 26)
        for widget, text in zip(cell_columns, longest):
            layout.set_text(text)
            widget.set_min_width(min(420, layout.get_pixel_size()[0] + 26))

    def fill_in_slices(self, generation, model, items, row_of, done, start=0):
        """Append rows in slices so the window keeps reacting; shows the tree once complete."""
        # The rows go into the model before the tree view exists: a view that is already
        # listening redoes its layout for every portion, which made filling slow.
        if self.preview_is_stale(generation):
            return
        end = min(len(items), start + ROWS_PER_SLICE)
        for index in range(start, end):
            model.append(row_of(index))
        if end < len(items):
            GLib.idle_add(self.finish_fill, generation, model, items, row_of, done, end)
        else:
            done(model)

    def finish_fill(self, generation, model, items, row_of, done, start):
        self.fill_in_slices(generation, model, items, row_of, done, start)
        return False

    def show_tree(self, tree, font_targets, status_text, size):
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.add(tree)

        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        container.pack_start(scrolled, True, True, 0)
        status = Gtk.Label(label=status_text, xalign=0)
        status.get_style_context().add_class("preview-status")
        font_targets.append((status, Pango.FontDescription("Sans"), 10))
        container.pack_start(status, False, False, 0)
        self.replace_content(container)
        self.font_targets = font_targets
        self.apply_font_zoom()
        self.update_title()
        self.present_preview(*size)

    def pdf_page_renderer(self, path, font_scale):
        """Document shared by page renders and text selection; call under the render lock."""
        document = self.pdf_text_document
        key = self.pdf_text_document_key
        if (
            document is not None
            and key[0] == path
            and (font_scale == key[1] or not document.is_reflowable)
        ):
            return document
        self.close_pdf_document()
        self.pdf_text_document = open_document_renderer(path, font_scale)
        self.pdf_text_document_key = (path, font_scale)
        return self.pdf_text_document

    def prune_pdf_page_cache(self, cache_dir, page_index):
        # Rendered pages sit in /tmp, which is often RAM-backed: keep only the pages around the
        # current one, the rest are rendered again on demand.
        for cached in cache_dir.glob("page-*"):
            number = cached.name[5:].split("-")[0].split(".")[0]
            if number.isdigit() and abs(int(number) - 1 - page_index) > PAGE_CACHE_MARGIN:
                cached.unlink(missing_ok=True)

    def render_pdf_page_file(self, path, temp_dir, page_index, renderer=None, font_scale=1.0):
        output = temp_dir / f"page-{page_index + 1}-font-{font_scale:.3f}.png"
        with self.pdf_render_lock:
            if output.exists():
                return output
            self.prune_pdf_page_cache(temp_dir, page_index)
            if renderer is None:
                renderer = self.pdf_page_renderer(path, font_scale)
            renderer.render_page(page_index, output, 2000)
        return output

    def cache_pdf_page(self, generation, path, temp_dir, page_index):
        """Worker side: render a page into the cache unless a newer preview replaced this one."""
        with self.pdf_render_lock:
            if self.preview_is_stale(generation):
                return None
            return self.render_pdf_page_file(path, temp_dir, page_index, font_scale=self.zoom)

    def render_pdf_page(self, path, temp_dir, page_index):
        output = self.render_pdf_page_file(path, temp_dir, page_index, font_scale=self.zoom)
        return GdkPixbuf.Pixbuf.new_from_file(str(output))

    def load_sidecar(self, source_path):
        digest = hashlib.sha256()
        with open(source_path, "rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        content_hash = digest.hexdigest()
        sidecar_path = Path(source_path).with_name(f"sha256-{content_hash}.spt")
        try:
            data = json.loads(sidecar_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("version") != 1:
                raise ValueError("Неподдерживаемый формат sidecar-файла")
            if data.get("hash") != f"sha256:{content_hash}":
                raise ValueError("Хэш исходного файла не совпадает")
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            print(f"Не удалось загрузить sidecar: {error}", file=sys.stderr)
            data = {}
        return sidecar_path, content_hash, data

    def save_sidecar(self, sidecar_path, content_hash, values):
        temporary = sidecar_path.with_name(sidecar_path.name + ".tmp")
        data = {"version": 1, "hash": f"sha256:{content_hash}"}
        data.update(values)
        temporary.write_text(json.dumps(data), encoding="utf-8")
        temporary.replace(sidecar_path)

    @staticmethod
    def sidecar_zoom(data):
        zoom = data.get("zoom", 1.0)
        if (
            type(zoom) not in (int, float)
            or not math.isfinite(zoom)
            or not 0.25 <= zoom <= 8.0
        ):
            print("Не удалось загрузить масштаб: некорректное значение", file=sys.stderr)
            return 1.0
        return float(zoom)

    def load_zoom(self, source_path):
        sidecar_path, content_hash, data = self.load_sidecar(source_path)
        return sidecar_path, content_hash, self.sidecar_zoom(data)

    def start_zoom_load(self, source_path):
        generation = self.preview_generation
        try:
            threading.Thread(
                target=self.load_zoom_worker,
                args=(source_path, generation),
                daemon=True,
            ).start()
        except Exception as error:
            print(f"Не удалось запустить загрузку масштаба: {error}", file=sys.stderr)

    def load_zoom_worker(self, source_path, generation):
        try:
            result = self.load_zoom(source_path)
            error_message = None
        except Exception as error:
            result = (None, None, 1.0)
            error_message = str(error)
        GLib.idle_add(self.finish_zoom_load, generation, *result, error_message)

    def finish_zoom_load(
        self, generation, sidecar_path, content_hash, zoom, error_message
    ):
        if self.preview_is_stale(generation):
            return False
        if error_message is not None:
            print(f"Не удалось загрузить масштаб: {error_message}", file=sys.stderr)
            return False
        self.zoom_sidecar_path = sidecar_path
        self.zoom_content_hash = content_hash
        if self.zoom_user_interacted:
            try:
                self.save_zoom()
            except OSError as error:
                self.show_status(f"Nemo Preview — ошибка сохранения масштаба: {error}")
        else:
            self.zoom = zoom
            self.apply_zoom()
        return False

    def save_zoom(self):
        values = {"zoom": round(self.zoom, 3)}
        if self.pdf_sidecar_path is not None:
            values["page"] = self.pdf_page_index + 1
            self.save_sidecar(self.pdf_sidecar_path, self.pdf_content_hash, values)
        elif self.zoom_sidecar_path is not None:
            self.save_sidecar(self.zoom_sidecar_path, self.zoom_content_hash, values)

    def load_pdf_position(self, source_path):
        sidecar_path, content_hash, data = self.load_sidecar(source_path)
        zoom = self.sidecar_zoom(data)
        page = data.get("page", 1)
        if type(page) is not int or page < 1:
            print("Не удалось загрузить позицию чтения: некорректный номер страницы", file=sys.stderr)
            return sidecar_path, content_hash, 0, zoom
        return sidecar_path, content_hash, page - 1, zoom

    def save_pdf_position(self):
        values = {"page": self.pdf_page_index + 1, "zoom": round(self.zoom, 3)}
        if self.workbook is not None:
            values["sheet"] = self.workbook.active
        if self.sheet is not None:
            values["offset"] = [round(value, 2) for value in self.sheet.offset]  # sheet points
        self.save_sidecar(self.pdf_sidecar_path, self.pdf_content_hash, values)

    def load_media_position(self, source_path):
        sidecar_path, content_hash, data = self.load_sidecar(source_path)
        position = data.get("position", 0.0)
        if (
            type(position) not in (int, float)
            or not math.isfinite(position)
            or position < 0
        ):
            print("Не удалось загрузить позицию медиа: некорректное время", file=sys.stderr)
            position = 0.0
        return sidecar_path, content_hash, float(position)

    def continuous_page_size(self, page_index):
        if self.continuous_page_sizes is not None:
            return self.continuous_page_sizes[page_index]
        return self.image_pixbuf.get_width(), self.image_pixbuf.get_height()

    def clamp_continuous(self, widget):
        allocation = widget.get_allocation()
        max_y = max(0.0, self.continuous_total_height - allocation.height)
        self.continuous_offset_y = max(0.0, min(max_y, self.continuous_offset_y))
        max_width = max((width for _, width, _ in self.continuous_layout), default=0.0)
        max_x = max(0.0, (max_width - allocation.width) / 2)
        self.continuous_offset_x = max(-max_x, min(max_x, self.continuous_offset_x))

    def build_continuous_layout(self, widget):
        allocation = widget.get_allocation()
        if allocation.width <= 1 or allocation.width == self.continuous_layout_width:
            return
        zoom = 1.0 if self.pdf_reflowable else self.zoom
        page_width = max(1, allocation.width - 24) * zoom
        y = 12.0
        self.continuous_layout = []
        for page_index in range(self.pdf_page_count):
            width, height = self.continuous_page_size(page_index)
            display_height = page_width * height / width
            self.continuous_layout.append((y, page_width, display_height))
            y += display_height + 12
        self.continuous_total_height = y
        self.continuous_layout_width = allocation.width
        if self.continuous_layout:
            self.continuous_offset_y = self.continuous_layout[self.pdf_page_index][0] - 12
        self.continuous_offset_x = 0.0
        self.clamp_continuous(widget)

    def continuous_page_pixbuf(self, page_index):
        if page_index not in self.continuous_pixbufs:
            try:
                self.continuous_pixbufs[page_index] = self.render_pdf_page(
                    self.pdf_path, Path(self.pdf_temp_dir.name), page_index
                )
            except Exception as error:
                print(f"Не удалось открыть страницу {page_index + 1}: {error}", file=sys.stderr)
                self.continuous_pixbufs[page_index] = None
        return self.continuous_pixbufs[page_index]

    def draw_continuous(self, widget, cairo_context):
        self.build_continuous_layout(widget)
        allocation = widget.get_allocation()
        visible = {
            page_index
            for page_index, (y, _, height) in enumerate(self.continuous_layout)
            if y + height > self.continuous_offset_y
            and y < self.continuous_offset_y + allocation.height
        }
        if not visible:
            return False
        # The viewport plus a few pages on each side stays in memory; anything further away is
        # dropped here and rendered again when it comes into view.
        self.continuous_keep = range(
            max(0, min(visible) - CONTINUOUS_MARGIN),
            min(self.pdf_page_count, max(visible) + 1 + CONTINUOUS_MARGIN),
        )
        self.continuous_pixbufs = {
            page_index: pixbuf
            for page_index, pixbuf in self.continuous_pixbufs.items()
            if page_index in self.continuous_keep
        }
        for page_index in visible:
            pixbuf = self.continuous_page_pixbuf(page_index)
            if pixbuf is None:
                continue
            y, width, height = self.continuous_layout[page_index]
            cairo_context.save()
            cairo_context.translate(
                (allocation.width - width) / 2 + self.continuous_offset_x,
                y - self.continuous_offset_y,
            )
            cairo_context.scale(width / pixbuf.get_width(), height / pixbuf.get_height())
            Gdk.cairo_set_source_pixbuf(cairo_context, pixbuf, 0, 0)
            cairo_context.paint()
            if self.pdf_selection:
                rect = self.pdf_selection.get(page_index)
                if rect is not None:
                    self.draw_selection_rects(
                        cairo_context, page_index, rect, pixbuf,
                    )
            cairo_context.restore()
        self.prefetch_continuous_pages()
        return False

    def prefetch_continuous_pages(self):
        missing = [
            page_index for page_index in self.continuous_keep
            if page_index not in self.continuous_pixbufs
            and page_index not in self.continuous_prefetching
        ]
        if not missing:
            return
        self.continuous_prefetching.update(missing)
        generation = self.preview_generation
        path, temp_dir = self.pdf_path, Path(self.pdf_temp_dir.name)

        def work():
            outputs = {}
            for page_index in missing:
                if page_index not in self.continuous_keep:
                    continue
                try:
                    output = self.cache_pdf_page(generation, path, temp_dir, page_index)
                except Exception as error:
                    print(f"Не удалось открыть страницу {page_index + 1}: {error}", file=sys.stderr)
                    continue
                if output is None:
                    break
                outputs[page_index] = output
            GLib.idle_add(self.finish_continuous_prefetch, generation, missing, outputs)

        threading.Thread(target=work, daemon=True).start()

    def finish_continuous_prefetch(self, generation, page_indexes, outputs):
        if self.preview_is_stale(generation):
            return False
        self.continuous_prefetching.difference_update(page_indexes)
        for page_index, output in outputs.items():
            if page_index in self.continuous_keep and page_index not in self.continuous_pixbufs:
                try:
                    self.continuous_pixbufs[page_index] = GdkPixbuf.Pixbuf.new_from_file(str(output))
                except Exception as error:
                    print(f"Не удалось открыть страницу {page_index + 1}: {error}", file=sys.stderr)
        self.pdf_drawing_area.queue_draw()
        return False

    def clear_pdf_selection(self):
        self.pdf_selection = None
        self.pdf_selection_text = ""
        self.pdf_selecting = False
        self.pdf_select_origin = None
        self.pdf_select_current = None
        if self.image_drawing_area is not None:
            self.image_drawing_area.queue_draw()

    def copy_selection_to_clipboard(self):
        if not self.pdf_selection_text:
            return
        self.copy_to_clipboard(self.pdf_selection_text)

    def copy_table_rows(self):
        """Put the rows selected in the table on the clipboard; how many rows that were."""
        _, paths = self.table_tree.get_selection().get_selected_rows()
        rows = [self.table_rows[path.get_indices()[0]] for path in paths]
        if rows:
            self.copy_to_clipboard(table_clipboard_text(rows))
        return len(rows)

    def copy_to_clipboard(self, text):
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(text, -1)
        clipboard.store()
        self.spawn_x11_clipboard_owner(text)

    def spawn_x11_clipboard_owner(self, text):
        """Запустить X11-владелец буфера (XWayland) под Wayland-сессией.

        Выделение GTK3 под Wayland ненадёжно: вставка скопированного
        текста в другие приложения часто не срабатывает. X11-приложения
        получают текст через X11-выделение CLIPBOARD.
        """
        display = Gdk.Display.get_default()
        if display is None or not display.get_name().startswith("wayland"):
            return
        if not os.environ.get("DISPLAY"):
            return
        helper = Path(__file__).resolve().with_name("nemo_quick_preview_clip.py")
        if not helper.exists():
            return
        if self.x11_clip_owner is not None:
            self.x11_clip_owner.terminate()
            self.x11_clip_owner = None
        try:
            # The text goes through stdin: the rows of a large table do not fit in an argument.
            self.x11_clip_owner = subprocess.Popen(
                [sys.executable, "-X", "utf8", str(helper)],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError:
            self.x11_clip_owner = None
            return
        threading.Thread(
            target=self.feed_clipboard_owner, args=(self.x11_clip_owner, text), daemon=True
        ).start()

    @staticmethod
    def feed_clipboard_owner(owner, text):
        try:
            with owner.stdin:
                owner.stdin.write(text.encode("utf-8"))
        except OSError:
            pass  # the owner is gone already

    def finish_pdf_selection(self, widget, event):
        if self.sheet is not None:
            return self.finish_sheet_selection(widget, event)
        origin = self.pdf_select_origin or (event.x, event.y)
        current = self.pdf_select_current or (event.x, event.y)
        if abs(current[0] - origin[0]) < 2 and abs(current[1] - origin[1]) < 2:
            self.clear_pdf_selection()
            return
        selection = self.pdf_selection_from_canvas(
            widget, origin[0], origin[1], current[0], current[1]
        )
        if not selection:
            self.clear_pdf_selection()
            return
        text = self.pdf_selection_text_for(selection)
        if text:
            self.pdf_selection = selection
            self.pdf_selection_text = text
            self.copy_selection_to_clipboard()
            self.show_status(f"Nemo Preview — скопировано {len(text)} символов")
        else:
            self.clear_pdf_selection()
            if not any(self.load_pdf_page_words(page) for page in selection):
                self.show_status("Nemo Preview — текстовый слой не найден")

    def pdf_page_size_pt(self, page_index):
        renderer = self.pdf_text_document
        if renderer is None:
            return 0.0, 0.0
        sizes = getattr(renderer, "page_sizes", None)
        if sizes and page_index < len(sizes):
            return sizes[page_index]
        page_rect = getattr(renderer, "page_rect", None)
        if page_rect is not None and self.pdf_temp_dir is not None:
            try:
                size = page_rect(page_index, Path(self.pdf_temp_dir.name))
            except Exception:
                size = None
            if size is not None:
                return size
        return 0.0, 0.0

    def load_pdf_page_words(self, page_index):
        cached = self.pdf_page_words.get(page_index)
        if cached is not None:
            return cached
        renderer = self.pdf_text_document
        words = []
        if renderer is not None and self.pdf_temp_dir is not None:
            try:
                words = renderer.page_words(page_index, Path(self.pdf_temp_dir.name))
            except Exception as error:
                print(f"Не удалось получить текст страницы {page_index + 1}: {error}", file=sys.stderr)
        self.pdf_page_words[page_index] = list(words)
        return self.pdf_page_words[page_index]

    def load_pdf_page_lines(self, page_index):
        lines = self.pdf_page_lines.get(page_index)
        if lines is not None:
            return lines
        grouped = {}
        for x0, y0, x1, y1, word, block_no, line_no, _ in self.load_pdf_page_words(page_index):
            grouped.setdefault((block_no, line_no), []).append((x0, y0, x1, y1, word))
        lines = []
        for words in grouped.values():
            lines.append((
                (
                    min(word[0] for word in words),
                    min(word[1] for word in words),
                    max(word[2] for word in words),
                    max(word[3] for word in words),
                ),
                words,
            ))
        self.pdf_page_lines[page_index] = lines
        return lines

    def pdf_selection_from_canvas(self, widget, x0, y0, x1, y1):
        if self.sheet is not None:
            return self.sheet_words(widget, x0, y0, x1, y1)
        left = min(x0, x1)
        top = min(y0, y1)
        right = max(x0, x1)
        bottom = max(y0, y1)
        allocation = widget.get_allocation()
        pages = []
        if self.continuous:
            for page_index, (y, width, height) in enumerate(self.continuous_layout):
                if width <= 0 or height <= 0:
                    continue
                tx = (allocation.width - width) / 2 + self.continuous_offset_x
                ty = y - self.continuous_offset_y
                if min(right, tx + width) <= max(left, tx):
                    continue
                if min(bottom, ty + height) <= max(top, ty):
                    continue
                page_w, page_h = self.pdf_page_size_pt(page_index)
                if page_w > 0 and page_h > 0:
                    pages.append((page_index, tx, ty, width, height, page_w, page_h))
        elif self.pdf_drawing_area is not None and self.image_pixbuf is not None:
            pixbuf_w = self.image_pixbuf.get_width()
            pixbuf_h = self.image_pixbuf.get_height()
            scale = min(allocation.width / pixbuf_w, allocation.height / pixbuf_h) * self.zoom
            if pixbuf_w > 0 and pixbuf_h > 0 and scale > 0:
                width = pixbuf_w * scale
                height = pixbuf_h * scale
                tx = (allocation.width - width) / 2 + self.image_pan_x
                ty = (allocation.height - height) / 2 + self.image_pan_y
                if min(right, tx + width) > max(left, tx) and min(bottom, ty + height) > max(top, ty):
                    page_w, page_h = self.pdf_page_size_pt(self.pdf_page_index)
                    if page_w > 0 and page_h > 0:
                        pages.append((
                            self.pdf_page_index, tx, ty, width, height, page_w, page_h,
                        ))
        if not pages:
            return {}

        forward = y1 > y0 or (y1 == y0 and x1 >= x0)
        start = (x0, y0) if forward else (x1, y1)
        end = (x1, y1) if forward else (x0, y0)
        selection = {}
        for position, (page_index, tx, ty, width, height, page_w, page_h) in enumerate(pages):
            def pdf_point(point):
                return (
                    min(page_w, max(0.0, (point[0] - tx) / width * page_w)),
                    min(page_h, max(0.0, (point[1] - ty) / height * page_h)),
                )

            page_start = pdf_point(start)
            page_end = pdf_point(end)
            if len(pages) > 1:
                if position == 0:
                    page_end = (page_w, page_h)
                elif position == len(pages) - 1:
                    page_start = (0.0, 0.0)
                else:
                    page_start = (0.0, 0.0)
                    page_end = (page_w, page_h)
            selection[page_index] = (page_start, page_end)
        return selection

    def pdf_selected_lines(self, page_index, points):
        (start_x, start_y), (end_x, end_y) = points
        lines = self.load_pdf_page_lines(page_index)
        if not lines:
            return []

        def nearest_line(point):
            x, y = point
            def distance(item):
                bbox, _ = item[1]
                dx = max(bbox[0] - x, 0, x - bbox[2])
                dy = max(bbox[1] - y, 0, y - bbox[3])
                return dx * dx + dy * dy
            return min(enumerate(lines), key=distance)[0]

        start_index = nearest_line((start_x, start_y))
        end_index = nearest_line((end_x, end_y))
        if start_index > end_index or (start_index == end_index and start_x > end_x):
            start_index, end_index = end_index, start_index
            start_x, end_x = end_x, start_x

        selected_lines = []
        for line_index in range(start_index, end_index + 1):
            words = lines[line_index][1]
            if start_index == end_index:
                left, right = sorted((start_x, end_x))
                selected = [
                    word for word in words
                    if not (word[2] < left or word[0] > right)
                ]
            elif line_index == start_index:
                selected = [word for word in words if word[2] >= start_x]
            elif line_index == end_index:
                selected = [word for word in words if word[0] <= end_x]
            else:
                selected = list(words)
            if selected:
                selected_lines.append(selected)
        return selected_lines

    def pdf_selection_text_for(self, selection):
        parts = []
        for page_index in sorted(selection):
            selected_lines = self.pdf_selected_lines(page_index, selection[page_index])
            if selected_lines:
                parts.append("\n".join(
                    " ".join(word for _, _, _, _, word in words)
                    for words in selected_lines
                ))
        return "\n".join(parts)

    def draw_selection_rects(self, cairo_context, page_index, points, pixbuf):
        page_w, page_h = self.pdf_page_size_pt(page_index)
        if page_w <= 0 or page_h <= 0:
            return
        to_x = pixbuf.get_width() / page_w
        to_y = pixbuf.get_height() / page_h
        cairo_context.save()
        cairo_context.set_source_rgba(0.2, 0.4, 0.95, 0.35)
        for words in self.pdf_selected_lines(page_index, points):
            for x0, y0, x1, y1, _ in words:
                cairo_context.rectangle(
                    x0 * to_x,
                    y0 * to_y,
                    (x1 - x0) * to_x,
                    (y1 - y0) * to_y,
                )
        cairo_context.fill()
        cairo_context.restore()

    def scroll_continuous(self, dx, dy, save=True):
        widget = self.pdf_drawing_area
        if widget is None:
            return
        self.build_continuous_layout(widget)
        self.continuous_offset_x -= dx
        self.continuous_offset_y += dy
        self.clamp_continuous(widget)
        widget.queue_draw()
        if save:
            self.schedule_continuous_page()

    def current_continuous_page(self):
        for page_index, (y, _, height) in enumerate(self.continuous_layout):
            if y + height > self.continuous_offset_y:
                return page_index
        return max(0, self.pdf_page_count - 1)

    def finish_continuous_page(self):
        self.continuous_page_timeout_id = 0
        if not self.continuous:
            return False
        self.pdf_page_index = self.current_continuous_page()
        pixbuf = self.continuous_pixbufs.get(self.pdf_page_index)
        if pixbuf is not None:
            self.image_pixbuf = pixbuf
        self.update_title()
        try:
            self.save_pdf_position()
        except OSError as error:
            self.show_status(f"Nemo Preview — ошибка сохранения страницы: {error}")
        return False

    def schedule_continuous_page(self):
        if self.continuous_page_timeout_id:
            GLib.Source.remove(self.continuous_page_timeout_id)
        self.continuous_page_timeout_id = GLib.timeout_add(250, self.finish_continuous_page)

    def scroll_continuous_to_page(self, page_index):
        widget = self.pdf_drawing_area
        if widget is None:
            return False
        self.build_continuous_layout(widget)
        if not self.continuous_layout:
            return False
        self.pdf_page_index = max(0, min(self.pdf_page_count - 1, page_index))
        self.continuous_offset_y = self.continuous_layout[self.pdf_page_index][0] - 12
        self.continuous_offset_x = 0.0
        self.clamp_continuous(widget)
        widget.queue_draw()
        self.schedule_continuous_page()
        return False

    def initialize_continuous(self):
        self.scroll_continuous_to_page(self.pdf_page_index)
        return False

    def show_paginated(self):
        if self.continuous_page_timeout_id:
            GLib.Source.remove(self.continuous_page_timeout_id)
            self.continuous_page_timeout_id = 0
        self.continuous = False
        self.continuous_pixbufs = {}
        self.continuous_keep = ()
        self.continuous_layout = []
        self.continuous_layout_width = 0
        self.clear_pdf_selection()
        try:
            self.image_pixbuf = self.render_pdf_page(
                self.pdf_path, Path(self.pdf_temp_dir.name), self.pdf_page_index
            )
        except Exception as error:
            self.show_status(f"Nemo Preview — ошибка открытия страницы: {error}")
            return
        image = self.create_image_canvas()
        self.swap_content(image)
        self.pdf_drawing_area = image
        self.image_drawing_area = image
        self.image_pan_x = 0.0
        self.image_pan_y = 0.0
        self.content.show_all()
        self.update_title()
        self.show_status("Nemo Preview — постраничный режим")

    def show_continuous(self):
        try:
            with self.pdf_render_lock:
                renderer = self.pdf_page_renderer(self.pdf_path, self.zoom)
                self.continuous_page_sizes = renderer.page_sizes
        except Exception as error:
            self.show_status(f"Nemo Preview — ошибка непрерывного режима: {error}")
            return
        self.continuous = True
        self.continuous_pixbufs = {}
        self.continuous_layout = []
        self.continuous_layout_width = 0
        self.continuous_offset_x = 0.0
        self.continuous_offset_y = 0.0
        self.clear_pdf_selection()
        image = self.create_image_canvas()
        self.swap_content(image)
        self.pdf_drawing_area = image
        self.image_drawing_area = image
        self.content.show_all()
        GLib.idle_add(self.initialize_continuous)
        self.show_status("Nemo Preview — непрерывная прокрутка")

    def toggle_continuous(self):
        if self.pdf_path is None:
            return False
        if self.continuous:
            self.show_paginated()
        else:
            self.show_continuous()
        return True

    def change_markdown_zoom(self, zoom):
        self.zoom = zoom
        self.zoom_user_interacted = True
        try:
            self.save_pdf_position()
        except OSError as error:
            self.show_status(f"Nemo Preview — ошибка сохранения масштаба: {error}")
        self.show_markdown(Gio.File.new_for_uri(self.current_uri))
        return True

    def change_ebook_zoom(self, zoom):
        try:
            with self.pdf_render_lock:
                renderer = self.pdf_page_renderer(self.pdf_path, zoom)
                page_count = renderer.page_count
                page_sizes = renderer.page_sizes
                page_index = min(self.pdf_page_index, page_count - 1)
                image_path = self.render_pdf_page_file(
                    self.pdf_path,
                    Path(self.pdf_temp_dir.name),
                    page_index,
                    renderer=renderer,
                    font_scale=zoom,
                )
            pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(image_path))
        except Exception as error:
            self.show_status(f"Nemo Preview — ошибка изменения шрифта: {error}")
            return True

        self.zoom = zoom
        self.zoom_user_interacted = True
        self.pdf_page_count = page_count
        self.pdf_page_index = page_index
        self.image_pixbuf = pixbuf
        if self.pdf_reflowable:
            self.pdf_page_words = {}
            self.pdf_page_lines = {}
            self.clear_pdf_selection()
        if self.continuous:
            self.continuous_page_sizes = page_sizes
            self.continuous_pixbufs = {}
            self.continuous_layout_width = 0
            self.scroll_continuous_to_page(page_index)
        self.update_title()
        self.pdf_drawing_area.queue_draw()
        try:
            self.save_pdf_position()
        except OSError as error:
            self.show_status(f"Nemo Preview — ошибка сохранения масштаба: {error}")
        else:
            self.show_status(f"Nemo Preview — шрифт: {round(self.zoom * 100)}%")
        return True

    def change_pdf_page(self, direction):
        if self.sheet is not None:
            return self.scroll_sheet_page(direction)
        if self.pdf_path is None:
            return
        page_index = max(0, min(self.pdf_page_count - 1, self.pdf_page_index + direction))
        if page_index == self.pdf_page_index:
            return
        if self.continuous:
            self.scroll_continuous_to_page(page_index)
            return
        self.clear_pdf_selection()
        if self.pdf_page_in_flight:
            return
        self.pdf_page_in_flight = True
        generation = self.preview_generation
        try:
            threading.Thread(
                target=self.load_pdf_page_worker,
                args=(page_index, generation),
                daemon=True,
            ).start()
        except Exception:
            self.pdf_page_in_flight = False

    def show_pdf_path(self, path, temp_dir, source_path, page=None, message="Загрузка PDF…"):
        generation = self.preview_generation
        if message:
            self.show_message(message)
        try:
            threading.Thread(
                target=self.load_pdf_worker,
                args=(path, temp_dir, source_path, generation, page),
                daemon=True,
            ).start()
        except Exception:
            temp_dir.cleanup()
            raise

    def load_pdf_worker(self, path, temp_dir, source_path, generation, page=None):
        text_document = None
        try:
            sidecar_path, content_hash, page_index, zoom = self.load_pdf_position(source_path)
            if page is not None:
                page_index = page
            text_document = open_document_renderer(path, zoom)
            page_count = text_document.page_count
            reflowable = text_document.is_reflowable
            page_index = min(page_index, page_count - 1)
            image_path = self.render_pdf_page_file(
                path, Path(temp_dir.name), page_index, renderer=text_document, font_scale=zoom
            )
        except Exception as error:
            if text_document is not None:
                text_document.close()
            GLib.idle_add(self.finish_pdf_error, temp_dir, generation, str(error))
        else:
            GLib.idle_add(
                self.finish_pdf_load,
                path,
                temp_dir,
                generation,
                source_path,
                page_count,
                page_index,
                zoom,
                reflowable,
                image_path,
                sidecar_path,
                content_hash,
                text_document,
            )

    def finish_pdf_load(
        self, path, temp_dir, generation, source_path, page_count, page_index, zoom,
        reflowable, image_path, sidecar_path, content_hash, text_document,
    ):
        if self.preview_is_stale(generation):
            if text_document is not None:
                text_document.close()
            temp_dir.cleanup()
            return False
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(image_path))
            self.display_pdf(
                path, temp_dir, page_count, page_index, zoom, reflowable, pixbuf,
                sidecar_path, content_hash, text_document
            )
        except Exception as error:
            temp_dir.cleanup()
            self.show_message(f"Не удалось открыть PDF:\n{error}")
        else:
            tabs = self.workbook is not None and self.workbook.has_tabs
            if tabs:
                self.show_sheet_tabs()
            if format_kind(source_path, "") == "markdown":
                self.pdf_reflowable = True
                self.show_continuous()
            elif self.pdf_page_count == (spreadsheet_page_limit(source_path) or 0):
                part = "листа" if tabs else "таблицы"
                self.show_status(
                    f"Nemo Preview — показаны первые {self.pdf_page_count} страниц {part}"
                )
            if tabs and self.workbook.switched:
                try:
                    self.save_pdf_position()
                except OSError as error:
                    self.show_status(f"Nemo Preview — ошибка сохранения листа: {error}")
        return False

    def finish_pdf_error(self, temp_dir, generation, message):
        temp_dir.cleanup()
        if not self.preview_is_stale(generation):
            self.show_message(f"Не удалось открыть PDF:\n{message}")
        return False

    def display_pdf(
        self, path, temp_dir, page_count, page_index, zoom, reflowable, pixbuf,
        sidecar_path, content_hash, text_document
    ):
        image = self.create_image_canvas()
        self.replace_content(image)
        self.zoom = zoom
        self.pdf_reflowable = reflowable
        self.pdf_path = path
        self.pdf_page_count = page_count
        self.pdf_page_index = page_index
        self.pdf_sidecar_path = sidecar_path
        self.pdf_content_hash = content_hash
        self.pdf_temp_dir = temp_dir
        self.pdf_drawing_area = image
        self.image_pixbuf = pixbuf
        self.image_drawing_area = image
        self.pdf_text_document = text_document
        self.pdf_text_document_key = (path, zoom)
        self.pdf_page_words = {}
        self.pdf_page_lines = {}
        self.pdf_selection = None
        self.pdf_selection_text = ""
        self.pdf_selecting = False
        self.pdf_select_origin = None
        self.pdf_select_current = None
        self.update_title()
        screen_width, screen_height = self.monitor_size()
        scale = min(
            int(screen_width * 0.8) / pixbuf.get_width(),
            int(screen_height * 0.8) / pixbuf.get_height(),
            1.0,
        )
        self.present_preview(
            max(240, int(pixbuf.get_width() * scale)),
            max(160, int(pixbuf.get_height() * scale)),
        )

    def show_pdf(self, file):
        path = self.local_path(file)
        self.show_pdf_path(path, tempfile.TemporaryDirectory(prefix="nemo-quick-preview-"), path)

    def show_converted_pdf(
        self, file, converter=convert_to_pdf, loading_message="Преобразование документа в PDF…"
    ):
        path = self.local_path(file)
        temp_dir = tempfile.TemporaryDirectory(prefix="nemo-quick-preview-")
        generation = self.preview_generation
        self.show_message(loading_message)
        try:
            threading.Thread(
                target=self.convert_document_worker,
                args=(path, temp_dir, generation, converter),
                daemon=True,
            ).start()
        except Exception:
            temp_dir.cleanup()
            raise

    def convert_document_worker(self, path, temp_dir, generation, converter):
        try:
            pdf_path = converter(path, temp_dir.name)
        except Exception as error:
            GLib.idle_add(self.finish_conversion_error, temp_dir, generation, str(error))
        else:
            GLib.idle_add(self.finish_converted_pdf, path, pdf_path, temp_dir, generation)

    def preview_is_stale(self, generation):
        return generation != self.preview_generation

    def finish_converted_pdf(self, source_path, pdf_path, temp_dir, generation):
        if self.preview_is_stale(generation):
            temp_dir.cleanup()
            return False
        try:
            self.show_pdf_path(pdf_path, temp_dir, source_path)
        except Exception as error:
            self.show_message(f"Не удалось открыть преобразованный PDF:\n{error}")
        return False

    def finish_conversion_error(self, temp_dir, generation, message):
        temp_dir.cleanup()
        if not self.preview_is_stale(generation):
            self.show_message(f"Не удалось преобразовать документ:\n{message}")
        return False

    def show_workbook(self, file):
        path = self.local_path(file)
        directory = tempfile.TemporaryDirectory(prefix="nemo-quick-preview-sheets-")
        generation = self.preview_generation
        self.show_message("Преобразование документа в PDF…")
        try:
            threading.Thread(
                target=self.load_workbook_worker, args=(path, directory, generation), daemon=True
            ).start()
        except Exception:
            directory.cleanup()
            raise

    def load_workbook_worker(self, path, directory, generation):
        try:
            source, names = open_workbook(path, directory.name)
            workbook = Workbook(path, source, names, directory)
            workbook.sidecar_path, workbook.content_hash, workbook.data = self.load_sidecar(path)
            workbook.active = self.sidecar_sheet(workbook.data, len(names))
            # The panes are read from the user's file; the XLSX copy of it is what LibreOffice measures.
            workbook.measure(path, source, directory.name)
            workbook.pdfs[workbook.active] = self.sheet_document(source, workbook.active, directory.name)
            if workbook.pdfs[workbook.active].info is not None:
                workbook.pages[workbook.active] = self.sidecar_offset(workbook.data)
        except Exception as error:
            GLib.idle_add(self.finish_conversion_error, directory, generation, str(error))
        else:
            GLib.idle_add(self.finish_workbook, workbook, generation)

    @staticmethod
    def sheet_document(source, index, directory):
        """The PDF of a sheet and what it holds: one page when the sheet is small enough,
        print pages otherwise."""
        info = sheet_info(source, index)
        if info is None or not info.fits:
            return SheetDocument(convert_sheet_pages(source, index, directory))
        return SheetDocument(convert_sheet(source, index, directory), info)

    @staticmethod
    def sidecar_sheet(data, sheet_count):
        sheet = data.get("sheet", 0)
        return sheet if type(sheet) is int and 0 <= sheet < sheet_count else 0

    @staticmethod
    def sidecar_offset(data):
        """Where the sheet was scrolled to, in points; None when that was not saved or is unusable."""
        offset = data.get("offset")
        if (
            isinstance(offset, list) and len(offset) == 2
            and all(type(value) in (int, float) and math.isfinite(value) and value >= 0 for value in offset)
        ):
            return float(offset[0]), float(offset[1])
        if "offset" in data:
            print("Не удалось загрузить позицию листа: некорректное значение", file=sys.stderr)
        return None

    def finish_workbook(self, workbook, generation):
        if self.preview_is_stale(generation):
            workbook.directory.cleanup()
            return False
        self.workbook = workbook
        self.display_sheet(workbook.active)
        return False

    def display_sheet(self, index):
        """Show a converted sheet of the workbook, where the viewer left it."""
        workbook = self.workbook
        if self.pdf_path is not None or self.sheet is not None:
            shown = list(self.sheet.offset) if self.sheet is not None else self.pdf_page_index
            workbook.pages[workbook.active] = shown
            workbook.switched = True
        workbook.active = index
        workbook.pending = None
        # The load of the sheet shown before may still be running: it belongs to the old sheet now.
        self.preview_generation += 1
        document = workbook.pdfs[index]
        if document.info is not None:
            try:
                threading.Thread(
                    target=self.load_sheet_table_worker,
                    args=(workbook, index, workbook.pages.get(index), self.preview_generation),
                    daemon=True,
                ).start()
            except Exception as error:
                self.show_status(f"Nemo Preview — ошибка: {error}")
            return
        pages = tempfile.TemporaryDirectory(prefix="pages-", dir=workbook.directory.name)
        self.show_pdf_path(document.pdf, pages, workbook.path, page=workbook.pages.get(index), message=None)

    def load_sheet_table_worker(self, workbook, index, offset, generation):
        """Open the single page of a sheet, and wait for its frozen rows and columns to be measured."""
        loaded, error = None, None
        try:
            renderer = SheetRenderer(workbook.pdfs[index].pdf)
            if renderer.page_count != 1:
                renderer.close()
                loaded = False  # LibreOffice older than 7.4 makes no single page: print pages then
            else:
                loaded = (renderer, workbook.frozen_size(workbook.names[index]))
        except Exception as exc:
            error = str(exc)
        GLib.idle_add(self.finish_sheet_table, workbook, index, offset, generation, loaded, error)

    def finish_sheet_table(self, workbook, index, offset, generation, loaded, error):
        if self.workbook is not workbook or self.preview_is_stale(generation):
            if loaded not in (None, False):
                loaded[0].close()
            return False
        if loaded is False:
            pages = tempfile.TemporaryDirectory(prefix="pages-", dir=workbook.directory.name)
            self.show_pdf_path(workbook.pdfs[index].pdf, pages, workbook.path, message=None)
        elif loaded is None:
            print(f"Не удалось открыть лист «{workbook.names[index]}»: {error}", file=sys.stderr)
            self.show_status(f"Nemo Preview — не удалось открыть лист «{workbook.names[index]}»")
        else:
            self.show_sheet_table(workbook, index, *loaded, offset)
        return False

    def show_sheet_table(self, workbook, index, renderer, frozen, offset):
        """Show a sheet as one continuous table: the zoom scales the sheet, and its frozen rows
        and columns stay in view."""
        info = workbook.pdfs[index].info
        if workbook.switched:
            zoom = self.zoom  # the zoom the viewer is at stays while the sheets are changed
        else:
            zoom = self.sidecar_zoom(workbook.data) if "zoom" in workbook.data else info.zoom
        image = self.create_image_canvas()
        self.replace_content(image)
        self.sheet = SheetView(renderer, *frozen)
        self.sheet.zoom = self.zoom = zoom
        if offset is not None:
            self.sheet.offset = list(offset)
        self.image_drawing_area = image
        self.pdf_sidecar_path, self.pdf_content_hash = workbook.sidecar_path, workbook.content_hash
        self.pdf_page_index = 0
        self.update_title()
        width, height = self.sheet.natural_size()
        screen_width, screen_height = self.monitor_size()
        tabs = 48 if workbook.has_tabs else 0
        self.present_preview(
            max(480, min(width + 12, int(screen_width * 0.8))),
            max(320, min(height + 12 + tabs, int(screen_height * 0.8))),
        )
        if workbook.has_tabs:
            self.show_sheet_tabs()
        if workbook.switched:
            try:
                self.save_pdf_position()
            except OSError as error:
                self.show_status(f"Nemo Preview — ошибка сохранения листа: {error}")

    def close_sheet(self):
        if self.sheet is not None:
            self.sheet.renderer.close()
            self.sheet = None

    def sheet_viewport(self):
        """The sheet canvas as (width, height, scale factor), the size in device pixels."""
        allocation = self.image_drawing_area.get_allocation()
        factor = self.image_drawing_area.get_scale_factor()
        return allocation.width * factor, allocation.height * factor, factor

    def draw_sheet(self, widget, cairo_context):
        allocation = widget.get_allocation()
        factor = widget.get_scale_factor()
        self.sheet.draw(
            cairo_context, allocation.width * factor, allocation.height * factor, factor,
            self.pdf_selection or (),
        )
        return False

    def scroll_sheet(self, widget, dx, dy):
        """Scroll the sheet by dx, dy device pixels."""
        if self.sheet.scroll(dx, dy, *self.sheet_viewport()):
            widget.queue_draw()
            self.schedule_sheet_position()

    def schedule_sheet_position(self):
        if self.sheet_position_timeout_id:
            GLib.Source.remove(self.sheet_position_timeout_id)
        self.sheet_position_timeout_id = GLib.timeout_add(400, self.finish_sheet_position)

    def finish_sheet_position(self):
        self.sheet_position_timeout_id = 0
        if self.sheet is not None and self.workbook is not None:
            try:
                self.save_pdf_position()
            except OSError as error:
                self.show_status(f"Nemo Preview — ошибка сохранения позиции листа: {error}")
        return False

    def save_sheet_position(self):
        """Save the scrolled position now, while one is still waiting to be saved."""
        if self.sheet_position_timeout_id:
            self.finish_sheet_position()

    def scroll_sheet_page(self, direction):
        """Scroll the sheet by a viewport; the frozen rows stay where they are."""
        _, height, factor = self.sheet_viewport()
        self.scroll_sheet(self.image_drawing_area, 0, direction * (height - self.sheet.frozen_px[1] - 40 * factor))

    def change_sheet_zoom(self, zoom):
        """Scale the sheet, keeping the point under the centre of the view where it is."""
        self.sheet.zoom_to(zoom, *self.sheet_viewport())
        self.zoom = zoom
        self.zoom_user_interacted = True
        self.apply_zoom()
        try:
            self.save_pdf_position()
        except OSError as error:
            self.show_status(f"Nemo Preview — ошибка сохранения масштаба: {error}")
        else:
            self.show_status(f"Nemo Preview — масштаб: {round(self.zoom * 100)}%")
        return True

    def sheet_words(self, widget, x0, y0, x1, y1):
        """The words of the sheet inside the rectangle drawn on the canvas."""
        width, height, factor = self.sheet_viewport()
        self.sheet.configure(width, height, factor)
        rects = self.sheet.sheet_rects(
            min(x0, x1) * factor, min(y0, y1) * factor, max(x0, x1) * factor, max(y0, y1) * factor
        )
        return self.sheet.words_inside(rects)

    def finish_sheet_selection(self, widget, event):
        origin = self.pdf_select_origin or (event.x, event.y)
        current = self.pdf_select_current or (event.x, event.y)
        words = self.sheet_words(widget, *origin, *current)
        text = SheetView.text_of(words)
        if not text:
            self.clear_pdf_selection()
            return
        self.pdf_selection = words
        self.pdf_selection_text = text
        self.copy_selection_to_clipboard()
        self.show_status(f"Nemo Preview — скопировано {len(text)} символов")
        widget.queue_draw()

    def select_sheet(self, index):
        """Show another sheet of the workbook, converting it first when it was not viewed yet."""
        workbook = self.workbook
        if (workbook is None or not 0 <= index < len(workbook.names)
                or index in (workbook.active, workbook.pending)):
            return
        cancel_conversions()
        workbook.pending = index
        workbook.request += 1
        self.mark_sheet_tab(index)
        if index in workbook.pdfs:
            self.display_sheet(index)
            return
        self.show_status(f"Nemo Preview — лист «{workbook.names[index]}»: преобразование…")
        try:
            threading.Thread(
                target=self.convert_sheet_worker,
                args=(workbook, index, workbook.request),
                daemon=True,
            ).start()
        except Exception as error:
            self.mark_sheet_tab(workbook.active)
            workbook.pending = None
            self.show_status(f"Nemo Preview — ошибка: {error}")

    def convert_sheet_worker(self, workbook, index, request):
        try:
            document, error = self.sheet_document(workbook.source, index, workbook.directory.name), None
        except Exception as exc:
            document, error = None, str(exc)
        GLib.idle_add(self.finish_sheet, workbook, index, request, document, error)

    def finish_sheet(self, workbook, index, request, document, error):
        if self.workbook is not workbook or workbook.request != request:
            return False
        if error is not None:
            print(f"Не удалось открыть лист «{workbook.names[index]}»: {error}", file=sys.stderr)
            self.mark_sheet_tab(workbook.active)
            workbook.pending = None
            self.show_status(f"Nemo Preview — не удалось открыть лист «{workbook.names[index]}»")
        else:
            workbook.pdfs[index] = document
            self.display_sheet(index)
        return False

    def show_sheet_tabs(self):
        """A tab per sheet of the workbook, created once; the current sheet is marked."""
        workbook = self.workbook
        if not self.sheet_tabs:
            group = None
            for index, name in enumerate(workbook.names):
                tab = Gtk.RadioButton.new_from_widget(group)
                tab.set_label(name)
                tab.set_property("draw-indicator", False)
                tab.connect("clicked", self.on_sheet_tab_clicked, index)
                self.sheet_bar.pack_start(tab, False, False, 0)
                self.sheet_tabs.append(tab)
                group = tab
        self.mark_sheet_tab(workbook.active)
        self.font_targets = [(tab, Pango.FontDescription("Sans"), 10) for tab in self.sheet_tabs]
        self.apply_font_zoom()
        self.sheet_bar.show_all()
        self.sheet_scroller.show()

    def mark_sheet_tab(self, index):
        """Mark the tab of a sheet; being radio buttons, the other tabs unmark themselves."""
        if 0 <= index < len(self.sheet_tabs):
            self.sheet_tabs[index].set_active(True)

    def on_sheet_tab_clicked(self, tab, index):
        # Changing the mark of the radio buttons makes them emit "clicked" as well, so only a
        # marked tab is listened to: the sheet shown and the one being converted are ignored.
        if tab.get_active():
            self.select_sheet(index)

    def close_workbook(self):
        if self.workbook is None:
            return
        self.workbook.directory.cleanup()
        self.workbook = None
        for tab in self.sheet_tabs:
            self.sheet_bar.remove(tab)
        self.sheet_tabs = []
        self.sheet_scroller.hide()

    def show_markdown(self, file):
        path = self.local_path(file)
        _, _, zoom = self.load_zoom(path)
        renderer = partial(render_markdown_to_pdf, font_scale=zoom)
        self.show_html(file, "text/markdown", renderer, "Markdown")

    def show_html(self, file, mime_type, renderer=render_html_to_pdf, format_name="HTML"):
        path = self.local_path(file)
        temp_dir = tempfile.TemporaryDirectory(prefix="nemo-quick-preview-html-")
        generation = self.preview_generation
        self.show_message(f"Загрузка {format_name}…")
        try:
            threading.Thread(
                target=self.convert_html_worker,
                args=(path, temp_dir, generation, file, mime_type, renderer, format_name),
                daemon=True,
            ).start()
        except Exception:
            temp_dir.cleanup()
            raise

    def convert_html_worker(
        self, path, temp_dir, generation, file, mime_type, renderer, format_name
    ):
        try:
            pdf_path = renderer(path, temp_dir.name)
        except Exception as error:
            GLib.idle_add(
                self.finish_html_error,
                temp_dir, generation, file, mime_type, format_name, str(error),
            )
        else:
            GLib.idle_add(self.finish_converted_pdf, path, pdf_path, temp_dir, generation)

    def finish_html_error(self, temp_dir, generation, file, mime_type, format_name, message):
        temp_dir.cleanup()
        if not self.preview_is_stale(generation):
            print(f"Не удалось отрендерить {format_name}: {message}", file=sys.stderr)
            if file.get_path() is not None:
                self.start_zoom_load(file.get_path())
            self.show_text(file, mime_type)
            self.show_status(f"Nemo Preview — {format_name} показан как текст")
        return False

    def setup_media(self, uri):
        path = Gio.File.new_for_uri(uri).get_path()
        if path is not None:
            try:
                threading.Thread(
                    target=self.load_media_position_worker,
                    args=(path, self.preview_generation),
                    daemon=True,
                ).start()
            except Exception as error:
                print(f"Не удалось запустить загрузку позиции медиа: {error}", file=sys.stderr)
        self.audio_position_timeout_id = GLib.timeout_add(250, self.update_audio_position)

    def load_media_position_worker(self, path, generation):
        try:
            result = self.load_media_position(path)
            error_message = None
        except Exception as error:
            result = (None, None, 0.0)
            error_message = str(error)
        GLib.idle_add(self.finish_media_position, generation, *result, error_message)

    def finish_media_position(
        self, generation, sidecar_path, content_hash, position, error_message
    ):
        if self.preview_is_stale(generation):
            return False
        if error_message is not None:
            print(f"Не удалось загрузить позицию медиа: {error_message}", file=sys.stderr)
            return False
        self.media_sidecar_path = sidecar_path
        self.media_content_hash = content_hash
        self.media_last_save_time = time.monotonic()
        if not self.media_user_interacted and position > 0:
            self.media_restore_attempts = 0
            GLib.timeout_add(250, self.restore_media_position, generation, position)
        return False

    def restore_media_position(self, generation, position):
        if (
            self.preview_is_stale(generation)
            or self.media_user_interacted
            or self.playbin is None
        ):
            return False
        if self.seek_media(position, user=False):
            return False
        self.media_restore_attempts += 1
        return self.media_restore_attempts < 20

    def save_media_position(self, position=None):
        if self.media_sidecar_path is None or self.media_metadata_reset:
            return
        if self.audio_ended:
            position = 0.0
        elif position is None:
            position = self.media_position
            if self.playbin is not None:
                success, value = self.playbin.query_position(Gst.Format.TIME)
                if success:
                    position = value / Gst.SECOND
        self.media_position = max(0.0, position or 0.0)
        self.save_sidecar(
            self.media_sidecar_path,
            self.media_content_hash,
            {"position": round(self.media_position, 3)},
        )
        self.media_last_save_time = time.monotonic()

    def seek_media(self, seconds, user=True):
        if self.playbin is None:
            return False
        success, duration = self.playbin.query_duration(Gst.Format.TIME)
        if success and duration > 0:
            seconds = min(seconds, duration / Gst.SECOND)
        seconds = max(0.0, seconds)
        if user:
            self.media_user_interacted = True
            self.media_metadata_reset = False
        if not self.playbin.seek_simple(
            Gst.Format.TIME,
            Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
            int(seconds * Gst.SECOND),
        ):
            return False
        self.media_position = seconds
        self.audio_ended = False
        if self.audio_scale is not None:
            self.audio_scale.set_value(seconds)
        self.update_audio_time(seconds)
        if self.audio_play_button is not None:
            state = self.playbin.get_state(0)[1]
            self.audio_play_button.set_label(
                "Пауза" if state == Gst.State.PLAYING else "Продолжить"
            )
        return True

    def seek_media_by(self, offset):
        position = self.media_position
        if self.playbin is not None:
            success, value = self.playbin.query_position(Gst.Format.TIME)
            if success:
                position = value / Gst.SECOND
        return self.seek_media(position + offset)

    def start_media_seek(self, direction):
        if self.media_seek_stop_timeout_id:
            GLib.Source.remove(self.media_seek_stop_timeout_id)
            self.media_seek_stop_timeout_id = 0
        if self.playbin is None or self.media_seek_timeout_id:
            return
        self.media_user_interacted = True
        self.media_seek_direction = direction
        self.media_seek_step = 1.0
        self.seek_media_by(direction * self.media_seek_step)
        self.media_seek_timeout_id = GLib.timeout_add(250, self.continue_media_seek)

    def continue_media_seek(self):
        if self.playbin is None or not self.media_seek_direction:
            self.media_seek_timeout_id = 0
            return False
        self.media_seek_step = min(30.0, self.media_seek_step * 1.2)
        self.seek_media_by(self.media_seek_direction * self.media_seek_step)
        return True

    def finish_media_seek_stop(self):
        self.media_seek_stop_timeout_id = 0
        self.stop_media_seek()
        return False

    def stop_media_seek(self):
        if self.media_seek_stop_timeout_id:
            GLib.Source.remove(self.media_seek_stop_timeout_id)
            self.media_seek_stop_timeout_id = 0
        was_seeking = bool(self.media_seek_timeout_id)
        if self.media_seek_timeout_id:
            GLib.Source.remove(self.media_seek_timeout_id)
            self.media_seek_timeout_id = 0
        self.media_seek_direction = 0
        self.media_seek_step = 1.0
        if was_seeking and self.playbin is not None:
            try:
                self.save_media_position()
            except OSError as error:
                self.show_status(f"Nemo Preview — ошибка сохранения позиции: {error}")

    def toggle_media(self, button=None):
        if self.playbin is not None:
            self.media_metadata_reset = False
        if self.playbin is None:
            return
        self.stop_media_seek()
        self.media_user_interacted = True
        if self.audio_ended:
            self.seek_media(0.0)
            self.playbin.set_state(Gst.State.PLAYING)
        else:
            state = self.playbin.get_state(0)[1]
            if state == Gst.State.PLAYING:
                self.playbin.set_state(Gst.State.PAUSED)
            else:
                self.playbin.set_state(Gst.State.PLAYING)
        if self.audio_play_button is not None:
            state = self.playbin.get_state(0)[1]
            self.audio_play_button.set_label(
                "Пауза" if state == Gst.State.PLAYING else "Продолжить"
            )
        try:
            self.save_media_position()
        except OSError as error:
            self.show_status(f"Nemo Preview — ошибка сохранения позиции: {error}")

    def on_bus_message(self, bus, message):
        if message.type == Gst.MessageType.ERROR:
            error, _ = message.parse_error()
            GLib.idle_add(self.show_message, f"Не удалось воспроизвести медиафайл:\n{error.message}")
            return False
        if message.type == Gst.MessageType.EOS:
            self.audio_ended = True
            if self.audio_play_button is not None:
                self.audio_play_button.set_label("Слушать заново")
            try:
                self.save_media_position()
            except OSError as error:
                print(f"Не удалось сохранить позицию медиа: {error}", file=sys.stderr)
        return True

    @staticmethod
    def format_playback_time(seconds):
        seconds = max(0, int(seconds))
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours:
            return f"{hours}:{minutes:02}:{seconds:02}"
        return f"{minutes}:{seconds:02}"

    def update_audio_time(self, position_seconds=None):
        if self.audio_time_label is None:
            return
        if position_seconds is None:
            if self.audio_scale is None:
                return
            position_seconds = self.audio_scale.get_value()
        duration_seconds = (
            self.audio_duration / Gst.SECOND if self.audio_duration != Gst.CLOCK_TIME_NONE else 0
        )
        self.audio_time_label.set_text(
            f"{self.format_playback_time(position_seconds)} / "
            f"{self.format_playback_time(duration_seconds)}"
        )

    def update_audio_position(self):
        if self.playbin is None:
            self.audio_position_timeout_id = 0
            return False
        if self.audio_duration == Gst.CLOCK_TIME_NONE:
            success, duration = self.playbin.query_duration(Gst.Format.TIME)
            if success and duration > 0:
                self.audio_duration = duration
                if self.audio_scale is not None:
                    self.audio_scale.set_range(0, duration / Gst.SECOND)
                    self.audio_scale.set_sensitive(True)
        success, position = self.playbin.query_position(Gst.Format.TIME)
        if success:
            seconds = position / Gst.SECOND
            if not self.audio_ended:
                self.media_position = seconds
            if self.audio_scale is not None:
                self.audio_scale.set_value(seconds)
            self.update_audio_time(seconds)
        if (
            self.media_sidecar_path is not None
            and time.monotonic() - self.media_last_save_time >= 5
        ):
            try:
                self.save_media_position()
            except OSError as error:
                print(f"Не удалось сохранить позицию медиа: {error}", file=sys.stderr)
        return True

    def seek_audio(self, scale, scroll_type, value):
        if self.seek_media(value):
            try:
                self.save_media_position(value)
            except OSError as error:
                self.show_status(f"Nemo Preview — ошибка сохранения позиции: {error}")
        return False

    @staticmethod
    def discover_audio(uri):
        metadata = {}
        cover = None
        duration = Gst.CLOCK_TIME_NONE
        try:
            discoverer = GstPbutils.Discoverer.new(5 * Gst.SECOND)
            info = discoverer.discover_uri(uri)
        except Exception:
            return metadata, cover, duration
        duration = info.get_duration()
        tags = info.get_tags()
        if tags is None:
            return metadata, cover, duration
        for name, tag in (
            ("Название", Gst.TAG_TITLE),
            ("Исполнитель", Gst.TAG_ARTIST),
            ("Альбом", Gst.TAG_ALBUM),
        ):
            success, value = tags.get_string_index(tag, 0)
            if success and value:
                metadata[name] = value
        for index in range(16):
            success, sample = tags.get_sample_index(Gst.TAG_IMAGE, index)
            if not success:
                break
            try:
                sample_buffer = sample.get_buffer()
                data = sample_buffer.extract_dup(0, sample_buffer.get_size())
                loader = GdkPixbuf.PixbufLoader()
                loader.write(data)
                loader.close()
                cover = loader.get_pixbuf()
                if cover is not None:
                    break
            except Exception:
                continue
        return metadata, cover, duration

    def show_audio(self, uri):
        metadata, cover, duration = self.discover_audio(uri)
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        container.set_border_width(12)
        if cover is not None:
            cover_area = Gtk.DrawingArea()
            cover_area.set_size_request(240, 240)
            cover_area.connect("draw", self.draw_image)
            container.pack_start(cover_area, True, True, 0)
        if metadata:
            details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            for name, value in metadata.items():
                label = Gtk.Label(label=f"{name}: {value}", xalign=0)
                label.get_style_context().add_class("preview-label")
                label.set_line_wrap(True)
                details.pack_start(label, False, False, 0)
            container.pack_start(details, False, False, 0)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        play_button = Gtk.Button(label="Пауза")
        play_button.connect("clicked", self.toggle_media)
        controls.pack_start(play_button, False, False, 0)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 1)
        scale.set_draw_value(False)
        scale.set_hexpand(True)
        scale.connect("change-value", self.seek_audio)
        controls.pack_start(scale, True, True, 0)
        time_label = Gtk.Label(label="0:00 / 0:00")
        time_label.get_style_context().add_class("preview-label")
        controls.pack_start(time_label, False, False, 0)
        container.pack_start(controls, False, False, 0)

        playbin = Gst.ElementFactory.make("playbin", None)
        if playbin is None:
            raise RuntimeError("GStreamer: недоступен playbin")
        playbin.set_property("uri", uri)
        self.replace_content(container)
        self.playbin = playbin
        self.image_pixbuf = cover
        self.audio_scale = scale
        self.audio_play_button = play_button
        self.audio_time_label = time_label
        self.audio_duration = duration
        if duration != Gst.CLOCK_TIME_NONE and duration > 0:
            scale.set_range(0, duration / Gst.SECOND)
            scale.set_sensitive(True)
            self.update_audio_time(0)
        else:
            scale.set_sensitive(False)
        bus = playbin.get_bus()
        self.bus_watch_id = bus.add_watch(GLib.PRIORITY_DEFAULT, self.on_bus_message)
        self.setup_media(uri)
        self.present_preview(700, 560 if cover is not None else 240)
        playbin.set_state(Gst.State.PLAYING)

    def start_video(self, uri):
        playbin = Gst.ElementFactory.make("playbin", None)
        sink = Gst.ElementFactory.make("gtksink", None)
        if playbin is None or sink is None:
            raise RuntimeError("GStreamer: недоступны playbin или gtksink")

        playbin.set_property("uri", uri)
        playbin.set_property("video-sink", sink)
        video = sink.get_property("widget")
        self.replace_content(video)
        self.playbin = playbin
        bus = playbin.get_bus()
        self.bus_watch_id = bus.add_watch(GLib.PRIORITY_DEFAULT, self.on_bus_message)
        self.setup_media(uri)

        screen_width, screen_height = self.monitor_size()
        self.present_preview(
            min(960, int(screen_width * 0.8)),
            min(640, int(screen_height * 0.8)),
        )
        playbin.set_state(Gst.State.PLAYING)

    def show_file(self, uri, close_if_already_shown):
        if close_if_already_shown and self.get_visible() and self.current_uri == uri:
            self.close_preview()
            return

        self.current_uri = uri
        self.preview_generation += 1
        cancel_conversions()
        self.close_workbook()
        self.reset_zoom()
        file = Gio.File.new_for_uri(uri)
        self.file_title = file.get_basename() or "Nemo Preview"
        self.set_title(self.file_title)

        try:
            info = file.query_info("standard::content-type", Gio.FileQueryInfoFlags.NONE, None)
            mime_type = Gio.content_type_get_mime_type(info.get_content_type()) or ""
            kind = format_kind(file.get_basename() or "", mime_type)
            # GIO sniffs the first 4 KiB, too little to reach the signature of an ISO image or of
            # a compressed tarball: what it calls text is checked for one.
            if kind == "text" and file.get_path() is not None and archive_format(file.get_path()):
                kind = "archive"
            if kind in (
                "image", "raw", "font", "rendered_image", "model", "dwg", "text", "table",
                "archive",
            ) and file.get_path() is not None:
                self.start_zoom_load(file.get_path())
            if kind in ("pdf", "ebook", "djvu"):
                self.show_pdf(file)
            elif kind == "html":
                self.show_html(file, mime_type)
            elif kind == "markdown":
                self.show_markdown(file)
            elif kind == "ai":
                self.show_converted_pdf(file, convert_ai_to_pdf, "Преобразование AI…")
            elif kind == "onenote":
                self.show_converted_pdf(file, convert_onenote_to_pdf, "Преобразование OneNote…")
            elif kind == "raw":
                self.show_raw(file)
            elif kind == "font":
                self.show_font(file)
            elif kind == "rendered_image":
                self.show_rendered_file(file)
            elif kind == "model":
                self.show_model(file)
            elif kind == "dwg":
                self.show_dwg(file)
            elif kind == "image":
                self.show_image(file, uri)
            elif kind == "video":
                self.start_video(uri)
            elif kind == "audio":
                self.show_audio(uri)
            elif kind == "table":
                self.show_table(file)
            elif kind == "text":
                self.show_text(file, mime_type)
            elif kind == "office":
                if is_spreadsheet(file.get_basename() or ""):
                    self.show_workbook(file)
                else:
                    self.show_converted_pdf(file)
            elif kind == "archive":
                self.show_archive(file)
            else:
                self.show_message(f"Предпросмотр не поддерживается:\n{self.get_title()}\n{mime_type}")
        except Exception as error:
            self.show_message(f"Не удалось открыть предпросмотр:\n{error}")

    def open_current_file(self):
        if not self.current_uri:
            return
        try:
            launched = Gio.AppInfo.launch_default_for_uri(self.current_uri, None)
            if not launched:
                raise RuntimeError("Приложение по умолчанию не найдено")
        except Exception as error:
            self.show_message(f"Не удалось открыть файл в приложении по умолчанию:\n{error}")
            return
        self.close_preview()

    def reset_saved_settings(self):
        sidecar_path = (
            self.pdf_sidecar_path or self.media_sidecar_path or self.zoom_sidecar_path
        )
        if self.current_uri is None or sidecar_path is None:
            self.show_status("Nemo Preview — сохранённые настройки файла отсутствуют")
            return
        try:
            sidecar_path.unlink(missing_ok=True)
        except OSError as error:
            self.show_status(f"Nemo Preview — ошибка удаления настроек: {error}")
            return
        if self.media_sidecar_path == sidecar_path:
            self.media_metadata_reset = True
            self.seek_media(0.0, user=False)
            self.show_status("Nemo Preview — настройки файла сброшены")
            return
        self.show_file(self.current_uri, False)
        self.show_status("Nemo Preview — настройки файла сброшены")

    def trash_current_file(self):
        if not self.current_uri:
            return
        try:
            Gio.File.new_for_uri(self.current_uri).trash(None)
        except Exception as error:
            self.show_message(f"Не удалось переместить файл в корзину:\n{error}")
            return
        self.close_preview()

    def close_preview(self):
        self.preview_generation += 1
        cancel_conversions()
        self.save_sheet_position()
        if self.focus_source_id:
            GLib.Source.remove(self.focus_source_id)
            self.focus_source_id = 0
        if self.geometry_restore_source_id:
            GLib.Source.remove(self.geometry_restore_source_id)
            self.geometry_restore_source_id = 0
        self.stop_playback()
        self.clear_pdf()
        self.close_sheet()
        self.close_workbook()
        self.clear_font()
        self.image_pixbuf = None
        self.image_drawing_area = None
        self.font_targets = []
        self.table_tree = None
        self.reset_zoom()
        self.current_uri = None
        if self.title_timeout_id:
            GLib.Source.remove(self.title_timeout_id)
            self.title_timeout_id = 0
            self.set_title(self.file_title)
        self.hide()
        for child in self.content.get_children():
            self.content.remove(child)

    def on_key_press(self, widget, event):
        if event.hardware_keycode in (37, 105):
            self.control_key_pressed = True
        control_pressed = self.control_key_pressed or bool(
            event.state & Gdk.ModifierType.CONTROL_MASK
        )
        shift_pressed = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        if control_pressed and shift_pressed and (
            event.hardware_keycode == 39 or event.keyval in (Gdk.KEY_s, Gdk.KEY_S)
        ):
            return self.toggle_continuous()
        if control_pressed and shift_pressed and (
            event.hardware_keycode == 40 or event.keyval in (Gdk.KEY_d, Gdk.KEY_D)
        ):
            self.reset_saved_settings()
            return True
        if (
            control_pressed
            and not shift_pressed
            and event.keyval in (
                Gdk.KEY_c,
                Gdk.KEY_C,
                Gdk.KEY_Cyrillic_ka,
                Gdk.KEY_Cyrillic_KA,
            )
        ):
            if self.pdf_selection is not None and self.pdf_selection_text:
                self.copy_selection_to_clipboard()
                self.show_status(
                    f"Nemo Preview — в буфере {len(self.pdf_selection_text)} символов"
                )
                return True
            if self.table_tree is not None:
                rows = self.copy_table_rows()
                if rows:
                    self.show_status(f"Nemo Preview — скопировано строк: {rows}")
                return True
        if control_pressed and event.keyval in (
            Gdk.KEY_minus,
            Gdk.KEY_KP_Subtract,
            Gdk.KEY_equal,
            Gdk.KEY_plus,
            Gdk.KEY_KP_Add,
        ):
            return self.change_zoom(
                1 if event.keyval in (Gdk.KEY_equal, Gdk.KEY_plus, Gdk.KEY_KP_Add) else -1
            )
        geometry_key = event.hardware_keycode == 46 or event.keyval in (
            Gdk.KEY_l,
            Gdk.KEY_L,
            Gdk.KEY_Cyrillic_el,
            Gdk.KEY_Cyrillic_EL,
        )
        if geometry_key and control_pressed and shift_pressed:
            self.toggle_geometry()
            return True
        if (
            shift_pressed
            and (self.pdf_path is not None or self.sheet is not None)
            and event.keyval in (Gdk.KEY_Up, Gdk.KEY_Down)
        ):
            self.change_pdf_page(-1 if event.keyval == Gdk.KEY_Up else 1)
            return True
        if event.keyval in (
            Gdk.KEY_Page_Up,
            Gdk.KEY_Page_Down,
            Gdk.KEY_KP_Page_Up,
            Gdk.KEY_KP_Page_Down,
        ):
            self.change_pdf_page(-1 if event.keyval in (Gdk.KEY_Page_Up, Gdk.KEY_KP_Page_Up) else 1)
            return True
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.open_current_file()
            return True
        if event.keyval in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
            self.trash_current_file()
            return True
        if event.keyval == Gdk.KEY_space and self.playbin is not None:
            self.toggle_media()
            return True
        if (shift_pressed and event.keyval in (Gdk.KEY_Left, Gdk.KEY_Right)
                and self.workbook is not None and self.workbook.has_tabs):
            self.select_sheet(self.workbook.current + (1 if event.keyval == Gdk.KEY_Right else -1))
            return True
        if (
            shift_pressed
            and self.playbin is not None
            and event.keyval in (Gdk.KEY_Left, Gdk.KEY_Right)
        ):
            self.start_media_seek(-1 if event.keyval == Gdk.KEY_Left else 1)
            return True
        if event.keyval in (Gdk.KEY_Escape, Gdk.KEY_space):
            self.close_preview()
            return True
        if event.keyval in (Gdk.KEY_Up, Gdk.KEY_Down, Gdk.KEY_Left, Gdk.KEY_Right):
            if self.navigate_callback is not None:
                self.navigate_callback(event.keyval)
            return True
        return False

    def on_key_release(self, widget, event):
        if event.hardware_keycode in (37, 105):
            self.control_key_pressed = False
        if event.keyval in (Gdk.KEY_Left, Gdk.KEY_Right) and self.media_seek_timeout_id:
            if self.media_seek_stop_timeout_id:
                GLib.Source.remove(self.media_seek_stop_timeout_id)
            self.media_seek_stop_timeout_id = GLib.timeout_add(
                60, self.finish_media_seek_stop
            )
            return True
        return False

    def on_focus_out(self, widget, event):
        self.control_key_pressed = False
        self.stop_media_seek()
        return False

    def on_delete(self, widget, event):
        self.close_preview()
        return True


class PreviewService:
    def __init__(self):
        self.connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.window = PreviewWindow(self.navigate)
        self.registration_id = None
        self.source_xid = 0

    def on_bus_acquired(self, connection, name):
        node = Gio.DBusNodeInfo.new_for_xml(BUS_XML)
        self.registration_id = connection.register_object(
            BUS_PATH, node.interfaces[0], self.on_method_call, None, None
        )

    def call_navigation(self, method, parameters=None):
        try:
            self.connection.call_sync(
                NAVIGATION_NAME,
                NAVIGATION_PATH,
                NAVIGATION_NAME,
                method,
                parameters,
                None,
                Gio.DBusCallFlags.NO_AUTO_START,
                1000,
                None,
            )
        except Exception as error:
            print(f"Навигация Nemo недоступна: {error}", file=sys.stderr)

    def navigate(self, keyval):
        self.call_navigation(
            "Navigate",
            GLib.Variant(
                "(isi)", (keyval, self.window.current_uri or "", self.source_xid)
            ),
        )

    def on_method_call(self, connection, sender, path, interface, method, parameters, invocation):
        try:
            if method == "ShowFile":
                uri, xid, close_if_already_shown = parameters.unpack()
                if xid:
                    self.source_xid = xid
                self.call_navigation("Activate", GLib.Variant("(i)", (xid,)))
                self.window.show_file(uri, close_if_already_shown)
            elif method == "Close":
                self.window.close_preview()
            invocation.return_value(None)
        except Exception as error:
            invocation.return_error_literal(Gio.dbus_error_quark(), Gio.DBusError.FAILED, str(error))

    def close(self):
        self.window.close_preview()


def main():
    Gst.init(None)
    service = PreviewService()
    loop = GLib.MainLoop()
    owner_id = Gio.bus_own_name(
        Gio.BusType.SESSION,
        BUS_NAME,
        Gio.BusNameOwnerFlags.NONE,
        service.on_bus_acquired,
        None,
        lambda connection, name: GLib.idle_add(loop.quit),
    )

    def stop():
        service.close()
        loop.quit()
        return False

    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, stop)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, stop)
    loop.run()
    Gio.bus_unown_name(owner_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
