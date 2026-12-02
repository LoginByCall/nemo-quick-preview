import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import nemo_quick_preview_formats as formats


class MarkdownZoomTest(unittest.TestCase):
    @unittest.skipIf(formats.pymupdf is None, "PyMuPDF is not installed")
    def test_font_scale_changes_rendered_text_size(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "document.md"
            source.write_text("# Heading\n\nBody text.\n", encoding="utf-8")
            normal_dir = root / "normal"
            large_dir = root / "large"
            normal_dir.mkdir()
            large_dir.mkdir()

            normal_pdf = formats.render_markdown_to_pdf(
                str(source), str(normal_dir), font_scale=1.0
            )
            large_pdf = formats.render_markdown_to_pdf(
                str(source), str(large_dir), font_scale=2.0
            )

            def body_size(path):
                with formats.pymupdf.open(path) as document:
                    for block in document[0].get_text("dict")["blocks"]:
                        for line in block.get("lines", []):
                            for span in line.get("spans", []):
                                if "Body text." in span["text"]:
                                    return span["size"]
                self.fail("Rendered body text not found")

            normal_size = body_size(normal_pdf)
            large_size = body_size(large_pdf)
            self.assertAlmostEqual(large_size / normal_size, 2.0, delta=0.01)


if __name__ == "__main__":
    unittest.main()
