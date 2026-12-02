#!/usr/bin/python3
"""Вспомогательный X11-владелец буфера обмена для nemo-quick-preview.

Под Wayland выделение GTK3 ненадёжно: вставка скопированного из превью
текста в другие приложения часто не срабатывает. Превью запускает этот
помощник при каждом копировании; он владеет X11 (XWayland) выделением
CLIPBOARD (через невидимое GDK-окно лидера — без какого-либо видимого
окна), поэтому любой X11-приложение получает скопированный текст.

Живёт ограниченное время (5 минут) и завершается превью при следующем
копировании.
"""

import os
import signal
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

LIFETIME_SECONDS = 300


def main():
    text = ""
    if len(sys.argv) >= 3 and sys.argv[1] == "--text":
        text = sys.argv[2]
    elif not sys.stdin.isatty():
        text = sys.stdin.read()

    os.environ["GDK_BACKEND"] = "x11"
    Gdk.set_allowed_backends("x11")

    def on_signal(_number):
        GLib.idle_add(Gtk.main_quit)

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    clipboard.set_text(text, -1)
    clipboard.store()

    def quit_later():
        Gtk.main_quit()
        return False

    GLib.timeout_add_seconds(LIFETIME_SECONDS, quit_later)
    Gtk.main()


if __name__ == "__main__":
    main()
