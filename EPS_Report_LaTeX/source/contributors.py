"""Regenerate the Contributors page with the same embedded fonts as the cover."""
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from cover import MEMBERS, register_fonts

# Use student IDs because two members share a name.
ROLES = {
    "202400097": (
        ["1.1–1.2 Introduction", "2.1–2.4 Planning", "3.2 Use Case Details",
         "3.3 Activity Diagram", "3.4 Sequence Diagram", "3.5 Non-functional Requirements",
         "5.1 Conclusion", "5.2 Future Work", "Report writing"],
        ["3.1 General Use Case Diagram"],
    ),
    "202416811": (
        ["3.1 General Use Case Diagram", "4.4.1 Interface Prototype",
         "4.4.2 Interface Specification"],
        ["4.1 Architecture Design"],
    ),
    "20235581": (["4.1 Architecture Design"], []),
    "20235582": (["4.3 Data Storage Design"], ["Oral presentation"]),
    "20225520": (["4.4.3 Screen Flow"], []),
    "202416732": (["4.2.2 View Package", "Sample MVP implementation"], ["Oral presentation"]),
    "20225538": (["4.2.1 Model Package"], []),
    "20214896": (["4.2.3 Control Package", "Presentation slides"], ["First drafts of Sections 3.1–3.3"]),
}


def main():
    register_fonts()
    page = Canvas(str(Path(__file__).with_suffix(".pdf")), pagesize=A4, invariant=True)
    page.setTitle("Contributors")
    page.setAuthor("Group 1")
    left, top = 25 * mm, A4[1] - 25 * mm
    widths = [108, 65, 166, 160 * mm - 339]
    page.setFont("SerifBold", 25)
    page.drawString(left, top - 57, "Contributors")
    top -= 95

    def rule(y, thickness):
        page.setLineWidth(thickness)
        page.line(left, y, left + sum(widths), y)

    rule(top, 0.8)
    rows = [(["Student Name"], ["Student ID"], ["Primary Responsibilities"], ["Supporting Roles"])]
    rows.extend(([name], [sid], *ROLES[sid]) for name, sid in MEMBERS)
    for i, row in enumerate(rows):
        font, size = ("Serif", 10.5) if i else ("SerifBold", 11)
        page.setFont(font, size)
        cells = [[line for item in items for line in simpleSplit(item, font, size, width - 10)]
                 for items, width in zip(row, widths)]
        leading = 14
        line_count = max(map(len, cells))
        height = 31 if not i else max(47, 24 + leading * line_count)
        x = left
        for j, (lines, width) in enumerate(zip(cells, widths)):
            baseline = top - (height - leading * (len(lines) - 1)) / 2 - size / 3
            if line_count > 2:
                baseline = top - 12 - leading / 2 - size / 3
            for line in lines:
                assert stringWidth(line, font, size) <= width - 10, line
                if j == 1:
                    page.drawCentredString(x + width / 2, baseline, line)
                else:
                    page.drawString(x + 5, baseline, line)
                baseline -= leading
            x += width
        top -= height
        rule(top, 0.8 if i == len(rows) - 1 else 0.45 if not i else 0.25)
    assert top >= 25 * mm, "Contributors table exceeds the bottom margin"
    page.save()


if __name__ == "__main__":
    main()
