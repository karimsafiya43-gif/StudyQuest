import io
import unittest

from pypdf import PdfWriter

from study_engine import StudyContentError
from study_pdf import get_pdf_page_count, render_pdf_page


def make_test_pdf(page_count: int = 2) -> bytes:
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=612, height=792)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class StudyPdfTests(unittest.TestCase):
    def test_page_count_and_rendered_png_match_pdf_pages(self):
        pdf_bytes = make_test_pdf()

        self.assertEqual(get_pdf_page_count(pdf_bytes), 2)

        image_bytes, width, height = render_pdf_page(pdf_bytes, 2)
        self.assertTrue(image_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual((width, height), (918, 1188))

    def test_render_rejects_page_numbers_outside_the_pdf(self):
        with self.assertRaisesRegex(StudyContentError, "Choose a page"):
            render_pdf_page(make_test_pdf(1), 2)


if __name__ == "__main__":
    unittest.main()
