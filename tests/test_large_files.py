import contextlib
import io
import math
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import zipfile
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import nemo_quick_preview as nqp
import nemo_quick_preview_formats as formats
from nemo_quick_preview import PreviewWindow
from gi.repository import Gdk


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
    def convert(self, name, limited_export_fails=None, single_page=False):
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
            formats.convert_to_pdf(str(source), directory.name, single_page=single_page)
        return attempts

    def test_spreadsheet_exports_the_leading_pages_only(self):
        self.assertEqual(self.convert("book.xlsx"), [
            'pdf:calc_pdf_Export:{"PageRange": {"type": "string", "value": "1-200"}}',
        ])

    def test_sheet_is_exported_as_a_single_page(self):
        self.assertEqual(self.convert("book.xlsx", single_page=True), [
            'pdf:calc_pdf_Export:{"SinglePageSheets": {"type": "boolean", "value": true}}',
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


class SheetExportTest(unittest.TestCase):
    XLSX_HEAD = (b'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                 b'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">')
    XLSX_VIEWS = b'<bookViews><workbookView xWindow="240" activeTab="0"/></bookViews>'
    XLSX_SHEETS = (b'<sheet name="One" sheetId="1" r:id="rId1"/>'
                   b'<sheet name="A &amp; B" sheetId="2" state="hidden" r:id="rId2"/>'
                   b'<sheet name="Two &quot;q&quot;" sheetId="3" state="visible" r:id="rId3"/>'
                   b'<sheet name="X" sheetId="4" state="veryHidden" r:id="rId4"/>')
    XLSX_NAMES = (b'<definedNames><definedName name="_xlnm.Print_Area" localSheetId="0">One!$A$1:$C$9</definedName>'
                  b'<definedName name="Total">Two!$A$1</definedName></definedNames>')
    XLSX_RELS = (b'<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                 b'<Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/>'
                 b'<Relationship Id="rId3" Target="worksheets/sheet3.xml"/>'
                 b'<Relationship Id="rId4" Target="worksheets/sheet4.xml"/></Relationships>')
    ONE = (b'<worksheet><dimension ref="A1:C9"/><sheetViews><sheetView zoomScale="85"><pane ySplit="2" '
           b'topLeftCell="A3" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><sheetData>'
           b'<row r="1"><c r="A1" t="inlineStr"><is><t>head</t></is></c></row>'
           b'<row r="2" spans="1:3"><c r="A2"><v>1</v></c><c r="C2"><v>2</v></c></row>'
           b'<row r="5"><c r="B5"><v>3</v></c></row>'
           b'<row r="6" spans="1:3"><c r="C6" s="1"/></row><row r="7"><c r="A7" s="1"/></row></sheetData>'
           b'<autoFilter ref="A1:C9"/><conditionalFormatting sqref="A3:C9 A12:A12"/>'
           b'<dataValidations count="1"><dataValidation sqref="D2:D9"/></dataValidations>'
           b'<mergeCells><mergeCell ref="A8:C9"/></mergeCells></worksheet>')
    TWO = (b'<worksheet><dimension ref="A1:B1048576"/><sheetViews><sheetView zoomScale="100"/></sheetViews>'
           b'<sheetData><row r="1"><c r="A1"><v>1</v></c></row><row r="3"><c r="B3"><v>2</v></c></row>'
           b'<row r="1048576"><c r="G1048576" t="s"><v>7</v></c></row></sheetData></worksheet>')
    HIDDEN_WITH_PANE = (b'<worksheet><sheetViews><sheetView><pane xSplit="1" ySplit="1" state="frozen"/>'
                        b'</sheetView></sheetViews></worksheet>')
    ODF_STYLES = (b'<office:automatic-styles>'
                  b'<style:style style:name="co1" style:family="table-column">'
                  b'<style:table-column-properties style:column-width="1.1575in"/></style:style>'
                  b'<style:style style:name="co2" style:family="table-column">'
                  b'<style:table-column-properties style:column-width="2.54cm"/></style:style>'
                  b'<style:style style:name="ro1" style:family="table-row">'
                  b'<style:table-row-properties style:row-height="0.2189in"/></style:style>'
                  b'<style:style style:name="ro2" style:family="table-row">'
                  b'<style:table-row-properties style:row-height="10mm"/></style:style>'
                  b'<style:style style:name="ro3" style:family="table-row">'
                  b'<style:table-row-properties style:row-height="0.2in" table:visibility="collapse"/></style:style>'
                  b'</office:automatic-styles>')
    ODF_BODY = (b'<office:body><office:spreadsheet>'
                b'<table:table table:name="Other"><table:table-column table:style-name="co2"/>'
                b'<table:table-row table:style-name="ro1"/></table:table>'
                b'<table:table table:name="One &amp; more"><table:table-column table:style-name="co1"/>'
                b'<table:table-column table:style-name="co2" table:number-columns-repeated="2" '
                b'table:visibility="collapse"/><table:table-column table:style-name="co2"/>'
                b'<table:table-row table:style-name="ro1"/>'
                b'<table:table-row table:style-name="ro2" table:number-rows-repeated="3"/>'
                b'<table:table-row table:style-name="ro3"/></table:table>'
                b'</office:spreadsheet></office:body>')

    ODF_SETTINGS = (b'<office:settings><config:config-item-set config:name="ooo:view-settings">'
                    b'<config:config-item-map-indexed config:name="Views"><config:config-item-map-entry>'
                    b'<config:config-item-map-named config:name="Tables">'
                    b'<config:config-item-map-entry config:name="One &amp; more">'
                    b'<config:config-item config:name="CursorPositionX" config:type="int">0</config:config-item>'
                    b'<config:config-item config:name="HorizontalSplitMode" config:type="short">2</config:config-item>'
                    b'<config:config-item config:name="VerticalSplitMode" config:type="short">0</config:config-item>'
                    b'<config:config-item config:name="HorizontalSplitPosition" config:type="int">2</config:config-item>'
                    b'<config:config-item config:name="VerticalSplitPosition" config:type="int">7</config:config-item>'
                    b'</config:config-item-map-entry>'
                    b'<config:config-item-map-entry config:name="Two">'
                    b'<config:config-item config:name="VerticalSplitMode" config:type="short">2</config:config-item>'
                    b'<config:config-item config:name="VerticalSplitPosition" config:type="int">3</config:config-item>'
                    b'<config:config-item config:name="HorizontalSplitMode" config:type="short">1</config:config-item>'
                    b'<config:config-item config:name="HorizontalSplitPosition" config:type="int">1234</config:config-item>'
                    b'</config:config-item-map-entry>'
                    b'<config:config-item-map-entry config:name="Other">'
                    b'<config:config-item config:name="VerticalSplitMode" config:type="short">0</config:config-item>'
                    b'<config:config-item config:name="HorizontalSplitMode" config:type="short">0</config:config-item>'
                    b'</config:config-item-map-entry>'
                    b'</config:config-item-map-named></config:config-item-map-entry>'
                    b'</config:config-item-map-indexed></config:config-item-set></office:settings>')


    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def xlsx(self, views=XLSX_VIEWS):
        path = self.directory / "book.xlsx"
        workbook = self.XLSX_HEAD + views + b"<sheets>" + self.XLSX_SHEETS + b"</sheets>" + self.XLSX_NAMES + b"</workbook>"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("xl/workbook.xml", workbook)
            archive.writestr("xl/_rels/workbook.xml.rels", self.XLSX_RELS)
            for number, sheet in enumerate((self.ONE, b"<worksheet/>", self.TWO, self.HIDDEN_WITH_PANE), 1):
                archive.writestr(f"xl/worksheets/sheet{number}.xml", sheet)
        return path

    def ods(self, path, settings=b""):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("content.xml", b"<office:document-content>" + self.ODF_STYLES + self.ODF_BODY + b"</office:document-content>")
            if settings:
                archive.writestr("settings.xml", settings)

    def export(self, source, index, pages=False):
        """Convert a sheet with LibreOffice stubbed out: every member of the copy it made, and
        whether it asked for a single page."""
        seen = {}

        def fake(copy, work_dir, single_page=False):
            seen["single_page"] = single_page
            with zipfile.ZipFile(copy) as archive:
                seen.update({name: archive.read(name) for name in archive.namelist()})
            return str(Path(work_dir) / "sheet.pdf")

        original = Path(source).read_bytes()
        with mock.patch.object(formats, "convert_to_pdf", fake):
            convert = formats.convert_sheet_pages if pages else formats.convert_sheet
            convert(str(source), index, str(self.directory))
        self.assertEqual(Path(source).read_bytes(), original)  # the user's file is never touched
        self.assertEqual([path.name for path in self.directory.iterdir()], [Path(source).name])
        return seen

    def test_workbook_lists_its_shown_sheets_in_order(self):
        source, names = formats.open_workbook(str(self.xlsx()), str(self.directory))
        self.assertEqual((Path(source).name, names), ("book.xlsx", ["One", 'Two "q"']))

    def test_legacy_and_odf_workbooks_are_read_from_an_xlsx_copy(self):
        copy = self.xlsx().read_bytes()
        for name in ("book.xls", "book.ods"):
            legacy = self.directory / name
            legacy.write_bytes(b"binary")

            def fake(source, output_directory, target):
                self.assertEqual(target, "xlsx")
                (output_directory / "book.xlsx").write_bytes(copy)
                return subprocess.CompletedProcess([], 0, "", "")

            with mock.patch.object(formats, "_run_libreoffice", fake):
                source, names = formats.open_workbook(str(legacy), str(self.directory))
            self.assertEqual((Path(source).name, names), ("book.xlsx", ["One", 'Two "q"']), name)

    def test_legacy_workbook_without_a_copy_is_reported(self):
        legacy = self.directory / "book.ods"
        legacy.write_bytes(b"binary")
        with mock.patch.object(formats, "_run_libreoffice", lambda *args: None):
            with self.assertRaisesRegex(RuntimeError, "book.xlsx"):
                formats.open_workbook(str(legacy), str(self.directory))

    def test_sheet_tells_its_data_and_frozen_rows(self):
        path = str(self.xlsx())
        one = formats.sheet_info(path, 0)
        self.assertEqual(
            (one.rows, one.columns, one.frozen_rows, one.frozen_columns, one.zoom), (5, 3, 2, 0, 0.85)
        )
        self.assertTrue(one.fits)
        # A stray cell at the bottom of the workbook is not data, and a hidden sheet is not listed.
        two = formats.sheet_info(path, 1)
        self.assertEqual((two.rows, two.columns, two.frozen_rows, two.zoom), (3, 2, 0, 1.0))
        self.assertIsNone(formats.sheet_info(path, 5))
        broken = self.directory / "broken.xlsx"
        broken.write_bytes(b"not a zip")
        self.assertIsNone(formats.sheet_info(str(broken), 0))
        self.assertEqual(formats.frozen_panes(path), {"One": (0, 2)})

    def test_sheet_without_a_dimension_is_measured_from_its_cells(self):
        # A sheet written in a stream (openpyxl in write-only mode) carries no dimension.
        path = self.directory / "streamed.xlsx"
        with zipfile.ZipFile(self.xlsx()) as archive, zipfile.ZipFile(path, "w") as out:
            for info in archive.infolist():
                content = archive.read(info.filename)
                if info.filename == "xl/worksheets/sheet1.xml":
                    content = formats._DIMENSION.sub(b"", content)
                out.writestr(info, content)
        info = formats.sheet_info(str(path), 0)
        self.assertEqual((info.rows, info.columns), (5, 3))  # the styled empty cells C6 and A7 add nothing
        self.assertTrue(info.fits)

    def test_sheet_too_large_for_one_page_keeps_its_print_pages(self):
        path = self.xlsx()
        rows = b"".join(
            f'<row r="{number}"><c r="A{number}"><v>{number}</v></c></row>'.encode()
            for number in range(1, 4001)
        )
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("xl/workbook.xml", self.XLSX_HEAD + b"<sheets>" + self.XLSX_SHEETS + b"</sheets></workbook>")
            archive.writestr("xl/_rels/workbook.xml.rels", self.XLSX_RELS)
            archive.writestr("xl/worksheets/sheet1.xml", b'<worksheet><dimension ref="A1:AZ4000"/><sheetData>' + rows + b"</sheetData></worksheet>")
        info = formats.sheet_info(str(path), 0)
        self.assertEqual((info.rows, info.columns), (4000, 52))
        self.assertFalse(info.fits)

    def test_continuous_sheet_copy_holds_the_sheet_alone_and_ends_at_its_data(self):
        copy = self.export(self.xlsx(), 0)
        self.assertTrue(copy["single_page"])
        workbook = copy["xl/workbook.xml"]
        tags = formats._start_tags(workbook, formats._SHEET_TAG)
        self.assertEqual([attributes["name"] for _, _, _, attributes in tags], ["One"])
        self.assertNotIn(b"Print_Area", workbook)  # a print area would have only part of the sheet printed
        self.assertIn(b'<definedName name="Total">Two!$A$1</definedName>', workbook)
        sheet = copy["xl/worksheets/sheet1.xml"]
        self.assertIn(b'<row r="5"><c r="B5"><v>3</v></c></row></sheetData>', sheet)  # the styled empty rows are gone
        self.assertIn(b'<dimension ref="A1:C5"/>', sheet)
        self.assertIn(b'<autoFilter ref="A1:C5"/>', sheet)
        self.assertIn(b'<conditionalFormatting sqref="A3:C5"/>', sheet)  # what lies beyond the data is dropped
        self.assertIn(b'<dataValidation sqref=""/>', sheet)
        self.assertIn(b'<mergeCell ref="A8:C9"/>', sheet)  # merged cells make LibreOffice print no more
        self.assertEqual(copy["[Content_Types].xml"], b"<Types/>")

    def test_stray_cell_at_the_bottom_does_not_stretch_the_sheet(self):
        sheet = self.export(self.xlsx(), 1)["xl/worksheets/sheet3.xml"]
        self.assertIn(b'<row r="3"><c r="B3"><v>2</v></c></row></sheetData>', sheet)
        self.assertIn(b'<dimension ref="A1:B3"/>', sheet)
        self.assertNotIn(b"1048576", sheet)

    def test_print_pages_copy_hides_the_other_sheets(self):
        copy = self.export(self.xlsx(), 0, pages=True)
        self.assertFalse(copy["single_page"])
        tags = formats._start_tags(copy["xl/workbook.xml"], formats._SHEET_TAG)
        self.assertEqual([attributes.get("state", "visible") for _, _, _, attributes in tags],
                         ["visible", "hidden", "hidden", "hidden"])
        # LibreOffice shows the active sheet again when it opens the copy: the exported sheet is active.
        self.assertIn(b'activeTab="0"', copy["xl/workbook.xml"])
        self.assertEqual(copy["xl/worksheets/sheet1.xml"], self.ONE)

    def test_print_pages_copy_without_a_view_gets_the_exported_sheet_active(self):
        copy = self.export(self.xlsx(views=b""), 0, pages=True)
        self.assertIn(b'<bookViews><workbookView activeTab="0"/></bookViews><sheets>', copy["xl/workbook.xml"])

    def test_frozen_areas_are_measured_by_libreoffice(self):
        def fake(source, output_directory, target):
            self.assertEqual(target, "ods")
            self.assertEqual(Path(source).suffix, ".xlsx")  # the copy LibreOffice saved, not the user's file
            self.ods(output_directory / "book.ods")
            return subprocess.CompletedProcess([], 0, "", "")

        panes = {"One & more": (2, 3), "Missing": (1, 1)}
        with mock.patch.object(formats, "_run_libreoffice", fake):
            sizes = formats.frozen_sizes("book.xls", str(self.xlsx()), str(self.directory), panes)
        width, height = sizes["One & more"]
        self.assertAlmostEqual(width, 1.1575 * 72, places=2)  # the collapsed column counts for nothing
        self.assertAlmostEqual(height, 0.2189 * 72 + 2 * 10 * 72 / 25.4, places=2)  # two of the three equal rows
        self.assertNotIn("Missing", sizes)

    def test_odf_workbook_is_measured_as_it_is(self):
        path = self.directory / "book.ods"
        self.ods(path)
        with mock.patch.object(formats, "_run_libreoffice", mock.Mock(side_effect=AssertionError("converted"))):
            sizes = formats.frozen_sizes(str(path), "copy.xlsx", str(self.directory), {"One & more": (9, 9)})
        width, height = sizes["One & more"]
        self.assertAlmostEqual(width, 1.1575 * 72 + 2.54 * 72 / 2.54, places=2)
        self.assertAlmostEqual(height, 0.2189 * 72 + 3 * 10 * 72 / 25.4, places=2)  # the collapsed row adds nothing

    def test_frozen_areas_of_an_odf_workbook_come_from_its_view_settings(self):
        path = self.directory / "book.ods"
        self.ods(path, self.ODF_SETTINGS)
        # Only a frozen split counts, not a split into independently scrolling parts.
        self.assertEqual(formats.frozen_panes(str(path)), {"One & more": (2, 0), "Two": (0, 3)})

    def test_frozen_areas_of_an_xls_workbook_come_from_its_records(self):
        def record(number, data):
            return struct.pack("<HH", number, len(data)) + data

        def sheet(flags, pane):
            stream = record(0x0809, struct.pack("<HH", 0x0600, 0x0010)) + record(0x023E, flags)
            if pane is not None:
                stream += record(0x0041, struct.pack("<HHHHB", *pane, 0))
            return stream + record(0x000A, b"")

        pane = (2, 1, 1, 2)  # 2 columns and 1 row frozen, the rest of the sheet starting at C2
        sheets = [sheet(b"\xbe\x03", pane), sheet(b"\xb6\x00", pane), sheet(b"\xb6\x00", None)]
        listing = ((0, b"Data"), (1, b"Gone"), (0, b"Plain"))  # the flags of a sheet that is hidden

        def workbook(positions):
            bounds = b"".join(
                record(0x0085, struct.pack("<IH", position, hidden) + bytes([len(name), 0]) + name)
                for position, (hidden, name) in zip(positions, listing)
            )
            return record(0x0809, struct.pack("<HH", 0x0600, 0x0005)) + bounds + b"".join(sheets)

        listing_size = len(workbook([0, 0, 0])) - sum(map(len, sheets))  # the sheets follow the listing of them
        positions = [listing_size, listing_size + len(sheets[0]), listing_size + len(sheets[0]) + len(sheets[1])]
        self.assertEqual(formats._xls_panes(workbook(positions)), {"Data": (2, 1)})
        self.assertEqual(formats._xls_panes(b""), {})
        self.assertEqual(formats.frozen_panes(str(self.directory / "broken.xls")), {})
        self.assertEqual(formats.frozen_panes(str(self.directory / "book.xlsb")), {})  # no reader, and no error either


@unittest.skipIf(formats.pymupdf is None, "MuPDF is not installed")
class SheetRendererTest(unittest.TestCase):
    def test_parts_of_the_sheet_page_are_rendered_and_its_words_listed_in_reading_order(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "sheet.pdf"
        document = formats.pymupdf.open()
        page = document.new_page(width=200, height=100)
        page.insert_text((10, 20), "second row")
        page.insert_text((10, 90), "first")
        document.save(str(path))
        document.close()
        renderer = formats.SheetRenderer(str(path))
        self.addCleanup(renderer.close)
        self.assertEqual((renderer.page_count, round(renderer.width), round(renderer.height)), (1, 200, 100))
        self.assertEqual([word[4] for word in renderer.words], ["second", "row", "first"])
        self.assertEqual(renderer.tops, sorted(renderer.tops))
        samples, width, height = renderer.render(0, 0, 100, 50, 2)
        self.assertEqual((width, height, len(samples)), (200, 100, 200 * 100 * 3))
        self.assertEqual(samples[:3], b"\xff\xff\xff")  # paper is white where nothing is drawn

    def test_sheet_made_of_print_pages_is_not_shown_as_one_table(self):
        # LibreOffice older than 7.4 exports a sheet as print pages even when asked for one page.
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "sheet.pdf"
        document = formats.pymupdf.open()
        for _ in range(3):
            document.new_page(width=200, height=100)
        document.save(str(path))
        document.close()
        viewer = SimpleNamespace(finish_sheet_table=mock.Mock())
        workbook = SimpleNamespace(pdfs={0: nqp.SheetDocument(str(path))}, names=["Data"])
        handed = []
        with mock.patch.object(nqp.GLib, "idle_add", lambda function, *args: handed.append((function, args))):
            nqp.PreviewWindow.load_sheet_table_worker(viewer, workbook, 0, None, 1)
        self.assertEqual(handed, [(viewer.finish_sheet_table, (workbook, 0, None, 1, False, None))])


class FakeSheet:
    width, height = 800.0, 2000.0
    words = [  # x0, y0, x1, y1, word, block, line: LibreOffice writes every cell as a block of its own
        (5.0, 100.0, 30.0, 112.0, "Date", 1, 0), (60.0, 100.0, 95.0, 112.0, "Amount", 2, 0),
        (5.0, 130.0, 30.0, 142.0, "01", 3, 0), (40.0, 130.0, 60.0, 142.0, "02", 3, 0),
        (80.0, 130.0, 99.0, 142.0, "10", 4, 0), (5.0, 1000.0, 30.0, 1012.0, "far", 5, 0),
    ]
    tops = [100.0, 100.0, 130.0, 130.0, 130.0, 1000.0]


class SheetViewTest(unittest.TestCase):
    def view(self, frozen=(0.0, 128.0), width=1400, height=800, scale=1):
        view = nqp.SheetView(FakeSheet(), *frozen)
        view.configure(width, height, scale)
        return view

    @staticmethod
    def placed(view, x0, y0, x1, y1):
        name, box = view.place(x0, y0, x1, y1)
        return name, None if box is None else tuple(round(value, 2) for value in box)

    def test_frozen_rows_stay_while_the_sheet_scrolls_under_them(self):
        view = self.view()
        body, head, side, corner = view.regions()
        self.assertEqual(head, (0, 0, 1400, 171, 0, 0))  # 128 points are 171 pixels at 96 dpi
        self.assertEqual(body, (0, 171, 1400, 629, 0, 171))  # the sheet starts under the frozen rows
        self.assertEqual((side, corner), ((0, 171, 0, 629, 0, 171), (0, 0, 0, 171, 0, 0)))
        self.assertTrue(view.scroll(0, 500, 1400, 800, 1))
        body, head, _, _ = view.regions()
        self.assertEqual(head, (0, 0, 1400, 171, 0, 0))
        self.assertEqual(body[4:], (0, 671))

    def test_frozen_columns_stay_at_the_left(self):
        view = self.view(frozen=(100.0, 128.0), width=800)
        view.scroll(150, 500, 800, 800, 1)
        body, head, side, corner = view.regions()
        self.assertEqual(corner, (0, 0, 133, 171, 0, 0))
        self.assertEqual(side[4:], (0, 671))
        self.assertEqual(head, (133, 0, 667, 171, 283, 0))
        self.assertEqual(body[4:], (283, 671))

    def test_scrolling_stops_at_the_frozen_area_and_the_edges_of_the_sheet(self):
        view = self.view()
        self.assertFalse(view.scroll(0, -60, 1400, 800, 1))  # the frozen rows are never scrolled under
        self.assertFalse(view.scroll(5000, 0, 1400, 800, 1))  # narrower than the view
        self.assertEqual(view.offset, [0.0, 128.0])
        view.scroll(0, 10_000_000, 1400, 800, 1)
        self.assertEqual(round(view.offset[1] * view.pixels_per_point), math.ceil(2000 * 96 / 72) - 629)
        self.assertFalse(view.scroll(0, 60, 1400, 800, 1))

    def test_zoom_scales_the_sheet_around_the_centre_of_the_view(self):
        view = self.view()
        view.scroll(0, 300, 1400, 800, 1)
        centre = view.offset[1] + 629 / view.pixels_per_point / 2
        view.zoom_to(2.0, 1400, 800, 1)
        self.assertEqual((view.tiles, view.frozen_px), ({}, (0, 341)))
        self.assertAlmostEqual(view.offset[1] + (800 - 341) / view.pixels_per_point / 2, centre)
        self.assertEqual(view.natural_size(), (2134, 5334))

    def test_rectangle_of_the_canvas_maps_onto_the_parts_of_the_sheet(self):
        view = self.view()
        view.scroll(0, 100, 1400, 800, 1)
        bottom = 171 / view.pixels_per_point  # the frozen rows end 171 pixels down
        self.assertEqual(view.sheet_rects(0, 100, 96, 300), [(0.0, 203.25, 72.0, 300.0), (0.0, 75.0, 72.0, bottom)])
        self.assertEqual(view.sheet_rects(0, 100, 96, 160), [(0.0, 75.0, 72.0, 120.0)])
        self.assertEqual(view.sheet_rects(2000, 100, 2100, 300), [])
        self.assertEqual(self.placed(view, 0, 100, 30, 112), ("head", (0.0, 133.33, 40.0, 16.0)))
        self.assertEqual(self.placed(view, 0, 130, 30, 142), ("body", (0.0, 73.33, 40.0, 16.0)))
        self.assertEqual(view.place(0, 3000, 30, 3012), (None, None))

    def test_words_inside_a_rectangle_become_tab_separated_lines(self):
        view = self.view()
        self.assertEqual(nqp.SheetView.text_of(view.words_inside([(0, 95, 120, 145)])), "Date\tAmount\n01 02\t10")
        self.assertEqual(nqp.SheetView.text_of(view.words_inside([(0, 990, 50, 1020)])), "far")
        self.assertEqual(view.words_inside([]), [])


class SheetPositionTest(unittest.TestCase):
    """Where the viewer left a sheet shown as a table, as the sidecar tells it."""

    def test_scrolled_position_comes_from_the_sidecar(self):
        self.assertEqual(PreviewWindow.sidecar_offset({"sheet": 1, "offset": [12, 345.5]}), (12.0, 345.5))
        self.assertIsNone(PreviewWindow.sidecar_offset({"sheet": 1, "page": 3}))  # left at its top, or shown as pages

    def test_unusable_scrolled_position_is_dropped(self):
        for offset in ([12], [12, 345.5, 3], [-1, 0], [0, "12"], [0, None], [0, float("inf")], [0, float("nan")], [True, 2], "12 345"):
            with self.subTest(offset=offset), contextlib.redirect_stderr(io.StringIO()):
                self.assertIsNone(PreviewWindow.sidecar_offset({"offset": offset}))

    def test_saved_position_tells_the_sheet_and_how_far_it_was_scrolled(self):
        viewer = SimpleNamespace(
            pdf_page_index=0, zoom=0.8, workbook=SimpleNamespace(active=2), sheet=SimpleNamespace(offset=[30.004, 900]),
            pdf_sidecar_path="sidecar", pdf_content_hash="hash", save_sidecar=mock.Mock(),
        )
        PreviewWindow.save_pdf_position(viewer)
        viewer.save_sidecar.assert_called_once_with("sidecar", "hash", {"page": 1, "zoom": 0.8, "sheet": 2, "offset": [30.0, 900.0]})


class TableReadTest(unittest.TestCase):
    def read(self, name, content):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / name
        path.write_bytes(content)
        return formats.read_table(str(path))

    def test_csv_is_split_into_cells_by_its_own_separator(self):
        data = self.read("sales.csv", 'id;name;price\n1;"a;b"\n2;"c\ncontinued";3\n\n'.encode("utf-8"))
        self.assertEqual(data.rows, [["id", "name", "price"], ["1", "a;b"], ["2", "c\ncontinued", "3"]])
        self.assertFalse(data.truncated)

    def test_tsv_always_uses_tabs(self):
        data = self.read("data.tsv", b"a,b\tc,d\n1,2\t3,4\n")
        self.assertEqual(data.rows, [["a,b", "c,d"], ["1,2", "3,4"]])

    def test_separator_is_guessed_on_the_first_line_outside_quotes(self):
        self.assertEqual(formats._guess_delimiter("a|b|c\nd|e\n"), "|")
        self.assertEqual(formats._guess_delimiter("a,b;c\nd,e;f\n"), ",")
        self.assertEqual(formats._guess_delimiter('"a,b",c\n'), ",")

    def test_bom_and_legacy_excel_encoding(self):
        bom = self.read("bom.csv", b"\xef\xbb\xbfname;count\nbolt;2\n")
        self.assertEqual(bom.rows, [["name", "count"], ["bolt", "2"]])
        legacy = self.read("legacy.csv", "Номер;Название\n1;Винт\n".encode("cp1251"))
        self.assertEqual(legacy.rows, [["Номер", "Название"], ["1", "Винт"]])

    def test_only_complete_rows_within_one_mebibyte_are_read(self):
        data = self.read("big.csv", b"a,b\n" * (formats.MAX_TEXT_BYTES // 4 + 10))
        self.assertTrue(data.truncated)
        self.assertEqual(len(data.rows), formats.MAX_TEXT_BYTES // 4)
        self.assertEqual(data.rows[-1], ["a", "b"])

    def test_binary_file_is_refused_like_text(self):
        with self.assertRaises(RuntimeError):
            self.read("x.csv", b"a,b\x00c")

    def test_cells_that_look_like_numbers(self):
        cells = ("12", "-3.5", "1e3", " 7 ", "a1", "", "1,5")
        self.assertEqual([formats.is_number(cell) for cell in cells],
                         [True, True, True, True, False, False, False])

    def test_csv_and_tsv_are_tables(self):
        self.assertEqual(formats.format_kind("data.csv", "text/csv"), "table")
        self.assertEqual(formats.format_kind("data.tsv", ""), "table")
        self.assertEqual(formats.format_kind("notes.txt", "text/plain"), "text")

    def test_extensionless_and_pub_files_are_text(self):
        # GIO takes a public key for a Publisher document and an extensionless file for a binary.
        self.assertEqual(formats.format_kind("id_ed25519.pub", "application/vnd.ms-publisher"), "text")
        self.assertEqual(formats.format_kind("hosts", "application/octet-stream"), "text")
        self.assertEqual(formats.format_kind(".bashrc", "application/x-zerosize"), "text")
        self.assertEqual(formats.format_kind("backup", "application/zip"), "archive")
        self.assertEqual(formats.format_kind("photos", "inode/directory"), "unsupported")

    def test_spreadsheet_column_names(self):
        letters = nqp.PreviewWindow.column_letter
        self.assertEqual([letters(index) for index in (0, 1, 25, 26, 27, 51, 52, 701, 702)],
                         ["A", "B", "Z", "AA", "AB", "AZ", "BA", "ZZ", "AAA"])

    def test_table_row_carries_the_row_number_and_the_cell_alignment(self):
        rows = [["a", "1"], ["b"]]
        self.assertEqual(nqp.PreviewWindow.table_row(None, rows, 2, 1), ["2", "b", 0.0, "", 0.0])
        self.assertEqual(nqp.PreviewWindow.table_row(None, rows, 2, 0), ["1", "a", 0.0, "1", 1.0])

    def test_columns_are_sized_to_their_longest_cell(self):
        rows = [["short", "x"], ["a much longer cell", "longer"], ["tiny"]]
        self.assertEqual(nqp.PreviewWindow.longest_cells(rows, 2), ["a much longer cell", "longer"])
        self.assertEqual(nqp.PreviewWindow.longest_cells([], 0), [])


class ArchiveTest(unittest.TestCase):
    """An archive whose name does not tell the format is read by content."""

    def directory(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Path(directory.name)

    @staticmethod
    def write_tar(path, mode):
        with tarfile.open(path, mode) as archive:
            info = tarfile.TarInfo("readme.txt")
            info.size = 5
            archive.addfile(info, io.BytesIO(b"hello"))

    @staticmethod
    def names(path):
        return [entry.name for entry in formats.list_archive(path)]

    def test_zip_and_tar_without_an_extension_are_listed(self):
        backup = self.directory() / "backup"
        with zipfile.ZipFile(backup, "w") as zipped:
            zipped.writestr("readme.txt", "hello")
        self.assertEqual(self.names(backup), ["readme.txt"])
        for mode in ("w", "w:gz", "w:bz2", "w:xz", "w:zst"):
            with self.subTest(mode):
                backup = self.directory() / "backup"
                self.write_tar(backup, mode)
                self.assertEqual(self.names(backup), ["readme.txt"])

    @unittest.skipUnless(shutil.which("7z"), "7z is not installed")
    def test_7z_without_an_extension_is_listed(self):
        root = self.directory()
        (root / "readme.txt").write_text("hello\n", encoding="utf-8")
        subprocess.run(["7z", "a", "backup.7z", "readme.txt"], cwd=root, capture_output=True, check=True)
        (root / "backup.7z").rename(root / "backup")
        self.assertEqual(self.names(root / "backup"), ["readme.txt"])

    @unittest.skipUnless(shutil.which("xorrisofs"), "xorrisofs is not installed")
    def test_iso_without_an_extension_is_listed(self):
        root = self.directory()
        (root / "readme.txt").write_text("hello\n", encoding="utf-8")
        subprocess.run(
            ["xorrisofs", "-quiet", "-o", "backup", "-r", "-J", "readme.txt"],
            cwd=root, capture_output=True, check=True,
        )
        self.assertEqual(self.names(root / "backup"), ["readme.txt"])

    def test_rar_and_cab_are_known_by_signature(self):
        for head, kind in ((b"Rar!\x1a\x07\x01\x00", "rar"), (b"MSCF", "7z")):
            with self.subTest(kind):
                backup = self.directory() / "backup"
                backup.write_bytes(head)
                self.assertEqual(formats.archive_format(str(backup)), kind)

    def test_a_file_that_is_no_archive_stays_out_of_the_archive_reader(self):
        for content in (b"plain text\n", b"", b"\x7fELF" + b"\x00" * 64):
            with self.subTest(content):
                backup = self.directory() / "backup"
                backup.write_bytes(content)
                self.assertIsNone(formats.archive_format(str(backup)))
                with self.assertRaises(RuntimeError):
                    formats.list_archive(str(backup))


class TableCopyTest(unittest.TestCase):
    """Ctrl+C on a table, with just the members of PreviewWindow the key handler reads."""

    def window(self, rows, selected):
        paths = [SimpleNamespace(get_indices=lambda index=index: [index]) for index in selected]
        selection = SimpleNamespace(get_selected_rows=lambda: (None, paths))
        window = SimpleNamespace(
            control_key_pressed=False,
            pdf_selection=None,
            pdf_selection_text="",
            workbook=None,
            table_tree=SimpleNamespace(get_selection=lambda: selection),
            table_rows=rows,
            copied=[],
            show_status=mock.Mock(),
        )
        window.copy_to_clipboard = window.copied.append
        window.copy_table_rows = partial(PreviewWindow.copy_table_rows, window)
        window.key = partial(PreviewWindow.on_key_press, window)
        return window

    @staticmethod
    def copy_key():
        return SimpleNamespace(
            hardware_keycode=0, keyval=Gdk.KEY_Cyrillic_ka, state=Gdk.ModifierType.CONTROL_MASK
        )

    def test_clipboard_text_separates_cells_with_tabs_and_quotes_what_would_break_a_row(self):
        text = formats.table_clipboard_text([
            ["1", "платье, красное", "3.5"],
            ["a\tb", 'он сказал "привет"', "две\nстроки"],
            ["", "x\r\ny", ""],
        ])
        self.assertEqual(
            text,
            '1\tплатье, красное\t3.5\n"a\tb"\t"он сказал ""привет"""\t"две\nстроки"\n\t"x\r\ny"\t',
        )

    def test_selected_rows_are_copied_as_they_are_in_the_file(self):
        window = self.window([["a", "b"], ["short"], ["c", "d\te"]], selected=[2, 0])
        self.assertTrue(window.key(window, self.copy_key()))
        self.assertEqual(window.copied, ['c\t"d\te"\na\tb'])  # in the order of the table, not of the clicks
        window.show_status.assert_called_once_with("Nemo Preview — скопировано строк: 2")

    def test_nothing_is_copied_without_a_selected_row(self):
        window = self.window([["a"]], selected=[])
        self.assertTrue(window.key(window, self.copy_key()))
        self.assertEqual(window.copied, [])
        window.show_status.assert_not_called()

    def test_pdf_text_keeps_the_same_copy_key(self):
        window = self.window([["a"]], selected=[0])
        window.pdf_selection, window.pdf_selection_text = object(), "pdf text"
        window.copy_selection_to_clipboard = mock.Mock()
        self.assertTrue(window.key(window, self.copy_key()))
        window.copy_selection_to_clipboard.assert_called_once_with()
        self.assertEqual(window.copied, [])
        window.show_status.assert_called_once_with("Nemo Preview — в буфере 8 символов")

    def test_clipboard_owner_gets_the_text_through_stdin(self):
        # Many rows do not fit in a program argument, and the owner may be gone already.
        written = bytearray()
        PreviewWindow.feed_clipboard_owner(
            SimpleNamespace(stdin=mock.MagicMock(**{"write.side_effect": written.extend})),
            "строка\n" * 100000,
        )
        self.assertEqual(bytes(written), ("строка\n" * 100000).encode("utf-8"))
        PreviewWindow.feed_clipboard_owner(
            SimpleNamespace(stdin=mock.MagicMock(**{"write.side_effect": BrokenPipeError})), "текст"
        )

    def test_clipboard_owner_is_started_without_the_text_in_its_arguments(self):
        class InlineThread:
            def __init__(self, target, args, daemon):
                target(*args)

            def start(self):
                pass

        written = bytearray()
        process = mock.Mock(stdin=mock.MagicMock(**{"write.side_effect": written.extend}))
        previous = mock.Mock()
        window = SimpleNamespace(x11_clip_owner=previous, feed_clipboard_owner=PreviewWindow.feed_clipboard_owner)
        display = SimpleNamespace(get_name=lambda: "wayland-0")
        text = "строка\n" * 100000
        with mock.patch.object(nqp.Gdk.Display, "get_default", return_value=display), \
                mock.patch.dict(os.environ, {"DISPLAY": ":0"}), \
                mock.patch.object(nqp.subprocess, "Popen", return_value=process) as popen, \
                mock.patch.object(nqp.threading, "Thread", InlineThread):
            PreviewWindow.spawn_x11_clipboard_owner(window, text)
        previous.terminate.assert_called_once_with()
        self.assertIs(popen.call_args.kwargs["stdin"], subprocess.PIPE)
        command = popen.call_args.args[0]
        self.assertEqual((command[1], Path(command[-1]).name), ("-X", "nemo_quick_preview_clip.py"))
        self.assertNotIn(text, command)
        self.assertEqual(bytes(written), text.encode("utf-8"))
        process.stdin.__exit__.assert_called_once_with(None, None, None)
        self.assertIs(window.x11_clip_owner, process)


    def clicks(self):
        """A six-row tree where a click at x lands on row x, with the selection behind it."""
        table = SimpleNamespace(selected=set())
        table.path_is_selected = lambda path: path[0] in table.selected
        table.unselect_path = lambda path: table.selected.discard(path[0])
        table.select_path = lambda row: table.selected.add(row if isinstance(row, int) else row[0])
        table.unselect_all = table.selected.clear
        tree = SimpleNamespace(
            get_path_at_pos=lambda x, y: None if x >= 6 else ([x], None, 0, 0),
            get_selection=lambda: table,
        )
        window = SimpleNamespace(table_anchor=None, tree=tree)
        window.press = partial(PreviewWindow.on_table_button_press, window)
        return window, table

    @staticmethod
    def click(row, *modifiers):
        state = Gdk.ModifierType.BUTTON1_MASK
        for modifier in modifiers:
            state |= modifier
        return SimpleNamespace(button=1, x=row, y=0.0, state=state)

    def test_ctrl_click_toggles_a_row_and_shift_click_takes_a_range(self):
        window, table = self.clicks()
        self.assertFalse(window.press(window.tree, self.click(2)))  # GTK selects the row itself
        self.assertTrue(window.press(window.tree, self.click(4, Gdk.ModifierType.CONTROL_MASK)))
        self.assertEqual((table.selected, window.table_anchor), ({4}, 2))
        self.assertTrue(window.press(window.tree, self.click(1, Gdk.ModifierType.CONTROL_MASK)))
        self.assertTrue(window.press(window.tree, self.click(0, Gdk.ModifierType.SHIFT_MASK)))
        self.assertEqual(table.selected, {0, 1, 2})  # from the row clicked last to the one clicked now
        self.assertTrue(window.press(window.tree, self.click(4, Gdk.ModifierType.CONTROL_MASK)))
        self.assertEqual(table.selected, {0, 1, 2, 4})

    def test_modified_click_needs_a_row_and_another_button_is_left_alone(self):
        window, table = self.clicks()
        self.assertFalse(window.press(window.tree, self.click(9)))  # below the rows
        self.assertFalse(window.press(window.tree, self.click(3, Gdk.ModifierType.SHIFT_MASK)))
        self.assertEqual((table.selected, window.table_anchor), (set(), 3))
        event = self.click(3, Gdk.ModifierType.CONTROL_MASK)
        event.button = 3
        self.assertFalse(window.press(window.tree, event))
        self.assertEqual(table.selected, set())


class FakeFiller:
    """PreviewWindow without GTK: the slice fill needs only these members."""

    def __init__(self):
        self.preview_generation = 1

    preview_is_stale = PreviewWindow.preview_is_stale
    fill_in_slices = PreviewWindow.fill_in_slices
    finish_fill = PreviewWindow.finish_fill


class SliceFillTest(unittest.TestCase):
    def setUp(self):
        self.window = FakeFiller()
        self.model, self.done, self.scheduled = mock.Mock(), mock.Mock(), []
        patcher = mock.patch.object(nqp.GLib, "idle_add", self.idle_add)
        patcher.start()
        self.addCleanup(patcher.stop)

    def idle_add(self, callback, *args):
        self.scheduled.append((callback, args))
        return len(self.scheduled)

    def fill(self, items):
        PreviewWindow.fill_in_slices(
            self.window, self.window.preview_generation, self.model, items,
            lambda index: ("row", index), self.done,
        )

    def run_scheduled(self):
        callback, args = self.scheduled.pop()
        callback(*args)

    def test_a_short_table_is_shown_right_away(self):
        self.fill(["a", "b"])
        self.assertEqual([call.args[0] for call in self.model.append.call_args_list],
                         [("row", 0), ("row", 1)])
        self.done.assert_called_once_with(self.model)
        self.assertEqual(self.scheduled, [])

    def test_a_long_table_is_shown_after_the_last_slice(self):
        count = nqp.ROWS_PER_SLICE * 2 + 3
        self.fill(range(count))
        self.assertEqual((self.model.append.call_count, bool(self.scheduled)), (nqp.ROWS_PER_SLICE, True))
        self.done.assert_not_called()
        self.run_scheduled()
        self.assertEqual((self.model.append.call_count, bool(self.scheduled)),
                         (nqp.ROWS_PER_SLICE * 2, True))
        self.done.assert_not_called()
        self.run_scheduled()
        self.assertEqual(self.model.append.call_count, count)
        self.done.assert_called_once_with(self.model)
        self.assertEqual(self.scheduled, [])

    def test_a_table_left_by_the_user_is_never_shown(self):
        self.fill(range(nqp.ROWS_PER_SLICE + 1))
        self.done.reset_mock()
        self.window.preview_generation = 2
        self.run_scheduled()
        self.assertEqual(self.model.append.call_count, nqp.ROWS_PER_SLICE)
        self.done.assert_not_called()
        self.assertEqual(self.scheduled, [])

if __name__ == "__main__":
    unittest.main()
