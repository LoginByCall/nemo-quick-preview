import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from nemo_quick_preview import PreviewWindow


class RecordingContext:
    def __init__(self):
        self.rectangles = []

    def save(self):
        pass

    def restore(self):
        pass

    def set_source_rgba(self, *args):
        pass

    def rectangle(self, *args):
        self.rectangles.append(args)

    def fill(self):
        pass


class FakePixbuf:
    def get_width(self):
        return 1000

    def get_height(self):
        return 3000


class FakePreview:
    sheet = None

    pdf_selected_lines = PreviewWindow.pdf_selected_lines

    def pdf_page_size_pt(self, page_index):
        assert page_index == 0
        return 500, 1000

    def __init__(self):
        words = [
            (10, 10, 30, 20, "alpha"),
            (40, 10, 60, 20, "beta"),
            (70, 10, 100, 20, "gamma"),
        ]
        self.lines = [((10, 10, 100, 20), words)]

    def load_pdf_page_lines(self, page_index):
        assert page_index == 0
        return self.lines


class PdfSelectionTest(unittest.TestCase):
    def test_highlight_matches_copied_words(self):
        preview = FakePreview()
        points = ((35, 12), (75, 18))

        text = PreviewWindow.pdf_selection_text_for(preview, {0: points})
        context = RecordingContext()
        PreviewWindow.draw_selection_rects(preview, context, 0, points, FakePixbuf())

        self.assertEqual(text, "beta gamma")
        self.assertEqual(context.rectangles, [
            (80, 30, 40, 30),
            (140, 30, 60, 30),
        ])

    def test_continuous_canvas_rect_uses_page_index_and_size(self):
        preview = FakePreview()
        preview.continuous = True
        preview.continuous_layout = [(12.0, 500.0, 1000.0)]
        preview.continuous_offset_x = 0.0
        preview.continuous_offset_y = 0.0
        widget = SimpleNamespace(
            get_allocation=lambda: SimpleNamespace(width=524, height=800)
        )

        selection = PreviewWindow.pdf_selection_from_canvas(
            preview, widget, 47, 24, 87, 30
        )

        self.assertEqual(selection, {0: ((35.0, 12.0), (75.0, 18.0))})

    def test_multiline_selection_fills_intermediate_lines_both_ways(self):
        preview = FakePreview()
        preview.lines = [
            ((10, 10, 60, 20), [
                (10, 10, 30, 20, "alpha"),
                (40, 10, 60, 20, "beta"),
            ]),
            ((10, 30, 60, 40), [
                (10, 30, 30, 40, "gamma"),
                (40, 30, 60, 40, "delta"),
            ]),
            ((10, 50, 60, 60), [
                (10, 50, 20, 60, "epsilon"),
                (40, 50, 60, 60, "zeta"),
            ]),
        ]

        for start, end in [((45, 15), (25, 55)), ((25, 55), (45, 15))]:
            with self.subTest(start=start, end=end):
                text = PreviewWindow.pdf_selection_text_for(
                    preview, {0: (start, end)}
                )
                self.assertEqual(text, "beta\ngamma delta\nepsilon")


if __name__ == "__main__":
    unittest.main()
