"""Regenerate cover.pdf with embedded Vietnamese glyphs. Run only when editing the cover."""
from pathlib import Path
import os

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

MEMBERS = [
    ("Nguyễn Bá Đạt", "202400097"),
    ("Nguyễn Tuấn Minh", "202416811"),
    ("Chu Văn An", "20235581"),
    ("Chu Văn An", "20235582"),
    ("Nguyễn Minh Quân", "20225520"),
    ("TRỊNH HẢI PHONG", "202416732"),
    ("Trần Đức Vinh", "20225538"),
    ("Trần Thị Hiền", "20214896"),
]


def register_fonts():
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    if (fonts / "times.ttf").exists():
        regular, bold = fonts / "times.ttf", fonts / "timesbd.ttf"
    else:
        fonts = Path("/usr/share/fonts/truetype/liberation2")
        regular, bold = fonts / "LiberationSerif-Regular.ttf", fonts / "LiberationSerif-Bold.ttf"
    pdfmetrics.registerFont(TTFont("Serif", str(regular)))
    pdfmetrics.registerFont(TTFont("SerifBold", str(bold)))


def main():
    register_fonts()
    page = Canvas(str(Path(__file__).with_name("cover.pdf")), pagesize=A4, invariant=True)
    page.setTitle("Escrow Payment System (EPS)")
    page.setAuthor("Group 1")
    width, height = A4
    mid = width / 2

    def centered(top, size, text):
        page.setFont("SerifBold", size)
        page.drawCentredString(mid, height - top, text)

    centered(92, 15, "HANOI UNIVERSITY OF SCIENCE AND TECHNOLOGY")
    centered(115, 14, "School of Communication and Information Technology")
    page.setLineWidth(1.2)
    page.line(79, height - 179, width - 79, height - 179)
    centered(213, 25, "Final Report")
    centered(247, 21, "Escrow Payment System (EPS)")
    page.line(79, height - 271, width - 79, height - 271)

    for row, (field, value) in enumerate([
        ("Course", "Systems Analysis and Design – IT3120E"),
        ("Class Code", "175881"),
        ("Supervisor", "Dr. Nguyen Duc Anh"),
    ]):
        y = height - 324 - 21 * row
        page.setFont("SerifBold", 12.5)
        page.drawString(mid - 139, y, field)
        page.setFont("Serif", 12.5)
        page.drawString(mid - 50, y, value)

    centered(421, 16, "Group 1")
    left, right = mid - 142, mid + 142
    page.setLineWidth(0.8)
    page.line(left, height - 439, right, height - 439)
    page.setFont("SerifBold", 12.5)
    page.drawString(left + 10, height - 457, "Student Name")
    page.drawRightString(right - 10, height - 457, "Student ID")
    page.setLineWidth(0.45)
    page.line(left, height - 465, right, height - 465)
    page.setFont("Serif", 13)
    for row, (name, student_id) in enumerate(MEMBERS):
        y = height - 486 - 26 * row
        page.drawString(left + 10, y, name)
        page.drawRightString(right - 10, y, student_id)
    page.setLineWidth(0.8)
    page.line(left, y - 12, right, y - 12)
    page.save()


if __name__ == "__main__":
    main()
