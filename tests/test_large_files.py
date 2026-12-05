import os
import subprocess
import sys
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



class SheetExportTest(unittest.TestCase):
    XLSX_HEAD = (b'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                 b'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">')
    XLSX_VIEWS = b'<bookViews><workbookView xWindow="240" activeTab="0"/></bookViews>'
    XLSX_SHEETS = (b'<sheet name="One" sheetId="1" r:id="rId1"/>'
                   b'<sheet name="A &amp; B" sheetId="2" state="hidden" r:id="rId2"/>'
                   b'<sheet name="Two &quot;q&quot;" sheetId="3" state="visible" r:id="rId3"/>'
                   b'<sheet name="X" sheetId="4" state="veryHidden" r:id="rId4"/>')
    ODS_HEAD = (b'<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
                b'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
                b'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0">')
    ODS_STYLES = (b'<office:automatic-styles>'
                  b'<style:style style:name="ta1" style:family="table">'
                  b'<style:table-properties table:display="true"/></style:style>'
                  b'<style:style style:name="ta2" style:family="table">'
                  b'<style:table-properties table:display="false" style:writing-mode="lr-tb"/></style:style>'
                  b'</office:automatic-styles>')
    ODS_TABLES = (b'<table:table table:name="First" table:style-name="ta1">'
                  b'<table:table-row><table:table-cell/></table:table-row></table:table>'
                  b'<table:table table:name="Hidden &lt;&amp;&gt;" table:style-name="ta2"/>'
                  b'<table:table table:name="Third" table:style-name="ta1"/>')
    HIDDEN_STYLE = (b'<style:style style:name="nemo-preview-hidden" style:family="table">'
                    b'<style:table-properties table:display="false"/></style:style>')

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def xlsx(self, views=XLSX_VIEWS):
        path = self.directory / "book.xlsx"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("xl/workbook.xml",
                             self.XLSX_HEAD + views + b"<sheets>" + self.XLSX_SHEETS + b"</sheets></workbook>")
            archive.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
        return path

    def ods(self, styles):
        path = self.directory / "book.ods"
        body = b"<office:body><office:spreadsheet>" + self.ODS_TABLES + b"</office:spreadsheet></office:body>"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("content.xml", self.ODS_HEAD + styles + body + b"</office:document-content>")
            archive.writestr("meta.xml", "<office:document-meta/>")
        return path

    def sheet_attributes(self, xml, fmt):
        return [attributes for _, _, _, attributes in formats._start_tags(xml, fmt.tag)]

    def export(self, source, index, member):
        """Run convert_sheet with LibreOffice stubbed out: every member of the copy it made."""
        members = {}

        def fake(copy, work_dir):
            with zipfile.ZipFile(copy) as archive:
                members.update({name: archive.read(name) for name in archive.namelist()})
            return str(Path(work_dir) / "sheet.pdf")

        original = Path(source).read_bytes()
        with mock.patch.object(formats, "convert_to_pdf", fake):
            formats.convert_sheet(str(source), index, str(self.directory))
        self.assertEqual(Path(source).read_bytes(), original)  # the user's file is never touched
        self.assertEqual([path.name for path in self.directory.iterdir()], [Path(source).name])
        self.assertIn(member, members)
        return members

    def test_workbook_lists_its_shown_sheets_in_order(self):
        source, names = formats.open_workbook(str(self.xlsx()), str(self.directory))
        self.assertEqual((Path(source).name, names), ("book.xlsx", ["One", 'Two "q"']))
        # ODF keeps the visibility of a sheet in its table style, not in the sheet element.
        _, names = formats.open_workbook(str(self.ods(self.ODS_STYLES)), str(self.directory))
        self.assertEqual(names, ["First", "Third"])

    def test_sheet_export_hides_every_other_sheet(self):
        members = self.export(self.xlsx(), 1, "xl/workbook.xml")
        states = [attributes.get("state", "visible")
                  for attributes in self.sheet_attributes(members["xl/workbook.xml"], formats._OOXML_SHEETS)]
        self.assertEqual(states, ["hidden", "hidden", "visible", "hidden"])
        # LibreOffice shows the active sheet again when it opens the copy: the exported sheet is active.
        self.assertIn(b'activeTab="2"', members["xl/workbook.xml"])
        self.assertEqual((members["[Content_Types].xml"], members["xl/worksheets/sheet1.xml"]),
                         (b"<Types/>", b"<worksheet/>"))

    def test_workbook_without_a_view_gets_the_exported_sheet_active(self):
        members = self.export(self.xlsx(views=b""), 0, "xl/workbook.xml")
        self.assertIn(b'<bookViews><workbookView activeTab="0"/></bookViews><sheets>', members["xl/workbook.xml"])

    def test_odf_sheets_are_hidden_by_their_table_style(self):
        members = self.export(self.ods(self.ODS_STYLES), 0, "content.xml")
        styles = [attributes.get("table:style-name")
                  for attributes in self.sheet_attributes(members["content.xml"], formats._ODF_SHEETS)]
        self.assertEqual(styles, ["ta1", "nemo-preview-hidden", "nemo-preview-hidden"])
        self.assertIn(self.HIDDEN_STYLE + b"</office:automatic-styles>", members["content.xml"])
        self.assertEqual(members["meta.xml"], b"<office:document-meta/>")

    def test_odf_workbook_without_styles_gets_them(self):
        # With no styles in the document nothing marks the second sheet as hidden: the third is exported.
        members = self.export(self.ods(b""), 2, "content.xml")
        styles = [attributes.get("table:style-name")
                  for attributes in self.sheet_attributes(members["content.xml"], formats._ODF_SHEETS)]
        self.assertEqual(styles, ["nemo-preview-hidden", "nemo-preview-hidden", "ta1"])
        self.assertIn(b"<office:automatic-styles>" + self.HIDDEN_STYLE
                      + b"</office:automatic-styles><office:body>", members["content.xml"])

    def test_legacy_workbook_is_read_from_an_xlsx_copy(self):
        legacy = self.directory / "book.xls"
        legacy.write_bytes(b"\xd0\xcf\x11\xe0binary")
        copy = self.xlsx().read_bytes()

        def fake(source, output_directory, target):
            self.assertEqual(target, "xlsx")
            (output_directory / "book.xlsx").write_bytes(copy)
            return subprocess.CompletedProcess([], 0, "", "")

        with mock.patch.object(formats, "_run_libreoffice", fake):
            source, names = formats.open_workbook(str(legacy), str(self.directory))
        self.assertEqual((Path(source).name, names), ("book.xlsx", ["One", 'Two "q"']))

    def test_legacy_workbook_without_a_copy_is_reported(self):
        legacy = self.directory / "book.xls"
        legacy.write_bytes(b"binary")
        with mock.patch.object(formats, "_run_libreoffice", lambda *args: None):
            with self.assertRaisesRegex(RuntimeError, "book.xlsx"):
                formats.open_workbook(str(legacy), str(self.directory))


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
