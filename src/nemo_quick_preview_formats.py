"""Format detection, text reading, conversion, and archive listing helpers."""

from __future__ import annotations

import csv
import ctypes
import io
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import zipfile
import tarfile
from dataclasses import dataclass
from datetime import datetime
from html import unescape
from pathlib import Path
from xml.sax.saxutils import quoteattr

try:
    import pymupdf
except ImportError:
    pymupdf = None

try:
    import rawpy
except ImportError:
    rawpy = None

try:
    from fontTools.ttLib import TTFont
except ImportError:
    TTFont = None


MAX_TEXT_BYTES = 1024 * 1024
MAX_TEXT_LINE_CHARS = 32 * 1024
MAX_HIGHLIGHT_LINE_CHARS = 2000
_CONVERSION_TIMEOUT = 120
SPREADSHEET_PAGE_LIMIT = 200
_SPREADSHEET_SUFFIXES = frozenset({".xls", ".xlsx", ".xlsm", ".xlsb", ".xltx", ".ods", ".ots"})
_ARCHIVE_TIMEOUT = 60
_conversions = set()
_conversions_lock = threading.Lock()


@dataclass(frozen=True)
class TextData:
    text: str
    truncated: bool
    lines_cut: bool
    highlight: bool


@dataclass(frozen=True)
class TableData:
    rows: list[list[str]]
    truncated: bool


@dataclass(frozen=True)
class ArchiveEntry:
    name: str
    size: int | None
    modified: str
    is_directory: bool


@dataclass(frozen=True)
class FontData:
    path: str
    family: str
    style: str
    full_name: str


class DocumentRenderer:
    def __init__(self, path: str, font_scale: float = 1.0):
        if pymupdf is None:
            raise RuntimeError(
                "Для PDF, EPUB, FB2, MOBI, XPS, CBZ и DjVu нужен MuPDF. "
                "Переустановите превью через install.sh или установите python3-pymupdf."
            )
        try:
            self.document = pymupdf.open(path)
            self.is_reflowable = self.document.is_reflowable
            if self.is_reflowable and font_scale != 1.0:
                rect = self.document[0].rect
                self.document.layout(
                    width=rect.width, height=rect.height, fontsize=11 * font_scale
                )
            self.page_count = self.document.page_count
            self.page_sizes = [
                (self.document[index].rect.width, self.document[index].rect.height)
                for index in range(self.page_count)
            ]
        except Exception as exc:
            raise RuntimeError(f"MuPDF не смог открыть «{path}»: {exc}") from exc
        if self.page_count < 1:
            self.document.close()
            raise RuntimeError(f"Документ «{path}» не содержит страниц")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.document.close()

    def close(self):
        self.document.close()

    def render_page(self, page_index: int, output: Path, max_dimension: int) -> None:
        try:
            page = self.document.load_page(page_index)
            rect = page.rect
            scale = min(max_dimension / rect.width, max_dimension / rect.height)
            pixmap = page.get_pixmap(
                matrix=pymupdf.Matrix(scale, scale), alpha=False, annots=True
            )
            temporary = output.with_name(f"{output.stem}.tmp.png")
            pixmap.save(str(temporary))
            temporary.replace(output)
        except Exception as exc:
            raise RuntimeError(
                f"Не удалось отрендерить страницу {page_index + 1}: {exc}"
            ) from exc

    def page_words(self, page_index: int, cache_dir: Path):
        try:
            page = self.document.load_page(page_index)
            return list(page.get_text("words"))
        except Exception:
            return []


class DjvuRenderer:
    def __init__(self, path: str):
        self.path = path
        self.is_reflowable = False
        self.page_sizes = None
        self._page_rects = {}
        result = _run_conversion(
            ["djvused", path, "-e", "n"], Path(path), "djvulibre-bin"
        )
        try:
            self.page_count = int(result.stdout.strip())
        except ValueError as exc:
            raise RuntimeError(f"djvused не сообщил число страниц «{path}»") from exc
        if self.page_count < 1:
            raise RuntimeError(f"Документ «{path}» не содержит страниц")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        pass

    def close(self):
        pass

    def render_page(self, page_index: int, output: Path, max_dimension: int) -> None:
        with tempfile.TemporaryDirectory(prefix=".djvu-page-", dir=output.parent) as directory:
            pdf_path = Path(directory) / "page.pdf"
            _run_conversion(
                [
                    "ddjvu", "-format=pdf", f"-page={page_index + 1}",
                    self.path, str(pdf_path),
                ],
                Path(self.path),
                "djvulibre-bin",
            )
            with DocumentRenderer(str(pdf_path)) as renderer:
                renderer.render_page(0, output, max_dimension)

    def _page_pdf(self, page_index: int, cache_dir: Path) -> Path:
        pdf_path = cache_dir / f"page-{page_index + 1}.pdf"
        if not pdf_path.exists():
            _run_conversion(
                [
                    "ddjvu", "-format=pdf", f"-page={page_index + 1}",
                    self.path, str(pdf_path),
                ],
                Path(self.path),
                "djvulibre-bin",
            )
        return pdf_path

    def page_words(self, page_index: int, cache_dir: Path):
        if pymupdf is None:
            return []
        try:
            with pymupdf.open(str(self._page_pdf(page_index, cache_dir))) as document:
                page = document.load_page(0)
                rect = page.rect
                self._page_rects[page_index] = (rect.width, rect.height)
                return list(page.get_text("words"))
        except Exception:
            return []

    def page_rect(self, page_index: int, cache_dir: Path):
        if page_index not in self._page_rects:
            self.page_words(page_index, cache_dir)
        return self._page_rects.get(page_index)


def open_document_renderer(path: str, font_scale: float = 1.0):
    if Path(path).suffix.lower() in _DJVU_EXTENSIONS:
        return DjvuRenderer(path)
    return DocumentRenderer(path, font_scale)


_OFFICE_EXTENSIONS = frozenset({
    ".doc", ".docx", ".dotx", ".xls", ".xlsx", ".xlsm", ".xlsb", ".xltx",
    ".ppt", ".pptx", ".ppsx", ".potx",
    ".odt", ".ods", ".odp", ".odg", ".odf", ".ott", ".ots", ".otp", ".rtf",
    ".vsd", ".vsdx",
})
_EBOOK_EXTENSIONS = frozenset({".epub", ".fb2", ".mobi", ".xps", ".cbz"})
_DJVU_EXTENSIONS = frozenset({".djvu", ".djv"})
_IMAGE_EXTENSIONS = frozenset({
    ".jpg", ".jpeg", ".jpe", ".png", ".gif", ".bmp", ".dib", ".webp",
    ".tif", ".tiff", ".svg", ".svgz", ".ico", ".avif", ".heic",
    ".heif", ".jxl", ".pnm", ".pbm", ".pgm", ".ppm", ".xpm",
})
_RAW_EXTENSIONS = frozenset({".cr2", ".nef", ".arw", ".dng"})
_FONT_EXTENSIONS = frozenset({".ttf", ".otf", ".woff", ".woff2"})
_HTML_EXTENSIONS = frozenset({".html", ".htm", ".xhtml"})
_MARKDOWN_EXTENSIONS = frozenset({".md", ".markdown", ".mdown", ".mkd"})
_TABLE_EXTENSIONS = frozenset({".csv", ".tsv"})
_RENDERED_IMAGE_EXTENSIONS = frozenset({".psd", ".xcf"})
_MODEL_EXTENSIONS = frozenset({".stl", ".obj"})
_DWG_EXTENSIONS = frozenset({".dwg"})
_ONENOTE_EXTENSIONS = frozenset({".one"})
_VIDEO_EXTENSIONS = frozenset({
    ".mp4", ".m4v", ".mkv", ".webm", ".avi", ".mov", ".qt", ".wmv",
    ".mpg", ".mpeg", ".mpe", ".mpv", ".m2v", ".ts", ".m2ts", ".mts",
    ".flv", ".f4v", ".3gp", ".3g2", ".ogv", ".vob",
})
_AUDIO_EXTENSIONS = frozenset({
    ".mp3", ".wav", ".wave", ".flac", ".ogg", ".oga", ".opus", ".m4a",
    ".aac", ".wma", ".aif", ".aiff", ".aifc", ".ape", ".mid", ".midi",
    ".amr", ".au", ".snd",
})
_TEXT_EXTENSIONS = frozenset({
    ".txt", ".text", ".log",
    ".rst", ".adoc", ".asciidoc", ".org", ".json",
    ".jsonl", ".ndjson", ".xml", ".xsd", ".xsl", ".xslt", ".html",
    ".htm", ".xhtml", ".css", ".scss", ".sass", ".less", ".js", ".mjs",
    ".cjs", ".jsx", ".ts", ".tsx", ".py", ".pyw", ".pyi", ".java",
    ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx", ".cs",
    ".go", ".rs", ".rb", ".php", ".pl", ".pm", ".lua", ".r", ".swift",
    ".kt", ".kts", ".scala", ".sh", ".bash", ".zsh", ".fish", ".ksh",
    ".ps1", ".bat", ".cmd", ".sql", ".yaml", ".yml", ".toml", ".ini",
    ".cfg", ".conf", ".properties", ".env", ".gitignore", ".gitattributes",
    ".diff", ".patch", ".tex", ".bib", ".cmake", ".make", ".mk",
    ".dockerfile", ".v", ".vhdl", ".hs", ".erl", ".ex", ".exs", ".clj",
})
_7Z_EXTENSIONS = frozenset({".7z", ".iso", ".cab", ".rar"})
_ARCHIVE_EXTENSIONS = _7Z_EXTENSIONS | frozenset({".zip", ".tar", ".tgz", ".tbz", ".tbz2", ".txz", ".tzst"})
_TAR_EXTENSIONS = frozenset({".tar", ".tgz", ".tbz", ".tbz2", ".txz", ".tzst"})
_COMPRESSED_TAR_SUFFIXES = (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst")

_OFFICE_MIME_TYPES = frozenset({
    "application/msword",
    "application/vnd.ms-word",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.template",
    "application/vnd.ms-excel",
    "application/vnd.ms-excel.sheet.macroenabled.12",
    "application/vnd.ms-excel.sheet.binary.macroenabled.12",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.template",
    "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.presentationml.slideshow",
    "application/vnd.openxmlformats-officedocument.presentationml.template",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.text-template",
    "application/vnd.oasis.opendocument.spreadsheet",
    "application/vnd.oasis.opendocument.spreadsheet-template",
    "application/vnd.oasis.opendocument.presentation",
    "application/vnd.oasis.opendocument.presentation-template",
    "application/vnd.oasis.opendocument.graphics",
    "application/vnd.oasis.opendocument.formula",
    "application/rtf",
    "text/rtf",
    "application/vnd.visio",
    "application/x-visio",
    "application/vnd.ms-visio.drawing.main+xml",
})
_EBOOK_MIME_TYPES = frozenset({
    "application/epub+zip",
    "application/x-fictionbook+xml",
    "application/x-fb2+xml",
    "text/fb2+xml",
    "application/x-mobipocket-ebook",
    "application/vnd.amazon.mobi8-ebook",
    "application/oxps",
    "application/vnd.ms-xpsdocument",
    "application/vnd.comicbook+zip",
    "application/x-cbz",
})
_DJVU_MIME_TYPES = frozenset({
    "image/vnd.djvu",
    "image/x-djvu",
    "image/x.djvu",
})
_ARCHIVE_MIME_TYPES = frozenset({
    "application/zip",
    "application/x-zip",
    "application/x-zip-compressed",
    "application/x-7z-compressed",
    "application/x-tar",
    "application/x-gtar",
    "application/x-compressed-tar",
    "application/x-bzip-compressed-tar",
    "application/x-xz-compressed-tar",
    "application/x-iso9660-image",
    "application/x-iso",
    "application/vnd.ms-cab-compressed",
    "application/x-cab",
    "application/vnd.rar",
    "application/x-rar",
    "application/x-rar-compressed",
    "application/rar",
})
_RAW_MIME_TYPES = frozenset({
    "image/x-canon-cr2",
    "image/x-nikon-nef",
    "image/x-sony-arw",
    "image/x-adobe-dng",
    "image/dng",
    "image/x-dng",
})
_FONT_MIME_TYPES = frozenset({
    "font/ttf",
    "font/otf",
    "font/woff",
    "font/woff2",
    "application/font-woff",
    "application/font-woff2",
    "application/x-font-ttf",
    "application/x-font-otf",
})
_HTML_MIME_TYPES = frozenset({"text/html", "application/xhtml+xml"})
_RENDERED_IMAGE_MIME_TYPES = frozenset({
    "image/vnd.adobe.photoshop",
    "application/x-photoshop",
    "application/photoshop",
    "image/x-xcf",
    "application/x-xcf",
})
_MODEL_MIME_TYPES = frozenset({
    "model/stl",
    "model/obj",
    "application/sla",
    "application/vnd.ms-pki.stl",
    "text/x-obj",
})
_AI_MIME_TYPES = frozenset({
    "application/illustrator",
    "application/vnd.adobe.illustrator",
})
_DWG_MIME_TYPES = frozenset({
    "application/acad",
    "application/x-acad",
    "application/autocad",
    "application/x-autocad",
    "application/dwg",
    "application/x-dwg",
    "image/vnd.dwg",
    "image/x-dwg",
})
_ONENOTE_MIME_TYPES = frozenset({
    "application/onenote",
    "application/msonenote",
    "application/x-onenote",
})
_TEXT_MIME_TYPES = frozenset({
    "application/json", "application/ld+json", "application/xml",
    "application/xhtml+xml", "application/javascript", "application/x-javascript",
    "application/x-sh", "application/x-shellscript", "application/x-python",
    "application/x-perl", "application/x-ruby", "application/x-php",
    "application/sql", "application/yaml", "application/x-yaml",
    "application/toml",
})
_MARKDOWN_MIME_TYPES = frozenset({
    "text/markdown", "application/markdown", "application/x-markdown",
})
_TABLE_MIME_TYPES = frozenset({
    "text/csv", "text/tab-separated-values", "text/comma-separated-values", "application/csv",
})


def read_text(path: str) -> TextData:
    """Read at most one MiB of a UTF-8 text file, keeping lines short enough to display fast."""
    try:
        with open(path, "rb") as stream:
            data = stream.read(MAX_TEXT_BYTES + 1)
    except OSError as exc:
        raise RuntimeError(f"Не удалось прочитать текстовый файл «{path}»: {exc}") from exc

    truncated = len(data) > MAX_TEXT_BYTES
    data = data[:MAX_TEXT_BYTES]
    if b"\x00" in data:
        raise RuntimeError(
            f"Файл «{path}» содержит NUL-байты и похож на бинарный; "
            "откройте его в специализированной программе."
        )
    # GtkSourceView lays out and highlights a line in time quadratic in its length, so a
    # minified single-line file would freeze the window for seconds.
    lines = data.decode("utf-8-sig", errors="replace").split("\n")
    longest = max(map(len, lines))
    lines_cut = longest > MAX_TEXT_LINE_CHARS
    if lines_cut:
        lines = [line[:MAX_TEXT_LINE_CHARS] for line in lines]
    return TextData(
        "\n".join(lines), truncated, lines_cut, longest <= MAX_HIGHLIGHT_LINE_CHARS
    )


def _guess_delimiter(text: str) -> str:
    """The most frequent of the usual separators outside quotes on the first line."""
    counts = {delimiter: 0 for delimiter in (",", ";", "\t", "|")}
    quoted = False
    for char in text.partition("\n")[0]:
        if char == '"':
            quoted = not quoted
        elif not quoted and char in counts:
            counts[char] += 1
    return max(counts, key=counts.get)


def read_table(path: str) -> TableData:
    """Read the leading rows of a CSV/TSV file, at most one MiB like text."""
    try:
        with open(path, "rb") as stream:
            data = stream.read(MAX_TEXT_BYTES + 1)
    except OSError as exc:
        raise RuntimeError(f"Не удалось прочитать файл «{path}»: {exc}") from exc

    truncated = len(data) > MAX_TEXT_BYTES
    data = data[:MAX_TEXT_BYTES]
    if b"\x00" in data:
        raise RuntimeError(
            f"Файл «{path}» содержит NUL-байты и похож на бинарный; "
            "откройте его в специализированной программе."
        )
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Excel saves CSV in the system encoding unless "CSV UTF-8" is chosen.
        text = data.decode("cp1251", errors="replace")
    if truncated:
        # The byte limit cuts the file in the middle of a line: that line is dropped.
        cut = text.rfind("\n")
        text = text[:cut] if cut >= 0 else ""
    delimiter = "\t" if Path(path).suffix.lower() == ".tsv" else _guess_delimiter(text)
    rows = [row for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) if row]
    return TableData(rows, truncated)


def _clipboard_cell(cell: str) -> str:
    if any(part in cell for part in "\t\r\n\""):
        return '"' + cell.replace('"', '""') + '"'
    return cell


def table_clipboard_text(rows: list[list[str]]) -> str:
    """Rows as tab-separated lines for the clipboard.

    A cell holding a tab, a quote or a line break is quoted the CSV way, so that a spreadsheet
    pastes the lines back into cells.
    """
    return "\n".join("\t".join(map(_clipboard_cell, row)) for row in rows)


def is_number(value: str) -> bool:
    try:
        float(value)
    except ValueError:
        return False
    return True


def render_raw_preview(path: str, output_dir: str) -> str:
    if rawpy is None:
        raise RuntimeError("Для RAW-изображений нужен пакет rawpy. Переустановите предпросмотр.")
    output_directory = Path(output_dir)
    with rawpy.imread(path) as raw:
        try:
            thumbnail = raw.extract_thumb()
        except Exception:
            output = output_directory / "preview.ppm"
            data = raw.postprocess()
        else:
            if thumbnail.format == rawpy.ThumbFormat.JPEG:
                output = output_directory / "preview.jpg"
                output.write_bytes(thumbnail.data)
                return str(output)
            output = output_directory / "preview.ppm"
            data = thumbnail.data

    if data.ndim != 3 or data.shape[2] != 3:
        raise RuntimeError(f"RAW-декодер вернул неподдерживаемое изображение «{path}»")
    with output.open("wb") as stream:
        stream.write(f"P6\n{data.shape[1]} {data.shape[0]}\n255\n".encode("ascii"))
        stream.write(data.astype("uint8", copy=False).tobytes())
    return str(output)


def prepare_font(path: str, output_dir: str) -> FontData:
    if TTFont is None:
        raise RuntimeError("Для просмотра шрифтов нужен пакет fonttools. Переустановите предпросмотр.")
    font = TTFont(path)
    try:
        name_table = font["name"] if "name" in font else None
        full_name = name_table.getDebugName(4) if name_table is not None else None
        full_name = full_name or Path(path).stem
        family = name_table.getDebugName(1) if name_table is not None else None
        style = name_table.getDebugName(2) if name_table is not None else None
        output_path = path
        if font.flavor is not None:
            if font.flavor not in ("woff", "woff2"):
                raise RuntimeError(f"Неподдерживаемый вариант шрифта «{path}»")
            output_path = str(Path(output_dir) / "font.ttf")
            font.flavor = None
            font.save(output_path)
    finally:
        font.close()
    return FontData(output_path, family or full_name, style or "Regular", full_name)


def register_font(path: str) -> None:
    fontconfig = ctypes.CDLL("libfontconfig.so.1")
    fontconfig.FcConfigGetCurrent.argtypes = []
    fontconfig.FcConfigGetCurrent.restype = ctypes.c_void_p
    fontconfig.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    fontconfig.FcConfigAppFontAddFile.restype = ctypes.c_int
    config = fontconfig.FcConfigGetCurrent()
    if not config or not fontconfig.FcConfigAppFontAddFile(config, str(path).encode("utf-8")):
        raise RuntimeError(f"Fontconfig не смог загрузить шрифт «{path}»")


def render_html_to_pdf(path: str, output_dir: str) -> str:
    if Path(path).stat().st_size > MAX_TEXT_BYTES:
        raise RuntimeError("HTML-файл больше 1 МиБ; показан текстовый режим.")
    try:
        from weasyprint import HTML, URLFetcher
    except ImportError as exc:
        raise RuntimeError("Для HTML-рендера нужен пакет weasyprint.") from exc

    output = Path(output_dir) / "document.pdf"
    fetcher = URLFetcher(allowed_protocols=("file", "data"))
    HTML(filename=path, url_fetcher=fetcher).write_pdf(str(output))
    return str(output)


def render_markdown_to_pdf(path: str, output_dir: str, font_scale: float = 1.0) -> str:
    data = read_text(path)
    if data.truncated:
        raise RuntimeError("Markdown-файл больше 1 МиБ; показан текстовый режим.")
    try:
        from markdown import markdown
        from weasyprint import HTML, URLFetcher
    except ImportError as exc:
        raise RuntimeError("Для Markdown-рендера нужны пакеты markdown и weasyprint.") from exc

    body = markdown(data.text, extensions=("extra", "sane_lists"))
    document = f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
@page {{ margin: 20mm; }}
body {{ font-family: sans-serif; font-size: {font_scale * 100}%; line-height: 1.5; }}
pre {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
code {{ font-family: monospace; }}
img {{ max-width: 100%; }}
table {{ border-collapse: collapse; }}
th, td {{ border: 1px solid #999; padding: 0.3em 0.6em; }}
</style></head><body>{body}</body></html>"""
    output = Path(output_dir) / "document.pdf"
    fetcher = URLFetcher(allowed_protocols=("file", "data"))
    source = Path(path).resolve()
    HTML(string=document, base_url=source.as_uri(), url_fetcher=fetcher).write_pdf(str(output))
    return str(output)


def render_image_preview(path: str, output_dir: str) -> str:
    output = Path(output_dir) / "preview.png"
    source = f"{path}[0]" if Path(path).suffix.lower() == ".psd" else path
    _run_conversion(
        ["convert", source, "-flatten", "-resize", "2000x2000>", str(output)],
        Path(path),
        "imagemagick",
        "PNG",
    )
    return str(output)


def render_huge_image_preview(path: str, output_dir: str, box: tuple[int, int]) -> str:
    """Decode an image GdkPixbuf refused; JPEG is scaled down by the decoder itself."""
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError(
            "Для очень больших изображений нужен пакет Pillow. Переустановите предпросмотр."
        ) from exc
    # The file was chosen by the user, so Pillow's decompression-bomb limit does not apply.
    limit, Image.MAX_IMAGE_PIXELS = Image.MAX_IMAGE_PIXELS, None
    try:
        with Image.open(path) as image:
            image.draft("RGB", box)
            image.thumbnail(box)
            output = Path(output_dir) / "preview.png"
            image.convert("RGB").save(str(output))
    finally:
        Image.MAX_IMAGE_PIXELS = limit
    return str(output)


def convert_ai_to_pdf(path: str, output_dir: str) -> str:
    source = Path(path)
    if source.stat().st_size == 0:
        raise RuntimeError(f"AI-файл «{source.name}» пуст")
    if pymupdf is not None:
        try:
            document = pymupdf.open(path)
            try:
                if document.page_count > 0:
                    return path
            finally:
                document.close()
        except Exception:
            pass
    output = Path(output_dir) / "document.pdf"
    _run_conversion(
        [
            "gs", "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER",
            "-sDEVICE=pdfwrite", f"-sOutputFile={output}", path,
        ],
        source,
        "ghostscript",
    )
    return str(output)


def convert_onenote_to_pdf(path: str, output_dir: str) -> str:
    try:
        from aspose.note import Document, SaveFormat
    except ImportError as exc:
        raise RuntimeError("Для OneNote нужен пакет aspose-note-foss с поддержкой PDF.") from exc

    output = Path(output_dir) / "document.pdf"
    try:
        document = Document(path)
        document.Save(str(output), SaveFormat.Pdf)
    except Exception as exc:
        raise RuntimeError(f"Не удалось преобразовать OneNote «{Path(path).name}»: {exc}") from exc
    return str(output)


def render_dwg_preview(path: str, output_dir: str) -> str:
    output_directory = Path(output_dir)
    dxf_path = output_directory / "drawing.dxf"
    _run_conversion(
        ["dwg2dxf", "-o", str(dxf_path), path],
        Path(path),
        "libredwg",
        "DXF",
    )
    try:
        from ezdxf import recover
        from ezdxf.addons.drawing import Frontend, RenderContext
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
        from ezdxf.addons.drawing.properties import LayoutProperties
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
    except ImportError as exc:
        raise RuntimeError("Для DWG нужны LibreDWG и пакет ezdxf.") from exc

    try:
        document, auditor = recover.readfile(str(dxf_path))
    except Exception as exc:
        raise RuntimeError(f"Не удалось прочитать DXF после преобразования DWG: {exc}") from exc
    if auditor.has_errors:
        raise RuntimeError("Преобразованный DXF содержит критические ошибки")
    # LibreDWG помечает экспортированные слои выключенными, хотя сами объекты присутствуют.
    for layer in document.layers:
        layer.on()

    figure = Figure(figsize=(8, 8), dpi=160)
    FigureCanvasAgg(figure)
    axes = figure.add_axes([0, 0, 1, 1])
    axes.set_axis_off()
    context = RenderContext(document)
    backend = MatplotlibBackend(axes)
    layout = document.modelspace()
    layout_properties = LayoutProperties.from_layout(layout)
    layout_properties.set_colors("#FFFFFF")
    Frontend(context, backend).draw_layout(
        layout, finalize=True, layout_properties=layout_properties
    )
    output = output_directory / "preview.png"
    figure.savefig(str(output), dpi=160, facecolor=axes.get_facecolor(), transparent=True)
    figure.clear()
    return str(output)


def render_model_preview(path: str, output_dir: str) -> str:
    try:
        import numpy as np
        import trimesh
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    except ImportError as exc:
        raise RuntimeError("Для STL/OBJ нужны пакеты trimesh и matplotlib.") from exc

    mesh = trimesh.load(path, force="mesh", process=False)
    vertices = np.asarray(mesh.vertices)
    faces = np.asarray(mesh.faces)
    if vertices.size == 0 or faces.size == 0:
        raise RuntimeError(f"Модель «{path}» не содержит граней")
    # shortcut: очень большие модели отображаются с прореженными гранями, полный LOD нужен при интерактивном 3D.
    if len(faces) > 50000:
        faces = faces[::int(np.ceil(len(faces) / 50000))]
    bounds = np.asarray(mesh.bounds)
    if bounds.shape != (2, 3) or not np.isfinite(bounds).all():
        raise RuntimeError(f"Не удалось определить размеры модели «{path}»")
    center = bounds.mean(axis=0)
    radius = max(float((bounds[1] - bounds[0]).max()) / 2, 1e-9)

    figure = Figure(figsize=(8, 8), dpi=160)
    canvas = FigureCanvasAgg(figure)
    axes = figure.add_subplot(111, projection="3d")
    axes.add_collection3d(Poly3DCollection(
        vertices[faces], facecolor="#4c78a8", edgecolor="#17252f", linewidth=0.05
    ))
    axes.set_xlim(center[0] - radius, center[0] + radius)
    axes.set_ylim(center[1] - radius, center[1] + radius)
    axes.set_zlim(center[2] - radius, center[2] + radius)
    axes.set_box_aspect((1, 1, 1))
    axes.view_init(elev=25, azim=45)
    axes.set_axis_off()
    figure.subplots_adjust(left=0, right=1, bottom=0, top=1)
    output = Path(output_dir) / "preview.png"
    canvas.print_png(str(output))
    figure.clear()
    return str(output)


def _is_compressed_tar(name: str) -> bool:
    return name.endswith(_COMPRESSED_TAR_SUFFIXES)


def format_kind(path: str, mime_type: str) -> str:
    """Return the preview category for a path and its detected MIME type."""
    mime = mime_type.partition(";")[0].strip().lower()
    name = Path(path).name.lower()
    suffix = Path(name).suffix

    # These ZIP-based formats must win over their generic container MIME type.
    if suffix in _OFFICE_EXTENSIONS:
        return "office"
    if suffix in _EBOOK_EXTENSIONS:
        return "ebook"
    if suffix in _DJVU_EXTENSIONS:
        return "djvu"
    if suffix in _RAW_EXTENSIONS:
        return "raw"
    if suffix in _FONT_EXTENSIONS:
        return "font"
    if suffix in _HTML_EXTENSIONS:
        return "html"
    if suffix in _MARKDOWN_EXTENSIONS:
        return "markdown"
    if suffix in _RENDERED_IMAGE_EXTENSIONS:
        return "rendered_image"
    if suffix in _MODEL_EXTENSIONS:
        return "model"
    if suffix in _DWG_EXTENSIONS:
        return "dwg"
    if suffix in _ONENOTE_EXTENSIONS:
        return "onenote"
    if suffix in _TABLE_EXTENSIONS:
        return "table"
    if suffix == ".ai":
        return "ai"

    if mime == "application/pdf" or suffix == ".pdf":
        return "pdf"
    if mime in _DJVU_MIME_TYPES:
        return "djvu"
    if mime in _OFFICE_MIME_TYPES:
        return "office"
    if mime in _EBOOK_MIME_TYPES:
        return "ebook"
    if mime in _RAW_MIME_TYPES:
        return "raw"
    if mime in _FONT_MIME_TYPES:
        return "font"
    if mime in _MARKDOWN_MIME_TYPES:
        return "markdown"
    if mime in _HTML_MIME_TYPES:
        return "html"
    if mime in _RENDERED_IMAGE_MIME_TYPES:
        return "rendered_image"
    if mime in _MODEL_MIME_TYPES:
        return "model"
    if mime in _AI_MIME_TYPES:
        return "ai"
    if mime in _DWG_MIME_TYPES:
        return "dwg"
    if mime in _ONENOTE_MIME_TYPES:
        return "onenote"
    if mime.startswith("image/"):
        return "image"
    if mime.startswith("video/"):
        return "video"
    if mime.startswith("audio/"):
        return "audio"
    if mime in _TABLE_MIME_TYPES:
        return "table"
    if mime.startswith("text/") or mime in _TEXT_MIME_TYPES or mime.endswith(("+xml", "+json")):
        return "text"
    if mime in _ARCHIVE_MIME_TYPES:
        return "archive"

    if suffix in _IMAGE_EXTENSIONS:
        return "image"
    if suffix in _VIDEO_EXTENSIONS:
        return "video"
    if suffix in _AUDIO_EXTENSIONS:
        return "audio"
    if suffix in _TEXT_EXTENSIONS or name in {
        "makefile", "dockerfile", "containerfile", "rakefile", "gemfile",
    }:
        return "text"
    if suffix in _ARCHIVE_EXTENSIONS or _is_compressed_tar(name):
        return "archive"
    return "unsupported"


def _process_output(result: subprocess.CompletedProcess[str]) -> str:
    details = "\n".join(
        part.strip() for part in (result.stderr, result.stdout) if part and part.strip()
    )
    if len(details) > 2000:
        details = details[-2000:]
    return details


class ConversionStopped(RuntimeError):
    """The conversion was killed, by the timeout or because the preview moved on: a retry is pointless."""


class ConversionTimeout(ConversionStopped):
    pass


def _kill_conversion(process):
    # Each conversion runs in its own session: soffice forks soffice.bin, so the whole group goes.
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def cancel_conversions():
    """Stop the conversions still running for a preview the user has already left.

    Only the signal is sent here: the thread that started the process reads its output and reaps it.
    """
    with _conversions_lock:
        for process in _conversions:
            _kill_conversion(process)


def _run_conversion(
    command: list[str], source: Path, package: str, target: str = "PDF"
) -> subprocess.CompletedProcess[str]:
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            f"Не найдена программа «{command[0]}». Для преобразования «{source.name}» "
            f"установите пакет Ubuntu: sudo apt install {package}."
        ) from exc
    except OSError as exc:
        raise RuntimeError(f"Не удалось запустить преобразование «{source.name}»: {exc}") from exc
    with _conversions_lock:
        _conversions.add(process)
    try:
        stdout, stderr = process.communicate(timeout=_CONVERSION_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        _kill_conversion(process)
        process.communicate()
        raise ConversionTimeout(
            f"Преобразование файла «{source.name}» заняло больше "
            f"{_CONVERSION_TIMEOUT} секунд и было остановлено."
        ) from exc
    finally:
        with _conversions_lock:
            _conversions.discard(process)

    result = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
    if process.returncode == -signal.SIGKILL:
        raise ConversionStopped(f"Преобразование файла «{source.name}» остановлено.")
    if result.returncode != 0:
        details = _process_output(result)
        message = f"Не удалось преобразовать файл «{source.name}» в {target}."
        if details:
            message += f"\n{details}"
        raise RuntimeError(message)
    return result


def is_spreadsheet(path: str) -> bool:
    return Path(path).suffix.lower() in _SPREADSHEET_SUFFIXES


def spreadsheet_page_limit(path: str) -> int | None:
    """How many leading pages of a spreadsheet the preview exports; None for any other document."""
    if is_spreadsheet(path):
        return SPREADSHEET_PAGE_LIMIT
    return None


def _pdf_export_filter(source: Path) -> str:
    # A sheet prints to a page per ~45 rows: a 300 000-row workbook made LibreOffice render
    # 13 000 pages into a 1.3 GB PDF and the preview fail, so only the leading pages are exported.
    if spreadsheet_page_limit(str(source)) is not None:
        options = json.dumps({
            "PageRange": {"type": "string", "value": f"1-{SPREADSHEET_PAGE_LIMIT}"},
        })
        return f"pdf:calc_pdf_Export:{options}"
    return "pdf"


def convert_to_pdf(path: str, output_dir: str) -> str:
    """Convert an office document to a validated PDF."""
    source = Path(path)
    kind = format_kind(path, "")
    if kind != "office":
        raise RuntimeError(f"Формат файла «{source.name}» нельзя преобразовать в PDF этим модулем.")
    if not source.is_file():
        raise RuntimeError(f"Исходный файл для преобразования не найден: «{path}».")

    output_directory = Path(output_dir)
    try:
        output_directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise RuntimeError(f"Не удалось создать каталог для PDF «{output_dir}»: {exc}") from exc
    output_path = output_directory / f"{source.stem}.pdf"

    export_filter = _pdf_export_filter(source)
    try:
        result = _run_libreoffice(source, output_directory, export_filter)
    except ConversionStopped:
        raise
    except RuntimeError:
        if export_filter == "pdf":
            raise
        # LibreOffice older than 7.4 does not understand filter options: export everything.
        result = _run_libreoffice(source, output_directory, "pdf")

    try:
        valid = output_path.is_file() and output_path.stat().st_size > 0
    except OSError as exc:
        raise RuntimeError(f"Не удалось проверить созданный PDF «{output_path}»: {exc}") from exc
    if not valid:
        message = f"Преобразование завершилось, но PDF «{output_path}» отсутствует или пуст."
        details = _process_output(result)
        if details:
            message += f"\n{details}"
        raise RuntimeError(message)
    return str(output_path)


def _run_libreoffice(source: Path, output_directory: Path, target: str) -> subprocess.CompletedProcess[str]:
    """Run LibreOffice once, with a profile of its own so that it never touches the user's."""
    with tempfile.TemporaryDirectory(prefix=".lo-profile-", dir=output_directory) as profile:
        return _run_conversion(
            [
                "soffice", "--headless", f"-env:UserInstallation={Path(profile).resolve().as_uri()}",
                "--convert-to", target, "--outdir", str(output_directory), str(source),
            ],
            source,
            "libreoffice",
        )


_ATTRIBUTE = re.compile(r"([\w:.-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
_HIDDEN_STYLE = b"nemo-preview-hidden"


def _start_tags(xml: bytes, pattern: bytes) -> list[tuple[int, int, bytes, dict[str, str]]]:
    """Start tags matching the pattern as (start, end, tag text, attributes).

    The XML is scanned as text: the content.xml of a sheet with a million rows is far too big
    to build a tree from, and only a few tags are of interest here.
    """
    tags = []
    for match in re.finditer(pattern, xml):
        position, quote = match.end(), 0
        while quote or xml[position] != 0x3E:  # the tag ends at the > outside attribute values
            if not quote and xml[position] in (0x22, 0x27):  # " '
                quote = xml[position]
            elif quote == xml[position]:
                quote = 0
            position += 1
        end = position + 1
        tag = xml[match.start():end]
        attributes = {
            name: unescape(double if double is not None else single)
            for name, double, single in _ATTRIBUTE.findall(tag.decode("utf-8"))
        }
        tags.append((match.start(), end, tag, attributes))
    return tags


def _rewritten_tag(tag: bytes, attributes: dict[str, str]) -> bytes:
    """A start tag with its attributes replaced."""
    element = tag.split(None, 1)[0].rstrip(b"/>")
    body = "".join(f" {name}={quoteattr(value)}" for name, value in attributes.items())
    return element + body.encode("utf-8") + (b"/>" if tag.endswith(b"/>") else b">")


def _replace_tags(xml: bytes, tags, replace) -> bytes:
    """The XML with every start tag for which replace() returns a new one rewritten."""
    pieces, last = [], 0
    for position, (start, end, tag, attributes) in enumerate(tags):
        new_tag = replace(position, tag, attributes)
        if new_tag is not None and new_tag != tag:
            pieces += [xml[last:start], new_tag]
            last = end
    pieces.append(xml[last:])
    return b"".join(pieces)


class _OoxmlSheets:
    """Sheets of an OOXML workbook (XLSX): listed in xl/workbook.xml, hidden by their state."""

    member = "xl/workbook.xml"
    tag = rb"<sheet(?=[\s/>])"
    name = "name"

    def is_hidden(self, attributes: dict[str, str], xml: bytes) -> bool:
        return attributes.get("state", "visible") != "visible"

    def with_one_visible_sheet(self, xml: bytes, tags, keep: int) -> bytes:
        def hide(position, tag, attributes):
            return None if position == keep else _rewritten_tag(tag, {**attributes, "state": "hidden"})

        def activate(position, tag, attributes):
            return _rewritten_tag(tag, {**attributes, "activeTab": str(keep)})

        xml = _replace_tags(xml, tags, hide)
        # LibreOffice shows the active sheet again when it opens the copy: make the kept sheet active.
        views = _start_tags(xml, rb"<workbookView(?=[\s/>])")
        if views:
            return _replace_tags(xml, views, activate)
        return xml.replace(
            b"<sheets>", b'<bookViews><workbookView activeTab="%d"/></bookViews><sheets>' % keep, 1
        )


class _OdfSheets:
    """Sheets of an ODF spreadsheet (ODS): listed in content.xml, hidden by their table style."""

    member = "content.xml"
    tag = rb"<table:table(?=[\s/>])"
    name = "table:name"

    def is_hidden(self, attributes: dict[str, str], xml: bytes) -> bool:
        return attributes.get("table:style-name") in _hidden_table_styles(xml)

    def with_one_visible_sheet(self, xml: bytes, tags, keep: int) -> bytes:
        def hide(position, tag, attributes):
            if position == keep:
                return None
            return _rewritten_tag(tag, {**attributes, "table:style-name": _HIDDEN_STYLE.decode()})

        style = (
            b'<style:style style:name="' + _HIDDEN_STYLE + b'" style:family="table">'
            b'<style:table-properties table:display="false"/></style:style>'
        )
        xml = _replace_tags(xml, tags, hide)
        end = xml.find(b"</office:automatic-styles>")
        if end >= 0:
            return xml[:end] + style + xml[end:]
        end = xml.find(b"<office:body>")
        if end < 0:
            raise RuntimeError("В таблице не найдены стили листов")
        return xml[:end] + b"<office:automatic-styles>" + style + b"</office:automatic-styles>" + xml[end:]


def _hidden_table_styles(xml: bytes) -> set[str]:
    """Names of the table styles that hide their sheet."""
    styles = _start_tags(xml, rb"<style:style(?=[\s/>])")
    properties = _start_tags(xml, rb"<style:table-properties(?=[\s/>])")
    hidden = set()
    for _, end, tag, attributes in styles:
        if tag.endswith(b"/>") or attributes.get("style:family") != "table":
            continue
        closing = xml.find(b"</style:style>", end)
        for start, _, _, table_properties in properties:
            if end <= start < closing:
                if table_properties.get("table:display") == "false":
                    hidden.add(attributes.get("style:name"))
                break
    return hidden


_OOXML_SHEETS = _OoxmlSheets()
_ODF_SHEETS = _OdfSheets()
_ZIPPED_SHEETS = {
    ".xlsx": _OOXML_SHEETS, ".xlsm": _OOXML_SHEETS, ".xltx": _OOXML_SHEETS,
    ".ods": _ODF_SHEETS, ".ots": _ODF_SHEETS,
}


def _sheets(source: Path) -> list[tuple[str, bool]]:
    """The name and the visibility of every sheet of a zip-based spreadsheet, in order."""
    fmt = _ZIPPED_SHEETS[source.suffix.lower()]
    with zipfile.ZipFile(source) as archive:
        xml = archive.read(fmt.member)
    return [
        (attributes.get(fmt.name, ""), not fmt.is_hidden(attributes, xml))
        for _, _, _, attributes in _start_tags(xml, fmt.tag)
    ]


def _with_one_visible_sheet(xml: bytes, fmt, visible_index: int) -> bytes:
    """The workbook XML with every sheet hidden but one, counted among the sheets that are shown."""
    tags = _start_tags(xml, fmt.tag)
    shown = [position for position, (_, _, _, attributes) in enumerate(tags) if not fmt.is_hidden(attributes, xml)]
    return fmt.with_one_visible_sheet(xml, tags, shown[visible_index])


def open_workbook(path: str, work_dir: str) -> tuple[str, list[str]]:
    """The file to export the sheets of a spreadsheet from, and the names of its shown sheets.

    XLS and XLSB keep their sheets in a binary stream: LibreOffice first writes an XLSX copy of them.
    """
    source = Path(path)
    if source.suffix.lower() not in _ZIPPED_SHEETS:
        _run_libreoffice(source, Path(work_dir), "xlsx")
        source = Path(work_dir) / f"{source.stem}.xlsx"
        if not source.is_file():
            raise RuntimeError(f"Преобразование завершилось, но файл «{source.name}» отсутствует.")
    return str(source), [name for name, shown in _sheets(source) if shown]


def convert_sheet(path: str, index: int, work_dir: str) -> str:
    """PDF of one shown sheet of a zip-based spreadsheet.

    Every other sheet is hidden in a copy of the workbook, and LibreOffice leaves hidden
    sheets out of a PDF export.
    """
    source = Path(path)
    fmt = _ZIPPED_SHEETS[source.suffix.lower()]
    copy = Path(work_dir) / f"sheet-{index + 1}{source.suffix}"
    try:
        with zipfile.ZipFile(source) as original, zipfile.ZipFile(copy, "w") as hidden:
            for info in original.infolist():
                if info.filename == fmt.member:
                    hidden.writestr(info, _with_one_visible_sheet(original.read(info), fmt, index))
                elif not info.is_dir():
                    with original.open(info) as reader, hidden.open(info, "w") as writer:
                        shutil.copyfileobj(reader, writer)
        return convert_to_pdf(str(copy), work_dir)
    finally:
        copy.unlink(missing_ok=True)

def _format_zip_modified(date_time: tuple[int, ...]) -> str:
    try:
        return datetime(*date_time).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return ""


def _format_tar_modified(timestamp: float) -> str:
    try:
        return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
    except (OSError, OverflowError, TypeError, ValueError):
        return ""


def _list_zip(path: str) -> list[ArchiveEntry]:
    try:
        with zipfile.ZipFile(path, "r") as archive:
            return [
                ArchiveEntry(
                    name=info.filename,
                    size=info.file_size,
                    modified=_format_zip_modified(info.date_time),
                    is_directory=info.is_dir(),
                )
                for info in archive.infolist()
            ]
    except (OSError, EOFError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
        raise RuntimeError(f"Не удалось прочитать ZIP-архив «{path}»: {exc}") from exc


def _list_tar(path: str) -> list[ArchiveEntry]:
    try:
        with tarfile.open(path, mode="r:*") as archive:
            return [
                ArchiveEntry(
                    name=info.name,
                    size=info.size,
                    modified=_format_tar_modified(info.mtime),
                    is_directory=info.isdir(),
                )
                for info in archive.getmembers()
            ]
    except (OSError, EOFError, tarfile.TarError) as exc:
        raise RuntimeError(f"Не удалось прочитать TAR-архив «{path}»: {exc}") from exc


def _parse_7z_listing(output: str) -> list[ArchiveEntry]:
    entries: list[ArchiveEntry] = []
    fields: dict[str, str] = {}

    def append_entry() -> None:
        if "Path" not in fields:
            return
        try:
            size = int(fields["Size"]) if fields.get("Size") else None
        except ValueError:
            size = None
        attributes = fields.get("Attributes", "")
        entries.append(ArchiveEntry(
            name=fields["Path"],
            size=size,
            modified=fields.get("Modified", ""),
            is_directory=fields.get("Folder") == "+" or attributes[:1].lower() == "d",
        ))

    for line in output.splitlines():
        if not line.strip():
            append_entry()
            fields = {}
            continue
        key, separator, value = line.partition(" = ")
        if separator:
            fields[key] = value
    append_entry()
    return entries


def _list_7z(path: str) -> list[ArchiveEntry]:
    command = ["7z", "l", "-slt", "-ba", "--", path]
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=_ARCHIVE_TIMEOUT,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            "Не найдена программа «7z». Для просмотра 7z-архивов установите "
            "пакет Ubuntu: sudo apt install p7zip-full."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"Чтение 7z-архива «{path}» заняло больше {_ARCHIVE_TIMEOUT} секунд и было остановлено."
        ) from exc
    except OSError as exc:
        raise RuntimeError(f"Не удалось запустить чтение 7z-архива «{path}»: {exc}") from exc

    if result.returncode != 0:
        details = _process_output(result)
        message = f"Не удалось прочитать архив «{path}»."
        if Path(path).suffix.lower() == ".rar":
            message += "\nДля RAR нужен RAR-кодек 7z или программа unrar."
        if details:
            message += f"\n{details}"
        raise RuntimeError(message)
    return _parse_7z_listing(result.stdout)


def _list_unrar(path: str) -> list[ArchiveEntry]:
    try:
        result = subprocess.run(
            ["unrar", "lt", "-c-", "-cfg-", "-p-", "--", path],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=_ARCHIVE_TIMEOUT,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("Для RAR установите пакет p7zip-rar или unrar.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Чтение RAR-архива «{path}» превысило {_ARCHIVE_TIMEOUT} секунд.") from exc
    except OSError as exc:
        raise RuntimeError(f"Не удалось запустить unrar для «{path}»: {exc}") from exc
    if result.returncode != 0:
        details = _process_output(result)
        raise RuntimeError(f"Не удалось прочитать RAR-архив «{path}».\n{details}")

    entries = []
    current = None
    for line in result.stdout.splitlines():
        key, separator, value = line.strip().partition(": ")
        if not separator:
            continue
        if key == "Name":
            if current is not None:
                entries.append(ArchiveEntry(**current))
            current = {"name": value, "size": None, "modified": "", "is_directory": False}
        elif current is not None and key == "Type":
            current["is_directory"] = value == "Directory"
        elif current is not None and key == "Size":
            try:
                current["size"] = int(value)
            except ValueError:
                pass
        elif current is not None and key == "mtime":
            current["modified"] = value
    if current is not None:
        entries.append(ArchiveEntry(**current))
    return entries


def _list_rar(path: str) -> list[ArchiveEntry]:
    try:
        return _list_7z(path)
    except RuntimeError as error_7z:
        try:
            return _list_unrar(path)
        except RuntimeError as error_unrar:
            raise RuntimeError(f"{error_7z}\n{error_unrar}") from error_unrar


def list_archive(path: str) -> list[ArchiveEntry]:
    """List archive metadata without extracting any members."""
    name = Path(path).name.lower()
    suffix = Path(name).suffix
    if suffix == ".rar":
        return _list_rar(path)
    if suffix in _7Z_EXTENSIONS:
        return _list_7z(path)
    if suffix == ".zip":
        return _list_zip(path)
    if suffix in _TAR_EXTENSIONS or _is_compressed_tar(name):
        return _list_tar(path)
    raise RuntimeError(
        f"Неподдерживаемый формат архива «{path}». Поддерживаются ZIP, TAR, 7z, RAR, ISO и CAB."
    )
