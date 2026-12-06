#!/bin/sh
set -eu

PROJECT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DATA_HOME=${XDG_DATA_HOME:-"$HOME/.local/share"}
LIB_DIR="$HOME/.local/lib/nemo-quick-preview"
EXTENSION_DIR="$DATA_HOME/nemo-python/extensions"
DBUS_DIR="$DATA_HOME/dbus-1/services"

install -d "$LIB_DIR" "$EXTENSION_DIR" "$DBUS_DIR"
install -m 755 "$PROJECT_DIR/src/nemo_quick_preview.py" "$LIB_DIR/nemo_quick_preview.py"
install -m 644 "$PROJECT_DIR/src/nemo_quick_preview_formats.py" \
    "$LIB_DIR/nemo_quick_preview_formats.py"
install -m 644 "$PROJECT_DIR/src/nemo_quick_preview_navigation.py" \
    "$EXTENSION_DIR/nemo_quick_preview_navigation.py"
install -m 644 "$PROJECT_DIR/src/nemo_quick_preview_clip.py" \
    "$LIB_DIR/nemo_quick_preview_clip.py"

VENV_DIR="$LIB_DIR/venv"
if ! "$VENV_DIR/bin/python" -c 'import pymupdf, rawpy, fontTools, brotli, weasyprint, markdown, trimesh, matplotlib, ezdxf, aspose.note, reportlab, olefile' >/dev/null 2>&1; then
    if [ ! -x "$VENV_DIR/bin/python" ]; then
        python3 -m venv --system-site-packages "$VENV_DIR"
    fi
    "$VENV_DIR/bin/python" -m pip install --disable-pip-version-check --upgrade \
        'pymupdf==2.2' rawpy fonttools brotli weasyprint markdown trimesh matplotlib \
        ezdxf 'aspose-note-foss[pdf]' olefile
fi

LIBREDWG_DIR="$LIB_DIR/libredwg"
LIBREDWG_VERSION=0.13.4
if ! command -v dwg2dxf >/dev/null 2>&1 && [ ! -x "$LIBREDWG_DIR/bin/dwg2dxf" ]; then
    LIBREDWG_DOWNLOAD=$(mktemp -d)
    (
        cd "$LIBREDWG_DOWNLOAD"
        curl -fsSL --retry 3 --max-time 300 \
            "https://ftp.gnu.org/gnu/libredwg/libredwg-$LIBREDWG_VERSION.tar.xz" \
            -o libredwg.tar.xz
        tar -xJf libredwg.tar.xz
        cd "libredwg-$LIBREDWG_VERSION"
        ./configure --prefix="$LIBREDWG_DIR" \
            --disable-bindings --disable-shared --disable-Werror
        make -j2 WARN_CFLAGS=-Wno-error
        make install
    )
    rm -rf "$LIBREDWG_DOWNLOAD"
fi

DJVU_DIR="$LIB_DIR/djvulibre"
if ! command -v ddjvu >/dev/null 2>&1 && [ ! -x "$DJVU_DIR/usr/bin/ddjvu" ]; then
    DJVU_DOWNLOAD=$(mktemp -d)
    (
        cd "$DJVU_DOWNLOAD"
        apt download djvulibre-bin libdjvulibre21
        for package in "$DJVU_DOWNLOAD"/*.deb; do
            dpkg-deb -x "$package" "$DJVU_DIR"
        done
    )
    rm -rf "$DJVU_DOWNLOAD"
fi

SERVICE_TMP="$DBUS_DIR/org.nemo.Preview.service.tmp"
# An empty element of LD_LIBRARY_PATH makes the loader search the current directory.
SERVICE_LIBRARY_PATH="$DJVU_DIR/usr/lib/x86_64-linux-gnu"
if [ -n "${LD_LIBRARY_PATH:-}" ]; then
    SERVICE_LIBRARY_PATH="$SERVICE_LIBRARY_PATH:$LD_LIBRARY_PATH"
fi
cat > "$SERVICE_TMP" <<EOF
[D-BUS Service]
Name=org.nemo.Preview
Exec=/usr/bin/env PATH=$LIBREDWG_DIR/bin:$DJVU_DIR/usr/bin:/usr/local/bin:/usr/bin:/bin LD_LIBRARY_PATH=$SERVICE_LIBRARY_PATH $VENV_DIR/bin/python $LIB_DIR/nemo_quick_preview.py
EOF
mv "$SERVICE_TMP" "$DBUS_DIR/org.nemo.Preview.service"

if command -v busctl >/dev/null 2>&1; then
    PREVIEW_PID=$(busctl --user status org.nemo.Preview --no-pager 2>/dev/null \
        | awk -F= '/^PID=/{print $2; exit}' || true)
    if [ -n "$PREVIEW_PID" ]; then
        kill -TERM "$PREVIEW_PID" 2>/dev/null || true
        attempts=0
        while kill -0 "$PREVIEW_PID" 2>/dev/null && [ "$attempts" -lt 50 ]; do
            sleep 0.1
            attempts=$((attempts + 1))
        done
    fi
fi

if command -v gdbus >/dev/null 2>&1; then
    gdbus call --session \
        --dest org.freedesktop.DBus \
        --object-path /org/freedesktop/DBus \
        --method org.freedesktop.DBus.ReloadConfig >/dev/null 2>&1 || true
fi

printf '%s\n' 'Installed. Restart Nemo to reload the navigation extension: nemo -q && nemo'
