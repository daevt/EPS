# EPS — Analysis and Design report and diagram library

The current working set lives in this folder: `analysis/` contains the active sources and `EPS_Report_LaTeX/` contains the current reports and LaTeX project. `EPS_Report_Source_and_Diagrams.zip` is the portable copy of these current files. The full report, Analysis PDF and Sequence PDF below cover different scopes.

Previous checkpoints, superseded trials, temporary review files and the earlier delivery ZIP are kept separately in `_archive/EPS_Older_Versions_2026-10-28.zip` in the original workspace; this recovery archive is excluded from the portable ZIP. Use the working files above for further edits. See [the current draw.io editing guide](HUONG_DAN_AI_VE_DIAGRAM_DRAWIO.md).

## Deliverables

- [Full report](EPS_Report_LaTeX/EPS_Report.pdf) contains the Group 1 cover, a linked table of contents, Introduction, Planning, Analysis, Design, Conclusion and Future Work, and References (224 pages). The three contents pages use Roman numerals. Introduction starts on page 1.
- [Design chapter](EPS_Report_LaTeX/EPS_Chapter_4_Design.pdf) contains the 111 pages of Chapter 4 with the full report's page numbers.
- [Analysis report](EPS_Report_LaTeX/EPS_Analysis.pdf): 99 pages.
- [Sequence diagrams](EPS_Report_LaTeX/EPS_Sequence_Diagrams.pdf): 57 diagram views across 24 logical sequences.
- [Diagram gallery](EPS_Diagrams_Gallery.html): 87 editable views with PNG, SVG and vector PDF exports.
- [All diagrams as editable draw.io pages](EPS_Analysis_Diagrams.drawio): 87 pages. [Sequence-only board](EPS_Sequence_Diagrams.drawio): 57 pages.

## Source structure

`EPS_Report_LaTeX/main.tex` builds the full report. It includes `source/cover.pdf` and generates the table of contents. The editable chapter sources are `sections/introduction.tex`, `sections/planning.tex`, `sections/analysis.tex`, `sections/design*.tex` and `sections/conclusion.tex`. Section 3.4 is shared through `sections/sequence.tex`. The bibliography is in `sections/references.tex`. Chapter 4 uses editable drawings and report figures in `diagrams/design/`. The original Introduction and Planning PDFs in the local workspace are historical inputs.

The active native sources and PNG, SVG and vector PDF exports are distributed across `analysis/diagrams/` and `EPS_Report_LaTeX/diagrams/`. The gallery links to the active files. The 87 views include eight overview views, 22 activities and 57 sequence views for 24 logical sequences. The report includes the general use case diagram and six focused views. The navigation map is available in the gallery.

`analysis/content_*.json`, model JSON files and scripts retain the specification and render workflow. For future diagram edits, update the canonical native draw.io source, render and review its exports, then compile the reports.

## Rebuild

With Python, pypdf and either pdfLaTeX or Tectonic installed, run `python EPS_Report_LaTeX/build_pdf.py`. The current release uses `--engine tectonic`. The script builds the full report and the standalone Analysis and Sequence PDFs, then extracts Chapter 4 using the chapter bookmarks.

The supplied cover is ready to compile. To change the roster, edit `MEMBERS` in `EPS_Report_LaTeX/source/cover.py` and run that script with ReportLab and Times New Roman or Liberation Serif installed. Rebuild the report afterwards.

Run `python analysis/verify_report_pdf.py` with pypdf, pypdfium2, pdfplumber and Pillow to refresh the checks. Run `python analysis/finish_delivery.py --pack` to rebuild the portable ZIP. The cover and bundled sources include student IDs.

## Verified artifact checks

The Analysis chapter contains 86 figures, 22 eight-field use cases and four NFR groups. The B3 sequence page uses 9.103 pt minimum business text. The Analysis library contains 87 editable views. Chapter 4 includes the data dictionary for 11 tables, 17 interface prototypes and 17 matching specifications. The PDF checks cover document integrity and navigation. Application performance remains a design target.
