import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import nemo_quick_preview as nqp
import nemo_quick_preview_formats as formats
from nemo_quick_preview import PreviewWindow


class ReadTextTest(unittest.TestCase):
    def write(self, content):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "file.txt"
        path.write_bytes(content)
        return str(path)

    def test_ordinary_text_is_kept_as_is(self):
        data = formats.read_text(self.write(b"first\r\nsecond line\n"))
        self.assertEqual(data.text, "first\r\nsecond line\n")
        self.assertEqual((data.truncated, data.lines_cut, data.highlight), (False, False, True))

    def test_oversized_file_is_truncated_to_one_mebibyte(self):
        data = formats.read_text(self.write(b"ab\n" * (formats.MAX_TEXT_BYTES // 2)))
        self.assertTrue(data.truncated)
        self.assertEqual(len(data.text.encode()), formats.MAX_TEXT_BYTES)

    def test_line_too_long_to_display_is_cut(self):
        cut, kept = formats.MAX_TEXT_LINE_CHARS, formats.MAX_TEXT_LINE_CHARS - 1
        data = formats.read_text(self.write(b"head\n" + b"x" * cut + b"tail\n" + b"y" * kept + b"\n"))
        self.assertEqual(data.text.split("\n"), ["head", "x" * cut, "y" * kept, ""])
        self.assertTrue(data.lines_cut)
        self.assertFalse(data.highlight)

    def test_highlighting_is_off_for_lines_longer_than_the_engine_handles(self):
        long_line = b"z" * (formats.MAX_HIGHLIGHT_LINE_CHARS + 1)
        data = formats.read_text(self.write(b"short\n" + long_line + b"\n"))
        self.assertEqual(data.text, "short\n" + long_line.decode() + "\n")
        self.assertEqual((data.lines_cut, data.highlight), (False, False))


class FakeWindow:
    """Just enough of PreviewWindow for the page cache, with the page rendering stubbed out."""

    preview_generation = 1
    zoom = 1.0
    pdf_text_document = None
    pdf_text_document_key = None
    pdf_render_lock = threading.RLock()
    preview_is_stale = PreviewWindow.preview_is_stale
    close_pdf_document = PreviewWindow.close_pdf_document
    pdf_page_renderer = PreviewWindow.pdf_page_renderer
    prune_pdf_page_cache = PreviewWindow.prune_pdf_page_cache
    cache_pdf_page = PreviewWindow.cache_pdf_page

    def render_pdf_page_file(self, path, temp_dir, page_index, renderer=None, font_scale=1.0):
        with self.pdf_render_lock:
            (Path(temp_dir) / f"page-{page_index + 1}-font-{font_scale:.3f}.png").write_bytes(b"")
            return self.prune_pdf_page_cache(temp_dir, page_index)


class PageCacheTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = Path(directory.name)

    def cached(self):
        return sorted(item.name for item in self.cache.iterdir())

    def test_only_pages_around_the_rendered_one_stay_cached(self):
        for name in ("page-5-font-1.000.png", "page-30-font-1.000.png", "page-47.pdf",
                     "page-47-font-2.000.png", "page-48-font-1.000.png", "document.pdf", "page-x.png"):
            (self.cache / name).write_bytes(b"")
        PreviewWindow.prune_pdf_page_cache(None, self.cache, 31)
        # pages 16..48 are within the margin of page 31; foreign files are never touched
        self.assertEqual(self.cached(), ["document.pdf", "page-30-font-1.000.png", "page-47-font-2.000.png",
                                         "page-47.pdf", "page-48-font-1.000.png", "page-x.png"])

    def test_rendering_keeps_the_cache_window_bounded(self):
        window = FakeWindow()
        for page_index in (400, 399, 100):
            window.render_pdf_page_file("unused.pdf", self.cache, page_index)
        self.assertEqual(self.cached(), ["page-101-font-1.000.png"])


def make_pdf(path):
    import pymupdf

    document = pymupdf.open()
    for number in range(3):
        page = document.new_page()
        page.insert_text((72, 100), f"page {number}")
    document.save(path)
    document.close()


def make_epub(path):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                       '<rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/>'
                       "</rootfiles></container>")
        archive.writestr("book.opf", '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="i">'
                       '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>t</dc:title>'
                       '<dc:identifier id="i">i</dc:identifier></metadata><manifest>'
                       '<item id="c" href="c.xhtml" media-type="application/xhtml+xml"/></manifest>'
                       '<spine><itemref idref="c"/></spine></package>')
        archive.writestr("c.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>t</title></head>'
                       "<body><p>Hello</p></body></html>")


class SharedDocumentTest(unittest.TestCase):
    def setUp(self):
        if formats.pymupdf is None:
            self.skipTest("PyMuPDF is not installed")
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.pdf = str(self.directory / "document.pdf")
        self.epub = str(self.directory / "book.epub")
        make_pdf(self.pdf)
        make_epub(self.epub)
        self.window = FakeWindow()
        self.addCleanup(self.window.close_pdf_document)

    def test_fixed_layout_document_is_opened_once_for_every_zoom(self):
        first = self.window.pdf_page_renderer(self.pdf, 1.0)
        first.render_page(0, self.directory / "page.png", 200)
        self.assertIs(self.window.pdf_page_renderer(self.pdf, 2.0), first)
        self.assertTrue((self.directory / "page.png").exists())

    def test_reflowable_document_is_reopened_for_a_new_font_size(self):
        first = self.window.pdf_page_renderer(self.epub, 1.0)
        larger = self.window.pdf_page_renderer(self.epub, 1.5)
        self.assertIsNot(larger, first)
        self.assertTrue(first.document.is_closed)
        self.assertIs(self.window.pdf_page_renderer(self.epub, 1.5), larger)

    def test_worker_drops_the_job_when_the_preview_changed(self):
        self.window.pdf_page_renderer(self.pdf, 1.0)
        self.window.preview_generation += 1
        self.assertIsNone(self.window.cache_pdf_page(1, self.pdf, self.directory, 0))
        self.assertEqual(list(self.directory.glob("page-*.png")), [])


class FakePixbuf:
    def get_width(self):
        return 1000

    def get_height(self):
        return 1400


class FakeStrip:
    """A continuous strip whose pages are 1000 px tall with a 10 px gap; rendering is instant."""

    draw_continuous = PreviewWindow.draw_continuous
    prefetch_continuous_pages = PreviewWindow.prefetch_continuous_pages
    finish_continuous_prefetch = PreviewWindow.finish_continuous_prefetch
    preview_is_stale = PreviewWindow.preview_is_stale

    def __init__(self, page_count, held):
        self.pdf_page_count = page_count
        self.pdf_path = "doc.pdf"
        self.pdf_temp_dir = SimpleNamespace(name="unused")
        self.preview_generation = 1
        self.continuous_layout = [(index * 1010.0, 700.0, 1000.0) for index in range(page_count)]
        self.continuous_pixbufs = dict(held)
        self.continuous_keep = ()
        self.continuous_prefetching = set()
        self.continuous_offset_x = 0.0
        self.pdf_selection = None
        self.pdf_drawing_area = mock.Mock()
        self.widget = SimpleNamespace(get_allocation=lambda: SimpleNamespace(width=720, height=1500))

    def build_continuous_layout(self, widget):
        pass

    def continuous_page_pixbuf(self, page_index):
        return self.continuous_pixbufs.setdefault(page_index, FakePixbuf())

    def draw(self):
        with mock.patch.object(nqp.Gdk, "cairo_set_source_pixbuf"), mock.patch.object(nqp.threading, "Thread"):
            PreviewWindow.draw_continuous(self, self.widget, mock.Mock())


class ContinuousStripTest(unittest.TestCase):
    def test_memory_holds_the_viewport_and_a_few_pages_around_it(self):
        held = {index: FakePixbuf() for index in range(10000)}
        for index in (4998, 4999, 5003):
            del held[index]
        strip = FakeStrip(page_count=10000, held=held)
        strip.continuous_offset_y = 5000 * 1010.0 + 100.0   # pages 5000 and 5001 are in view

        strip.draw()

        self.assertEqual(sorted(strip.continuous_pixbufs), [5000, 5001, 5002])
        self.assertEqual(strip.continuous_keep, range(4998, 5004))
        # the missing pages of the window are requested from the background worker
        self.assertEqual(strip.continuous_prefetching, {4998, 4999, 5003})

    def test_window_is_clipped_to_the_document(self):
        strip = FakeStrip(page_count=10, held={index: FakePixbuf() for index in range(10)})
        strip.continuous_offset_y = 0.0
        strip.draw()
        self.assertEqual((sorted(strip.continuous_pixbufs), strip.continuous_keep), ([0, 1, 2, 3], range(0, 4)))
        strip.continuous_offset_y = 9 * 1010.0 + 100.0
        strip.draw()
        # only the page in view was rendered again; the window stops at the last page
        self.assertEqual((sorted(strip.continuous_pixbufs), strip.continuous_keep), ([9], range(7, 10)))

    def test_prefetched_pages_land_in_memory_only_inside_the_window(self):
        strip = FakeStrip(page_count=100, held={4: "shown"})
        strip.continuous_keep = range(3, 9)
        strip.continuous_prefetching = {3, 5, 900}
        with mock.patch.object(nqp.GdkPixbuf.Pixbuf, "new_from_file", side_effect=lambda name: name):
            PreviewWindow.finish_continuous_prefetch(
                strip, strip.preview_generation, [3, 5, 900], {3: "p3", 5: "p5", 900: "p900"})
        self.assertEqual(strip.continuous_pixbufs, {4: "shown", 3: "p3", 5: "p5"})
        self.assertEqual(strip.continuous_prefetching, set())
        strip.pdf_drawing_area.queue_draw.assert_called_once()

    def test_late_answer_of_an_abandoned_preview_is_ignored(self):
        strip = FakeStrip(page_count=100, held={4: "shown"})
        strip.continuous_keep = range(3, 9)
        strip.continuous_prefetching = {5}
        PreviewWindow.finish_continuous_prefetch(strip, strip.preview_generation - 1, [5], {5: "p5"})
        self.assertEqual((strip.continuous_pixbufs, strip.continuous_prefetching), ({4: "shown"}, {5}))
        strip.pdf_drawing_area.queue_draw.assert_not_called()


class ConversionTest(unittest.TestCase):
    def convert(self, command):
        return formats._run_conversion(command, Path("source.bin"), "some-package")

    def test_output_and_failure_details_are_reported(self):
        result = self.convert(["sh", "-c", "echo made; exit 0"])
        self.assertEqual(result.stdout.strip(), "made")
        with self.assertRaises(RuntimeError) as caught:
            self.convert(["sh", "-c", "echo broken >&2; exit 3"])
        self.assertIn("broken", str(caught.exception))
        self.assertEqual(formats._conversions, set())

    def start_sleeper(self):
        errors = []

        def work():
            try:
                self.convert(["sh", "-c", "sleep 30 & sleep 30"])
            except Exception as error:  # noqa: BLE001
                errors.append(error)

        worker = threading.Thread(target=work)
        worker.start()
        deadline = time.monotonic() + 5
        while not formats._conversions and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(formats._conversions), 1)
        return worker, errors, next(iter(formats._conversions)).pid

    @staticmethod
    def assert_group_gone(group):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.killpg(group, 0)
            except ProcessLookupError:
                return
            time.sleep(0.01)
        raise AssertionError("conversion processes are still running")

    def test_cancel_stops_a_running_conversion_with_its_children(self):
        worker, errors, group = self.start_sleeper()
        formats.cancel_conversions()
        worker.join(5)
        self.assertEqual((worker.is_alive(), len(errors), formats._conversions), (False, 1, set()))
        self.assertIsInstance(errors[0], formats.ConversionStopped)
        self.assert_group_gone(group)

    def test_conversion_hitting_the_timeout_is_stopped(self):
        with mock.patch.object(formats, "_CONVERSION_TIMEOUT", 0.3):
            start = time.monotonic()
            with self.assertRaises(formats.ConversionTimeout):
                self.convert(["sleep", "30"])
        self.assertLess(time.monotonic() - start, 5)
        self.assertEqual(formats._conversions, set())


class SpreadsheetExportTest(unittest.TestCase):
    def convert(self, name, limited_export_fails=None):
        """Run convert_to_pdf with LibreOffice stubbed; returns every export filter it asked for."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        source = Path(directory.name) / name
        source.write_bytes(b"document")
        attempts = []

        def fake(command, source, package):
            target = command[command.index("--convert-to") + 1]
            attempts.append(target)
            if "PageRange" in target and limited_export_fails:
                raise limited_export_fails("LibreOffice refused")
            source.with_suffix(".pdf").write_bytes(b"%PDF")
            return subprocess.CompletedProcess(command, 0, "", "")

        with mock.patch.object(formats, "_run_conversion", fake):
            formats.convert_to_pdf(str(source), directory.name)
        return attempts

    def test_spreadsheet_exports_the_leading_pages_only(self):
        self.assertEqual(self.convert("book.xlsx"), [
            'pdf:calc_pdf_Export:{"PageRange": {"type": "string", "value": "1-200"}}',
        ])

    def test_documents_are_exported_whole(self):
        self.assertEqual(self.convert("report.docx"), ["pdf"])
        self.assertEqual(formats.spreadsheet_page_limit("report.docx"), None)
        self.assertEqual(formats.spreadsheet_page_limit("BOOK.XLSX"), formats.SPREADSHEET_PAGE_LIMIT)

    def test_sibling_office_formats_take_the_same_road(self):
        for name in ("book.xlsm", "book.xlsb", "deck.ppsx", "slides.potx", "letter.dotx", "sheet.ots",
                     "deck.otp", "letter.ott", "drawing.vsdx"):
            self.assertEqual(formats.format_kind(name, ""), "office", name)
        self.assertEqual(formats.format_kind("x", "application/vnd.ms-excel.sheet.macroEnabled.12"), "office")
        self.assertEqual(formats.spreadsheet_page_limit("book.xlsm"), formats.SPREADSHEET_PAGE_LIMIT)
        self.assertEqual(formats.spreadsheet_page_limit("deck.ppsx"), None)

    def test_old_libreoffice_falls_back_to_a_whole_export(self):
        attempts = self.convert("book.ods", RuntimeError)
        self.assertEqual((len(attempts), attempts[1]), (2, "pdf"))
        self.assertIn("PageRange", attempts[0])

    def test_slow_limited_export_is_not_retried_as_a_whole_document(self):
        with self.assertRaises(formats.ConversionTimeout):
            self.convert("book.xls", formats.ConversionTimeout)

    def test_cancelled_limited_export_is_not_retried_as_a_whole_document(self):
        with self.assertRaises(formats.ConversionStopped):
            self.convert("book.xlsx", formats.ConversionStopped)


if __name__ == "__main__":
    unittest.main()
