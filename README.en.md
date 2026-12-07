# Nemo Quick Preview

**Languages:** [Русский](README.md) | English | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [简体中文](README.zh-CN.md) | [Deutsch](README.de.md)

A user preview of images, videos, documents, e-books, audio and archives for Nemo. It works through Nemo's stock D-Bus contract and the `nemo-python` extension; the system Nemo is not modified. Nemo is the file manager of the Linux desktop Cinnamon, so the project runs on Linux only; there is no macOS build.

## Controls

| Action | Key |
|---|---|
| Open a preview of the selected file / close the current one | `Space` |
| Audio/video: play / pause | `Space` |
| Audio/video: seek with acceleration while held | `Shift+←` / `Shift+→` |
| Open the current file in the system default application and close the preview | `Enter` |
| Close the preview | `Esc` |
| Move the current file to the trash and close the preview | `Delete` |
| Icon view: spatial navigation across icons | `←` `→` `↑` `↓` |
| List view: previous / next row | `↑` / `↓` |
| List view: collapse / expand a folder | `←` / `→` |
| PDF and convertible documents: previous / next page | `PageUp` / `PageDown` or `Shift+↑` / `Shift+↓` |
| Spreadsheet with several sheets: previous / next sheet (the same as clicking a tab at the bottom of the window) | `Shift+←` / `Shift+→` |
| Spreadsheet: scroll the sheet down / up by a screen | `PageDown` / `PageUp` |
| Spreadsheet: copy the cells selected by dragging | `Ctrl+C` |
| CSV/TSV table: copy the selected rows to the clipboard | `Ctrl+C` |
| Graphics: zoom out / in; text: decrease / increase font size; spreadsheet: sheet scale | `Ctrl+-` / `Ctrl+=` |
| Document: continuous vertical strip / page-by-page mode | `Ctrl+Shift+S` |
| Remove the saved settings of the current file and restore the defaults | `Ctrl+Shift+D` |
| Audio: pause / resume, seek | Button and slider in the window |
| Enable or disable remembering the window position and size | `Ctrl+Shift+L` |

The window is resized by dragging its frame as usual. The image scales together with the window while keeping its aspect ratio; video is scaled by `gtksink`. Zoomed-in graphics can be scrolled with the mouse wheel or a two-finger trackpad gesture and panned by dragging with the left button held. `Ctrl+Shift+S` merges the document's pages into a continuous vertical strip with the same scrolling; when returning to page-by-page mode, the current page is preserved. PDF, EPUB, FB2 and DjVu are rendered page by page through MuPDF with a cache of open pages; pages are scaled to the window size. In EPUB, FB2 and MOBI, `Ctrl+-` / `Ctrl+=` changes exactly the font size and re-paginates the text; in other documents it changes the graphical zoom. The current page number is shown in the title bar.

A spreadsheet is shown as one continuous table per sheet. The sheet scrolls in every direction with the mouse wheel or two fingers, while its frozen rows and columns — the header, the numbering — stay in place at the top and at the left. `Ctrl+-` / `Ctrl+=` changes the scale of the sheet, that is how many columns and rows fit into the window. Cells are selected by dragging, and `Ctrl+C` copies them as tab-separated text, which spreads over the cells when pasted into Excel or LibreOffice Calc. The sheet, the position on it and the scale are remembered like the page of a PDF.

When remembering is enabled, the current geometry is saved to `~/.config/nemo-quick-preview/geometry.json`. Subsequent moves and resizes of the pinned window are saved automatically. If the window is snapped to an edge or corner through the system Window Resize, the actual snapped area is preserved for the following opens. The geometry is applied to subsequent files and to new runs of the service. Pressing `Ctrl+Shift+L` again disables the mode and deletes the file. The toggle status is shown in the window title.

For PDF, EPUB, FB2, MOBI, XPS, CBZ, DjVu and convertible documents, the current page and zoom are saved automatically. A `sha256-<хэш содержимого>.spt` file (the placeholder in the name means "content hash") is created next to the source file with the SHA-256 hash, the `page` number and the `zoom` factor, so the position does not depend on the document name and is restored after renaming. For images, RAW, 3D models, DWG, text files, archives and fonts, the same sidecar file stores the `zoom` factor. For office documents, the source file is hashed, not the temporary PDF. If the directory is read-only, the preview keeps working and a save error is shown in the title bar. For a workbook with several sheets the same file also holds the number of the sheet, `sheet`, the scroll position, `offset`, and the scale.

For audio and video, the current playback position is saved in the same `sha256-<хэш содержимого>.spt` format next to the file, but in the `position` field, in seconds. It is written periodically, on pause, on seek and on closing the preview. After playback has fully finished, the saved position is reset to the beginning.

`Delete` moves the file to the system trash via `Gio.File.trash()` without an additional confirmation. Restoring is done with the OS's standard tools. If the trash is not available on the current file system, an error is displayed.

## Supported formats

- Images and video (images are decoded to at most four screen sizes; files of hundreds of megapixels that GdkPixbuf cannot open are decoded by Pillow); RAW CR2/NEF/ARW/DNG are decoded via LibRaw/rawpy. PSD/XCF are converted via ImageMagick, AI via MuPDF or Ghostscript.
- STL and OBJ: offscreen rendering of 3D geometry via trimesh and Matplotlib.
- DWG: conversion via LibreDWG to DXF and rendering via ezdxf with automatic scaling.
- OneNote `.one`: local conversion to PDF via Aspose.Note FOSS, without Microsoft Office and without network requests.
- HTML and Markdown: static rendering via WeasyPrint without JavaScript and network resources; a text fallback is available on error, and files over 1 MiB are shown as text right away.
- TTF, OTF, WOFF and WOFF2 fonts: name, style, text samples and glyphs.
- Text and source code: at most 1 MiB is loaded, syntax is highlighted via GtkSourceView. When the limit is exceeded, a warning is shown at the bottom of the window. Lines longer than 32 KiB of characters are cut (noted at the bottom of the window), and highlighting is turned off when a line is longer than 2000 characters: GtkSourceView takes far too long on such lines. Files without an extension and `.pub` public keys open as text.
- CSV and TSV: a table like in Excel — column heads A, B, C…, row numbers, numbers right-aligned; like text, at most 1 MiB is loaded and a note at the bottom of the window reports truncation. Rows are picked with the mouse: a click, Ctrl+click, Shift+click or dragging; `Ctrl+C` copies the selected rows as tab-separated text, which Excel or LibreOffice Calc pastes into cells.
- DOC/DOCX, XLS/XLSX/XLSM, PPT/PPTX/PPSX, ODF and their templates, RTF, VSD/VSDX: LibreOffice converts the document to a temporary PDF. Spreadsheets (XLS/XLSX/XLSM/ODS) are shown sheet by sheet, each as one continuous table with its frozen rows and columns, as long as the sheet holds at most 100 000 cells with data; a larger sheet is shown as its first 200 print pages: a sheet prints to a page per ~45 rows, so a large workbook would otherwise render into a PDF of gigabytes. A workbook with several sheets is shown sheet by sheet: tabs with the names of the visible sheets sit at the bottom of the window, a sheet is switched to by clicking its tab or with `Shift+←` / `Shift+→`.
- PDF, EPUB, FB2, DRM-free MOBI, XPS and CBZ: rendered directly via MuPDF; DjVu is rendered page by page via DjVuLibre and MuPDF.
- Audio: cover art, title, artist, album, duration, pause and seek via GStreamer.
- ZIP, TAR (including compressed variants), 7z, RAR, ISO and CAB: item name, size and date without unpacking the archive. The listing is read in the background and filled in chunks, so an archive with hundreds of thousands of entries does not hang the window. An archive without an extension, or with one that says nothing about the format, is recognized by its content.

Conversion and PDF rendering are performed in a temporary directory that is deleted when the file changes or the preview closes. Documents and archives require local files.

## Dependencies

- Nemo with `nemo-python`.
- Python 3, PyGObject and `python3-venv`.
- GTK 3, GtkSourceView 4, GdkPixbuf, ATK.
- GStreamer with `playbin`, `gtksink`, `GstPbutils` and codecs for the required formats.
- MuPDF 2.2 for PDF, EPUB, FB2, MOBI, XPS and CBZ; the installer creates an isolated `venv` and installs it via pip.
- DjVuLibre for DjVu; if the system `ddjvu` is absent, the installer unpacks Ubuntu packages into a user directory without `sudo`.
- LibreOffice for office documents, ODF, RTF and VSD. Showing a sheet as one continuous table needs LibreOffice 7.4 or newer; an older version opens it as print pages, all of them.
- `olefile` reads the frozen areas of an XLS file from the file itself; the installer installs it via pip into the same `venv`.
- `rawpy`/LibRaw for RAW CR2, NEF, ARW and DNG.
- FontTools and Brotli for fonts; WOFF/WOFF2 are converted to a temporary TTF, and Fontconfig registers the font for Pango.
- Python-Markdown and WeasyPrint for the static HTML/Markdown renderer. Pillow (installed with WeasyPrint) decodes images GdkPixbuf cannot open.
- ImageMagick for PSD/XCF and Ghostscript for PostScript variants of AI.
- trimesh, NumPy and Matplotlib for the offscreen STL/OBJ renderer.
- LibreDWG and ezdxf for DWG; if the system `dwg2dxf` is absent, the installer builds LibreDWG in a user directory, which requires GCC, Make and curl.
- Aspose.Note FOSS and ReportLab for the local OneNote to PDF conversion.
- `7zip` for 7z, ISO and CAB; ZIP and TAR are read with Python's own tools. RAR requires `7zip-rar` or `unrar`.

For Ubuntu:

```bash
sudo apt install \
  nemo nemo-python python3-gi python3-venv \
  gir1.2-atk-1.0 gir1.2-gdkpixbuf-2.0 \
  gir1.2-gst-plugins-base-1.0 gir1.2-gtk-3.0 gir1.2-gtksource-4 \
  gstreamer1.0-gtk3 gstreamer1.0-plugins-good \
  gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly gstreamer1.0-libav \
  libreoffice 7zip unrar imagemagick ghostscript \
  build-essential curl
```

The stock `nemo-preview` package is not required. The user D-Bus service takes priority over the identically named system service.

## Installation

```bash
git clone https://github.com/LoginByCall/nemo-quick-preview.git
cd nemo-quick-preview
./install.sh
nemo -q
nemo
```

`sudo` is not needed. The installer copies files into user directories, registers the D-Bus service and stops the old preview process. The first installation requires network access and Ubuntu package metadata: Python dependencies are installed via pip into an isolated `venv`, a local LibreDWG is built if the system `dwg2dxf` is absent, and if the system `ddjvu` is absent, the DjVuLibre packages are downloaded via `apt download` and unpacked into a user directory. Restarting Nemo is required to load the navigation extension.

## Project structure

```text
Nemo-preview/
├── install.sh
├── README.md
└── src/
    ├── nemo_quick_preview.py
    ├── nemo_quick_preview_formats.py
    └── nemo_quick_preview_navigation.py
```

| File | Purpose | Installed to |
|---|---|---|
| `src/nemo_quick_preview.py` | GTK window, multimedia, PDF, documents, text, archives, keys, geometry | `~/.local/lib/nemo-quick-preview/` |
| `src/nemo_quick_preview_formats.py` | Format detection, limited text reading, conversion, archive metadata | `~/.local/lib/nemo-quick-preview/` |
| `src/nemo_quick_preview_navigation.py` | Navigation through the active Nemo view | `~/.local/share/nemo-python/extensions/` |
| D-Bus service created by the installer | Autostart of the preview on Nemo's request | `~/.local/share/dbus-1/services/org.nemo.Preview.service` |

## Architecture

- `org.nemo.Preview`, `/org/nemo/Preview`: Nemo's stock interface with the `ShowFile(uri, xid, closeIfAlreadyShown)` and `Close()` methods. The XID of the source window is used to navigate in the correct Nemo window.
- `org.nemo.Preview.Navigation`, `/org/nemo/Preview/Navigation`: the project's internal interface for remembering the active window and passing navigation commands.
- List view uses the actual `GtkTreeModel`, so the current sort criterion and reverse order are preserved.
- Icon/compact view receives the arrow directly through `NemoIconContainer`; the selected URI is matched to an accessibility element.
- MuPDF opens PDF, EPUB, FB2, MOBI, XPS and CBZ directly. DjVuLibre extracts only the requested DjVu page into a single-page PDF, which MuPDF then renders; the temporary PDF is deleted immediately after the page is rendered, and the whole book is never converted. The first or saved page is rendered in a background thread at a size of up to 2000 px. The remaining pages are rendered only when opened. In continuous mode memory holds the visible pages plus two neighbours on each side, rendered ahead in a background thread; the temporary PNG cache keeps only 16 pages on each side of the current one and is removed when the file changes or the preview closes.
- Office documents, ODF, RTF and VSD are converted by LibreOffice to PDF in an isolated temporary directory, after which the same MuPDF renderer is used. The conversion runs in a background thread; the conversion that is already running is stopped as soon as the user selects a different file or closes the preview.
- A workbook with several sheets is shown sheet by sheet. The names of the visible sheets are read from the file itself (`xl/workbook.xml` for XLSX, `content.xml` for ODS; XLS and XLSB are first saved by LibreOffice as XLSX). A sheet is converted on its own when the viewer switches to it: LibreOffice gets a copy of the workbook holding that sheet alone, cut after its last valued row, and exports it as a single page. The page is opened once: the visible part and its margins are rendered from its display list in tiles with a reserve, so that scrolling mostly just moves ready tiles and a little more than the window is held in memory. The frozen rows and columns are read from the sheet (`<pane>`), from the view settings of an ODF workbook or from the records of an XLS file; LibreOffice measures their exact size by saving the workbook as ODF. A sheet with more than 100 000 cells of data opens as print pages, at most 200; with LibreOffice older than 7.4 any sheet opens as print pages, all of them: the old version does not understand the page limit. The sheet, the scale and the scroll position are saved in the sidecar.
- GtkSourceView selects the language by the file's name and MIME type. The text backend reads at most 1 MiB plus one byte to detect truncation. Lines longer than 32 KiB of characters are cut, and highlighting is switched off when a line is longer than 2000 characters.
- CSV and TSV are parsed with the `csv` module: the separator (comma, semicolon, tab or `|`) is picked from the first line, the encoding is UTF-8 or, failing that, cp1251 (what Excel writes). Like an archive, the table is filled in slices before it is shown, and columns are sized to their longest cell. `Ctrl+C` puts the selected rows on the clipboard as tab-separated text; a cell holding a tab, a quote or a line break is quoted the CSV way.
- Audio uses `GstPbutils.Discoverer` for tags and cover art, and `playbin` for playback and seeking. Audio and video share the same Space play/pause, the accelerating Shift+arrow seek and a SHA-256 sidecar with the position in seconds.
- RAW is decoded in a background thread via rawpy: first the embedded JPEG/bitmap is extracted, and if it is absent, a full decode is performed. The result is shown by the shared image renderer.
- TTF/OTF are registered in Fontconfig directly; WOFF/WOFF2 are first converted by FontTools to a temporary TTF. Text samples are rendered through Pango.
- HTML is rendered by WeasyPrint in a background thread. JavaScript is not executed, and HTTP/HTTPS/FTP resources are blocked; on error, as well as for files over 1 MiB, the previous text preview is opened. PDF-compatible AI is opened by MuPDF, and PostScript AI is converted by Ghostscript. PSD/XCF and STL/OBJ are rendered to temporary PNG via ImageMagick and Matplotlib Agg respectively.
- OneNote is converted by Aspose.Note FOSS to a temporary PDF and uses the shared page-by-page renderer with position saving. DWG is converted to DXF by LibreDWG in a background thread and rendered by ezdxf via Matplotlib Agg with automatic modelspace scaling.
- ZIP/TAR are read via `zipfile`/`tarfile`, 7z/ISO/CAB via `7z l -slt`, and RAR via 7z with a fallback to `unrar lt`; item contents are not extracted. The listing is read in a background thread and fills the table in chunks.
- The service is started with `GDK_BACKEND=x11` (XWayland under Wayland). This is necessary to preserve the absolute window position: Wayland does not provide an application with such an ability, and only the size would be kept there. A working XWayland is required; without an X server the service runs under Wayland.

## Limitations

- The text preview is limited to 1 MiB; Markdown and HTML over 1 MiB, as well as source code, are shown as text with highlighting, not as a rendered HTML page. The CSV and TSV table shows the same first 1 MiB.
- Images are decoded to at most four screen sizes, so fine details of very large pictures are smoothed at maximum zoom.
- EPUB and FB2 are shown with MuPDF's page layout; it may differ from the layout of a dedicated e-book reader.
- OneNote is shown through the PDF export of Aspose.Note FOSS; the placement of elements may differ from Microsoft OneNote.
- DWG is displayed as a projection of the modelspace onto the XY plane. ACIS objects and a full 3D render are not supported by the ezdxf engine.
- Archives are displayed only as a list of items: opening and extracting items from the preview window is not performed.
- In icon view, files with identical displayed names are skipped during URI matching, so that the wrong file is not opened.
- Manual icon placement uses Nemo's stock spatial navigation, not alphabetical order.
- A spreadsheet sheet with more than 100 000 cells of data is shown as print pages (at most 200), not as a continuous table.
- The frozen areas of an XLSB workbook are not found: LibreOffice loses them when it saves the workbook as XLSX, so such a sheet opens without its frozen rows and columns.
- Spreadsheets are drawn by LibreOffice: fonts missing on the system and unusual formatting may look different from Excel.

## Removal

```bash
rm -rf ~/.local/lib/nemo-quick-preview
rm -f ~/.local/share/nemo-python/extensions/nemo_quick_preview_navigation.py
rm -f ~/.local/share/dbus-1/services/org.nemo.Preview.service
nemo -q
nemo
```

The saved geometry is removed separately if needed:

```bash
rm -rf ~/.config/nemo-quick-preview
```

## License

The project is distributed under the MIT license. The full text is in the [LICENSE](LICENSE) file.
